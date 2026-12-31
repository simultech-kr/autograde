"""Read known .50 installation paths. Do not launch student, portal or package code."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys

SITE = ".venv/lib/python3.12/site-packages"
NPM = "source/web/node_modules"
RELEASE = "R10.49.50"
REFERENCE = "995bb0fc4a4ac8d560b844ef9d9a67586326cfef3be136cad846da24d3f5809d"
SCHEMA = "autograde.installed-portal.v1"
MAX_ENTRIES = 75000
NUM_ISSUES = 5


def host():
    machine = platform.machine()
    if sys.platform == "darwin" and machine == "arm64":
        return "macos-arm64"
    if sys.platform == "linux" and machine in ("x86_64", "aarch64"):
        system = platform.freedesktop_os_release()
        if system.get("ID") == "ubuntu" and system.get("VERSION_ID") == "24.04":
            return "ubuntu-arm64" if machine == "aarch64" else "ubuntu-amd64"
    raise ValueError("대상은 Ubuntu 24.04 x86-64·ARM64 또는 Apple Silicon macOS입니다.")


def _stamp(s):
    return s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _id(s):
    return s.st_dev, s.st_ino


@contextmanager
def _root(path):
    root = path.absolute()
    if root.anchor != "/" or len(root.parts) < 2 or ".." in root.parts:
        raise ValueError("서버 설치 폴더의 실제 경로를 선택하세요.")
    # An ancestor can be searchable but not listable on a managed Mac. Check
    # its identity without requesting access to the contents of that folder.
    def physical():
        ids = []
        for folder in (*reversed(root.parents), root):
            info = folder.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("링크를 거치지 않는 실제 설치 폴더를 지정하세요.")
            ids.append(_id(info))
        return ids
    original = physical()
    options = os.O_RDONLY | os.O_DIRECTORY | os.O_NONBLOCK | os.O_NOFOLLOW
    fd = os.open(root, options)
    try:
        if _id(os.fstat(fd)) != original[-1] or original != physical():
            raise ValueError("설치 폴더가 변경되었습니다.")
        for name in ("source", ".venv"):
            if not stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                raise ValueError("source와 .venv가 있는 설치 폴더를 확인하세요. 링크는 허용되지 않습니다.")
        yield fd
        if original != physical():
            raise ValueError("설치 폴더 위치가 바뀌었습니다. 점검을 다시 실행하세요.")
    finally:
        os.close(fd)


def _file(parent, name, before, size, expected):
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        return "unsafe"
    if before.st_size != size:
        return "size"
    fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=parent)
    try:
        if _stamp(os.fstat(fd)) != _stamp(before):
            return "changed"
        digest = sha256()
        remaining = size
        while remaining:
            block = os.read(fd, min(1 << 20, remaining))
            if not block:
                return "changed"
            digest.update(block)
            remaining -= len(block)
        if os.read(fd, 1) or _stamp(os.fstat(fd)) != _stamp(before):
            return "changed"
        return "" if digest.hexdigest() == expected else "content"
    finally:
        os.close(fd)


def _exclude(parent, name, info):
    """Ignore only known generated entries. Never follow excluded links."""
    if stat.S_ISDIR(info.st_mode):
        return ((name == "__pycache__" and _group(parent) != "npm") or
                (parent == "source/web" and name == ".next") or
                (parent.endswith("/node_modules") and name == ".bin") or
                (parent == SITE and (name == "pip" or re.fullmatch(r"pip-[0-9.]+\.dist-info", name))))
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    return (name == ".DS_Store" or (parent == NPM and name == ".package-lock.json") or
            (parent.startswith(SITE + "/") and parent.endswith(".dist-info")
             and name in {"INSTALLER", "REQUESTED", "RECORD", "direct_url.json"}))


def _tree(rows):
    tree = {}
    seen = set()
    for row in rows:
        for path, (size, pin) in row["files"].items():
            parts = path.split("/")
            folded = path.casefold()
            if (not path.isascii() or not path.isprintable() or folded in seen or
                    not path.startswith(("source/", SITE + "/")) or
                    any(part in {"", ".", ".."} for part in parts) or "\\" in path):
                raise ValueError("설치 기준 경로를 확인하세요.")
            seen.add(folded)
            cursor = tree
            for part in parts[:-1]:
                cursor = cursor.setdefault(part, {})
                if not isinstance(cursor, dict):
                    raise ValueError("설치 기준 경로가 파일과 겹칩니다.")
            if parts[-1] in cursor:
                raise ValueError("설치 기준 파일이 중복되었습니다.")
            cursor[parts[-1]] = (size, pin)
    return tree


def _group(path):
    if path == NPM or path.startswith(NPM + "/"):
        return "npm"
    if path == SITE or path.startswith(SITE + "/"):
        return "python"
    return "source"


def _walk(root_fd, tree, *, hashed):
    """Read only expected bytes. Retain no unexpected names or metadata text."""
    previous, issues, missing_dirs = {}, {}, set()
    extra = dict(npm=0, python=0, source=0)
    budget = MAX_ENTRIES

    def note(path, branch, reason):
        if isinstance(branch, tuple):
            issues[path] = reason
        else:
            if reason == "missing":
                missing_dirs.add(path)
            for name, child in branch.items():
                note(path + "/" + name, child, reason)

    def descend(parent, name, path, branch, before):
        if not stat.S_ISDIR(before.st_mode):
            note(path, branch, "unsafe")
            return
        fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent)
        try:
            if _stamp(os.fstat(fd)) != _stamp(before):
                raise ValueError("점검 중 폴더가 변경되었습니다. 서버를 멈춘 뒤 다시 시도하세요.")
            visit(fd, path, branch)
            if _stamp(os.fstat(fd)) != _stamp(before):
                raise ValueError("점검 중 폴더가 변경되었습니다. 서버를 멈춘 뒤 다시 시도하세요.")
        finally:
            os.close(fd)

    def visit(parent, prefix, expected):
        nonlocal budget
        if prefix == "source" or prefix.startswith(("source/", SITE)):
            with os.scandir(parent) as names:
                for file in names:
                    budget -= 1
                    if budget < 0:
                        raise ValueError("항목 수가 기준을 넘었습니다. 설치 폴더의 구성을 확인하세요.")
                    if file.name not in expected and not _exclude(prefix, file.name, file.stat(follow_symlinks=False)):
                        extra[_group(prefix)] += 1
        for name, branch in expected.items():
            path = prefix + "/" + name if prefix else name
            try:
                before = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                note(path, branch, "missing")
                continue
            except OSError:
                note(path, branch, "unreadable")
                continue
            previous[path] = _stamp(before)
            try:
                if isinstance(branch, dict):
                    descend(parent, name, path, branch, before)
                elif hashed:
                    reason = _file(parent, name, before, *branch)
                    if reason:
                        issues[path] = reason
            except OSError:
                note(path, branch, "unreadable")

    visit(root_fd, "", tree)
    return previous, issues, missing_dirs, extra


def compare(root, rows):
    tree = _tree(rows)
    with _root(root) as fd:
        first, issues, missing, extra = _walk(fd, tree, hashed=True)
        second, unreadable, absent, later = _walk(fd, tree, hashed=False)
    if first != second or missing != absent or extra != later or any(issues.get(p) != v for p,v in unreadable.items()):
        raise ValueError("점검 중 설치 상태가 바뀌었습니다. 작업을 중지하고 다시 확인하세요.")
    components, excluded = [], []
    for row in rows:
        if row.get("fallback") and "source/web/" + row["lock_path"] in missing:
            excluded.append(row["name"])
            continue
        differences = [dict(path=p, reason=issues[p]) for p in row["files"] if p in issues]
        components.append(dict(
            name=row["name"], version=row["version"], group=row["group"], origin_sha256=row["origin_sha256"],
            files=len(row["files"]), native=row["native"], notices=row["notices"], failed=len(differences),
            issues=differences[:NUM_ISSUES]))
    return components, extra, excluded


def _review(data, key, results, excluded):
    """A nested dependency is accepted only when its entire containing package matched."""
    target = set(data["profiles"][key])
    by_origin = {c["origin_sha256"]: c for c in results}
    for case in data["review"]:
        selected = target.intersection(case["keys"])
        if not case["keys"]:
            status = "test_only"
        elif not selected:
            status = "other_profile"
        else:
            component, = selected
            spec = data["components"][component]
            if spec.get("fallback") and spec["name"] in excluded:
                status = "absent_optional"
            elif by_origin[spec["origin_sha256"]]["failed"]:
                status = "difference"
            elif spec["group"] == "source":
                status = "parent_matched"
            else:
                status = "matched"
        yield {k: v for k, v in case.items() if k != "keys"} | {"status": status}


def inspect(root: Path, edition: str, raw: bytes):
    if sha256(raw).hexdigest() != REFERENCE:
        raise ValueError("검증 도구의 설치 기준을 다시 확인하세요.")
    target = host()
    data = json.loads(raw)
    key = edition + "/" + target
    if key not in data["profiles"] or data["release"] != RELEASE:
        raise ValueError("기관 설치판과 운영체제에 맞는 도구를 확인하세요.")
    rows = [data["components"][k] for k in data["profiles"][key]]
    components, extra, excluded = compare(root, rows)
    passed = bool(components) and not any(extra.values()) and all(not c["failed"] for c in components)
    return dict(schema=SCHEMA, release=RELEASE, edition=edition, target=target,
                review=list(_review(data, key, components, excluded)), evidence_sha256=data["evidence_sha256"],
                reference_sha256=REFERENCE, archive_index_sha256=data["index_sha256"],
                server_sha256=data["server_sha256"][edition], operator_sha256=data["operator_sha256"],
                checked_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                components=components, unexpected=extra, absent_optional=excluded, passed=passed,
                full_sbom=False, generated_web_assets_checked=False, redistribution_approved=False,
                license_review_complete=False, production_approved=False, signed=False)
