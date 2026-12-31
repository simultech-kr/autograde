"""Read-only installed payload comparison. This module runs as a standalone pyz."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
from zipfile import ZipFile, BadZipFile

SOURCE = "source"
PYTHON = ".venv/lib/python3.12/site-packages"
WEB = "source/web/node_modules"
LABELS = {SOURCE: "서버 원본과 실습 ZIP", PYTHON: "설치된 Python 패키지", WEB: "웹 패키지"}
# Optional wasm paths are in the transfer set but are not required on these
# two native hosts. A partially installed optional package is still a failure.
OPTIONAL = ("@emnapi/runtime", "@img/sharp-wasm32")
LIMIT = 40
BOUNDARY = ("생성된 Next.js 빌드 결과와 캐시, Python 바이트코드와 설치 도구·실행 스크립트, "
            "서버 설정·수업 데이터, 채점 이미지, IDE는 대조 범위에서 제외합니다. "
            "파일 일치는 사용권 검토나 배포 승인을 뜻하지 않습니다.")


def reference(archive, edition, target):
    scope = edition + "/" + target
    with ZipFile(archive) as z:
        current = json.loads(z.read(scope + ".json"))
        if current["scope"] != scope or len(current["review"]) != 32:
            raise ValueError("bad scope")
        current["roots"] = {k: json.loads(z.read(v + ".json")) for k, v in
                            ((SOURCE, edition), (PYTHON, scope + "-py"), (WEB, target))}
        return current


def _stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def folder(parent, child):
    before = os.stat(child, dir_fd=parent, follow_symlinks=False)
    if not stat.S_ISDIR(before.st_mode):
        raise ValueError("expected ordinary directory")
    fd = os.open(child, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY, dir_fd=parent)
    try:
        if _stamp(before) != _stamp(os.fstat(fd)):
            raise ValueError("directory changed")
        yield fd
        if _stamp(before) != _stamp(os.stat(child, dir_fd=parent, follow_symlinks=False)):
            raise ValueError("directory changed")
    finally:
        os.close(fd)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate manifest key")
    return result


def _matches(parent, name, before, expected, *, canonical=False):
    _, size, pin = expected
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size != size:
        return False
    fd = os.open(name, os.O_NOFOLLOW | os.O_RDONLY | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as f:
        if _stamp(before) != _stamp(os.fstat(fd)):
            return False
        h = sha256()
        if canonical:
            try:
                body = json.loads(f.read(size + 1).decode("utf-8"), object_pairs_hook=_unique)
                h.update(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
            except (ValueError, RecursionError):
                return False
        else:
            remaining = size
            while remaining:
                part = f.read(min(remaining, 1 << 20))
                if not part:
                    return False
                remaining -= len(part)
                h.update(part)
        return h.hexdigest() == pin and _stamp(before) == _stamp(os.stat(name, dir_fd=parent, follow_symlinks=False))


def _generated(section, key, info, directories):
    directory = stat.S_ISDIR(info.st_mode)
    if directory and key.rsplit("/", 1)[-1] == "__pycache__" and section in (PYTHON, SOURCE):
        return True
    if section == SOURCE and key in {"web/.next", "web/node_modules"}:
        return directory  # node_modules is verified in its own pass
    if section == PYTHON and directory and re.fullmatch(r"pip(?:-[0-9.]+\.dist-info)?", key):
        return True
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return False
    if section == WEB and key == ".package-lock.json":
        return True
    parent, _, name = key.rpartition("/")
    return (section == PYTHON and parent.endswith(".dist-info") and parent in directories
            and name in {"INSTALLER", "RECORD", "REQUESTED", "direct_url.json"})


def inspect_tree(parent, section, table, bins=None):
    bins = bins or {}
    found, directories, touched = set(), set(), set()
    bad, problems = set(), []
    counts = Counter()
    for path in (*table, *bins):
        parts = path.split("/")
        directories.update("/".join(parts[:n]) for n in range(1, len(parts)))

    def problem(kind, known=None):
        counts[kind] += 1
        if known in table:
            bad.add(table[known][0])
        if known and len(problems) < LIMIT:
            problems.append({"reason": kind, "file": known})

    def walk(fd, prefix=""):
        with os.scandir(fd) as items:
            for entry in items:
                name = entry.name
                key = prefix + name
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if key in table:
                    found.add(key)
                    if _matches(fd, name, info, table[key],
                                canonical=(section == SOURCE and key == ".autograde-source-manifest.json")):
                        counts["matched"] += 1
                    else:
                        problem("changed", key)
                elif key in bins:
                    found.add(key)
                    if stat.S_ISLNK(info.st_mode) and os.readlink(name, dir_fd=fd) == bins[key]:
                        counts["bin_links"] += 1
                    else:
                        problem("changed", key)
                elif key in directories:
                    touched.add(key)
                    if not stat.S_ISDIR(info.st_mode):
                        problem("unsafe", key)
                    else:
                        with folder(fd, name) as nxt:
                            walk(nxt, key + "/")
                elif not _generated(section, key, info, directories):
                    # Never read, descend into, or export unknown paths.
                    problem("unexpected")

    with ExitStack() as stack:
        for part in section.split("/"):
            parent = stack.enter_context(folder(parent, part))
        walk(parent)
    optional = {owner for owner in OPTIONAL if owner not in touched} if section == WEB else set()
    for path in sorted(table.keys() - found):
        if table[path][0] in optional:
            counts["optional_files_absent"] += 1
        else:
            problem("missing", path)
    for path in sorted(bins.keys() - found):
        problem("missing", path)
    return dict(passed=not any(counts[k] for k in ("unexpected", "unsafe", "changed", "missing")),
                expected=len(table), counts=dict(counts), affected=sorted(bad),
                optional_absent=sorted({v[0] for v in table.values()} & optional),
                examples=sorted(problems, key=lambda p: p["file"]))


def compare(root, ref):
    if root.resolve(strict=True) != root or not root.is_absolute():
        raise ValueError("ambiguous root")
    rows = {}
    with folder(None, root) as fd:
        for section, table in ref["roots"].items():
            rows[section] = inspect_tree(fd, section, table, ref["bins"] if section == WEB else None)
    reviews = []
    for row in ref["review"]:
        group = rows[row["root"]]
        reviews.append(dict(row, container_verified=group["passed"], review_required=True))
    return dict(schema="autograde.institution-files.v1", scope=ref["scope"], release=ref["release"],
                kit_sha256=ref["kit"], transfer_sha256=ref["transfer"], report_sha256=ref["report_sha256"],
                passed=all(s["passed"] for s in rows.values()), groups=rows, review=reviews,
                production_approved=False, license_review_complete=False)


def render(report):
    state = "대조 범위 일치" if report["passed"] else "설치 파일 확인 필요"
    labels = {"changed": "변경", "missing": "누락", "unsafe": "경로 확인"}
    blocks = []
    for group, info in report["groups"].items():
        c = Counter(info["counts"])
        blocks.append(f'<section><h2>{LABELS[group]}</h2><p>일치 {c["matched"]:,} · '
                      f'변경 {c["changed"]} · 누락 {c["missing"]} · 추가 {c["unexpected"]} · '
                      f'잘못된 경로 {c["unsafe"]}</p>')
        if info["optional_absent"]:
            blocks.append('<p>미설치 선택 패키지　' + escape(", ".join(info["optional_absent"])) + '</p>')
        if info["examples"]:
            blocks.append('<details><summary>원본 경로 확인 (최대 40건)</summary><ul>')
            for item in info["examples"]:
                blocks.append('<li>' + escape(labels[item['reason']] + ' · ' + group + '/' + item['file']) + '</li>')
            blocks.append('</ul></details>')
        blocks.append('</section>')
    action = ("기관 담당자와 고지 원문 및 제공 범위를 검토하세요." if report["passed"] else
              "수업 시작을 보류하세요. 설치판과 장비를 확인하고, 변경 원인을 조사한 뒤 검증된 원본으로 복구하세요. "
              "추가 파일은 개인정보 보호를 위해 이름을 기록하지 않습니다.")
    edition, target = report["scope"].split("/")
    heading = ("표준판" if edition == "standard" else "Google 선택판") + (" · Apple Silicon Mac"
               if target == "macos-arm64" else " · Ubuntu x86-64")
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'">'
            '<title>Autograde 설치 대조</title><style>body{max-width:850px;margin:4vh auto;padding:0 20px;'
            'font:17px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}section{border-top:1px solid #89949a}'
            'h1{font-size:1.8rem}h2{font-size:1.2rem}summary{cursor:pointer}h1+p{border-left:4px solid #218383;padding-left:14px}'
            'li{padding:6px 0}section{padding-bottom:16px}@media(prefers-color-scheme:dark){'
            'body{color:#eee;background:#192733}}</style><main><p>Autograde　' + escape(report["release"] + " · " + heading)
            + '</p><h1>' + state + '</h1><p>' + action + '</p>' + ''.join(blocks)
            + '<h2>검토 범위</h2><p>' + BOUNDARY + '</p><p>기관 검토 기록과 연결할 '
            + str(len(report["review"])) + '건의 근거 ID는 report.json에서 확인하세요.</p></main></html>').encode()


def publish(root, output, report):
    if output.parent.resolve(strict=True) != output.parent or any(os.path.samefile(root, p) for p in output.parents):
        raise ValueError("separate output only")
    files = {"report.json": (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode(),
             "START.html": render(report)}
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in files.items()).encode()
    output.mkdir(mode=0o700)
    with folder_output(output) as fd:
        for name, data in files.items():
            with os.fdopen(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                   0o600, dir_fd=fd), "wb") as stream:
                stream.write(data)


@contextmanager
def folder_output(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        yield fd
    finally:
        os.close(fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Autograde 기관 설치본 대조 · 수업을 시작하기 전 실행", allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--edition", required=True, choices=("standard", "google"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    target = {("Darwin", "arm64"): "macos-arm64", ("Linux", "x86_64"): "ubuntu-amd64"}.get(
        (platform.system(), platform.machine()))
    if not target or sys.version_info[:2] != (3, 12):
        print("Apple Silicon Mac 또는 Ubuntu x86-64에서 Python 3.12로 실행하세요.", file=sys.stderr)
        return 2
    try:
        os.umask(0o077)
        ref = reference(sys.argv[0], args.edition, target)
        root = args.root.absolute()
        report = compare(root, ref)
        publish(root, args.output.absolute(), report)
    except (OSError, ValueError, KeyError, RuntimeError, BadZipFile):
        print("점검 중단 · 설치 경로와 검증 도구를 확인하세요. 설치 폴더 밖의 새 결과 경로를 지정하고 링크를 피하세요.", file=sys.stderr)
        return 2
    print(report["release"], report["scope"], "·", "대조 범위 일치" if report["passed"] else "설치 파일 확인 필요")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
