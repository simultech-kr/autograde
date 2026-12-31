"""Stage a private Apple Silicon rehearsal runtime on the build Mac only.

Never distribute the development environment. Select reviewed RECORD entries
without importing their packages, and install the standard server wheels from
the pinned offline transfer. No pip, console wrappers or package hooks run.
"""
from __future__ import annotations

from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import platform
import re
import sys
import sysconfig
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__:
    from . import delivery_wheels as wheels, institution_setup, portal_notices_python as requirements
    from .delivery_signature.verify import _regular
    from .prepare_offline_classroom import LOCK_PINS
else:
    import delivery_wheels as wheels
    import institution_setup
    import portal_notices_python as requirements
    from delivery_signature.verify import _regular
    from prepare_offline_classroom import LOCK_PINS


SITE = Path(sysconfig.get_path("purelib"))
OFFLINE_PIN = institution_setup.OFFLINE["standard/macos-arm64.zip"]
NODE = "playwright/driver/node"
# SHA-256 of the sorted, selected (path, RECORD hash, size) triples. Replacing
# an installed file AND its RECORD entry must not authorize a different build.
REVIEWED = {
    "playwright": ("1.66.0", "0e49a28b0207249f67b877036b41f411c30f534d6a87997ec8c89f1b34cdbf55"),
    "greenlet": ("3.5.6", "5b2401b8bce81a8e9f6acd521980bd1ed7f7d16280790929286ee4bc16750445"),
}


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _read(path, limit):
    with _regular(path) as (stream, size):
        _check(0 < size <= limit, "시연용 Python 입력 파일 크기가 다릅니다.")
        data = stream.read(size + 1)
        _check(len(data) == size, "읽는 중에 시연용 파일이 변경되었습니다.")
    return data


def _records(package, info, pin):
    raw = _read(SITE / info / "RECORD", 128 << 10)
    entries = []
    for name, fingerprint, size in csv.reader(StringIO(raw.decode("utf-8")), strict=True):
        root, _, tail = name.partition("/")
        if "__pycache__" in name or name.endswith((".pyc", ".pyo")):
            continue
        if root == info:
            if tail not in {"METADATA", "WHEEL", "top_level.txt"} and not tail.startswith("licenses/"):
                continue
        elif root != package:
            continue  # e.g. an absolute development interpreter in a console script
        elif package == "greenlet":
            if tail not in {"__init__.py", "_greenlet.cpython-312-darwin.so"}:
                continue
        elif tail == "__main__.py" or tail.startswith(("driver/package/bin/", "driver/package/types/")):
            continue
        _check(all(part not in (".", "..") and re.fullmatch(r"[a-zA-Z0-9._!+-]+", part)
                   for part in name.split("/")) and re.fullmatch(r"sha256=[a-zA-Z0-9_-]{43}", fingerprint)
               and size.isdecimal(), "시연 도구의 RECORD 항목을 확인하세요.")
        entries.append((name, fingerprint, int(size)))
    reviewed = json.dumps(sorted(entries), separators=(",", ":")).encode("ascii")
    _check(sha256(reviewed).hexdigest() == pin, f"{info}의 시연용 파일 목록이 다릅니다.")
    return sorted(entries)


def _hash(h):
    return "sha256=" + urlsafe_b64encode(h.digest()).rstrip(b"=").decode("ascii")


def _destination(folder, name):
    path = folder / name
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o700 if name == NODE else 0o600), "wb")


def _record(folder, info, entries):
    name = info + "/RECORD"
    data = StringIO(newline="")
    csv.writer(data, lineterminator="\n").writerows([*sorted(entries), (name, "", "")])
    with _destination(folder, name) as stream:
        stream.write(data.getvalue().encode("utf-8"))


def _tool(folder, package, version, pin):
    info = f"{package}-{version}.dist-info"
    entries = _records(package, info, pin)
    for name, fingerprint, size in entries:
        with _regular(SITE / name) as (src, actual):
            _check(actual == size, f"{package}의 설치 파일 크기가 다릅니다.")
            checksum = sha256()
            with _destination(folder, name) as dst:
                while block := src.read(1 << 20):
                    checksum.update(block)
                    dst.write(block)
            _check(_hash(checksum) == fingerprint, f"{package}의 설치 파일 지문이 다릅니다.")
    _record(folder, info, entries)


def _wheel(folder, raw, match):
    _, distribution, version = match.groups()
    stem = f"{distribution}-{version}"
    info = stem + ".dist-info"
    entries = []
    with ZipFile(BytesIO(raw)) as wheel:
        wheels._inspect(wheel, match, {})
        for name, member in wheels._members(wheel).items():
            if name == info + "/RECORD" or name.startswith(stem + ".data/scripts/"):
                continue
            _check(".data/" not in name and "__pycache__" not in name and not name.endswith((".pth", ".pyc", ".pyo"))
                   and member.file_size < 32 << 20, "지원하지 않는 시연용 wheel 구성입니다.")
            data = wheel.read(member)
            with _destination(folder, name) as out:
                out.write(data)
            entries.append((name, _hash(sha256(data)), len(data)))
    _record(folder, info, entries)


def _server(folder, source, transfer):
    lock = _read(source / "release/server-requirements.txt", 1 << 20)
    _check(sha256(lock).hexdigest() == LOCK_PINS["server-requirements.txt"], "표준판 Python 의존성 명세가 다릅니다.")
    required = requirements._requirements(lock)
    raw = _read(transfer, 112 << 20)
    _check(sha256(raw).hexdigest() == OFFLINE_PIN, "표준판 Mac arm64 의존성 ZIP 지문을 확인하세요.")
    with ZipFile(BytesIO(raw)) as archive:
        for entry in archive.infolist():
            if not entry.filename.startswith("wheels/"):
                continue
            match = wheels.WHEEL.fullmatch("server/offline/" + entry.filename.removeprefix("wheels/"))
            _check(match, "시연용 wheel 파일명이 다릅니다.")
            package = wheels._canonical(match[2])
            if package not in required:
                continue  # QA-only dependencies are outside the runtime.
            version, pins = required.pop(package)
            wheel = wheels._read(archive, entry, 32 << 20)
            _check(version == match[3] and sha256(wheel).hexdigest() in pins, "시연용 wheel과 설치 명세가 다릅니다.")
            _wheel(folder, wheel, match)
    _check(not required, "시연에 필요한 Python 패키지가 누락되었습니다.")


def stage(runtime: Path, source: Path, offline_zip: Path) -> None:
    """Install into a fresh .live directory and publish only a complete tree."""
    _check((platform.system(), platform.machine(), sys.version_info[:2]) == ("Darwin", "arm64", (3, 12))
           and os.geteuid() != 0, "Apple Silicon Mac에서 일반 계정의 Python 3.12로 준비하세요.")
    dest = runtime / "python-packages"
    _check(runtime.absolute() == runtime.resolve(strict=True) and not os.path.lexists(dest),
           "시연용 Python 폴더가 이미 있거나 경로가 올바르지 않습니다.")
    with TemporaryDirectory(dir=runtime, prefix=".staging-python-") as temp:
        folder = Path(temp) / "packages"
        folder.mkdir(mode=0o700)
        _server(folder, source, offline_zip)
        for package, (version, pin) in REVIEWED.items():
            _tool(folder, package, version, pin)
        _check(os.access(folder / NODE, os.X_OK), "시연용 브라우저 실행 도구의 권한을 확인하세요.")
        _check(not os.path.lexists(dest), "새 시연용 Python 폴더가 필요합니다.")
        folder.rename(dest)
