"""Retire old timestamp caches for tracked Python sources that have since changed."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import verified_builds, workspace_storage as storage

# Only the two CPython cache formats in the development checkout are reviewed.
MAGIC = {"311": b"\xa7\r\r\n", "312": b"\xcb\r\r\n"}
CACHE = re.compile(r"(\w+)\.cpython-(311|312)(?:-pytest-[0-9]+(?:\.[0-9]+){1,3}|\.opt-[12])?\.pyc")
SCOPES = ("src/autograde", "scripts", "tests")


def _sources(root):
    raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z", "--cached", "--",
                                   *(area + "/*.py" for area in SCOPES)])
    return {Path(os.fsdecode(name)) for name in raw.split(b"\0") if name}


def _regular(root, path):
    info = storage.checked(root, path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
        raise ValueError("원본 또는 캐시 경로를 확인하세요.")
    return info


def _candidate(root, path, source, cutoff):
    for parent in path.parents:
        if any(os.path.lexists(root / parent / name) for name in (".keep", ".building")):
            return None
    original = _regular(root, source)
    info = _regular(root, path)
    if info.st_mtime > cutoff or original.st_mtime <= info.st_mtime or info.st_size < 32:
        return None
    with os.fdopen(os.open(root / path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as stream:
        if storage.identity(os.fstat(stream.fileno())) != storage.identity(info):
            return None
        # Never load or unmarshal a cache. Hash-based bytecode is outside this policy.
        header = stream.read(16)
    if len(header) != 16:
        return None
    magic, flags, timestamp, _ = struct.unpack("<4sIII", header)
    version = CACHE.fullmatch(path.name)[2]
    if flags or magic != MAGIC[version] or not 0 < timestamp < int(original.st_mtime):
        return None
    return storage.Candidate(path.as_posix(), storage.identity(info), info.st_size, False), storage.identity(original)


def plan(root, cutoff):
    sources = _sources(root)
    found = {}
    for parent in sorted({p.parent for p in sources}):
        folder = parent / "__pycache__"
        for name in storage.children(root, folder):
            match = CACHE.fullmatch(name)
            if not match:
                continue
            source = parent / (match[1] + ".py")
            if source not in sources:
                continue
            try:
                pair = _candidate(root, folder / name, source, cutoff)
            except (FileNotFoundError, NotADirectoryError, ValueError):
                continue
            if pair:
                found[pair[0].path] = pair
    if not found:
        return {}
    git = subprocess.run(["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
                         input=b"".join(os.fsencode(name) + b"\0" for name in found), capture_output=True)
    if git.returncode not in (0, 1):
        raise RuntimeError("Git 제외 여부를 확인할 수 없습니다.")
    return {name: found[name] for name in map(os.fsdecode, git.stdout.split(b"\0")) if name in found}


def sweep(root, apply=False):
    if os.name != "posix" or root.resolve(strict=True) != root:
        raise ValueError("개발 저장소의 실제 경로를 확인하세요.")
    cutoff = time.time() - storage.DAY
    first = plan(root, cutoff)
    removed = []
    if apply and first:
        if sys.platform != "darwin" or os.getuid() == 0 or os.getuid() != os.geteuid():
            raise ValueError("삭제는 일반 사용자로 실행하는 Mac에서 지원합니다.")
        opened = verified_builds._open_names(root)
        for name, pair in plan(root, cutoff).items():
            if first.get(name) != pair or os.fsencode("/" + name) in opened:
                continue
            path = Path(name)
            source = path.parent.parent / (CACHE.fullmatch(path.name)[1] + ".py")
            try:
                if _candidate(root, path, source, cutoff) == pair and storage.remove(root, pair[0]):
                    removed.append(pair[0])
            except (FileNotFoundError, NotADirectoryError, ValueError):
                continue
    return dict(applied=apply, candidates=len(first), candidate_bytes=sum(p[0].size for p in first.values()),
                removed=len(removed), removed_bytes=sum(item.size for item in removed),
                hours=24, remaining=len(first) - len(removed))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--apply", action="store_true", help="한 번 더 확인한 후 오래된 Python 캐시만 정리")
    options = cli.parse_args()
    print(json.dumps(sweep(storage.ROOT, options.apply), sort_keys=True, indent=2))
