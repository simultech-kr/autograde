"""Maintain the four installed Python RECORDs changed by Mac classroom signing.

Build.json describes the reviewed inputs. describe() reports the output bytes.
The separate payload and signature checks must establish native code identity.
This module never executes code from an inspected bundle.
"""
from __future__ import annotations

from base64 import urlsafe_b64encode
from hashlib import file_digest, sha256
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


ENGINE = "Contents/Resources/Engine/"
PACKAGES = ENGINE + "Python/packages/"
# Each tuple identifies one installed file, the original RECORD digest in the
# reviewed ZIPs, and the same digest with only that row's hash and size blank.
# The latter still binds the filename, position, all other rows and line endings.
_PINS = {
    "cffi-2.1.1": (
        "_cffi_backend.cpython-312-darwin.so",
        "69831ab60dd9da5bd02b2716a5f480bc43148d6abdd6c9441d65c1d54b97bc77",
        "7a592f2698016432f4de6228fc82c5a0fda6508ac44935af2080f1cbc0f88c82",
    ),
    "cryptography-50.0.2": (
        "cryptography/hazmat/bindings/_rust.abi3.so",
        "4d5a6d3044a0a0f0805c50a2bb846519272d9105d02d6357a5475230537680ad",
        "a9b9c881b6b96de99a35850223a83dbb622110e3f7f904ba73cb29c99340a692",
    ),
    "greenlet-3.5.6": (
        "greenlet/_greenlet.cpython-312-darwin.so",
        "0897eb2d18f64936524289e950e7112ca35d097df99422172475e9325b399c4c",
        "e9ea9a99fa78c4cb21ab7cce88c148627b98cf149a612fbfe91ddb370cd1df73",
    ),
    "playwright-1.66.0": (
        "playwright/driver/node",
        "cd2e01fad1f9974cdeec6de8d7476f189e485233a12f6dc6b158db787f27a202",
        "dc9c44063de5370ac1ca405888b7f06cc2ccae03c9593280fe41a39b55128b08",
    ),
}
RECORDS = tuple(PACKAGES + name + ".dist-info/RECORD" for name in _PINS)


def _file(app, name, limit=192 << 20):
    path = app / name
    resolved = path.resolve()
    root = app.resolve()
    if app.is_symlink() or not resolved.is_relative_to(root) or resolved != root / name:
        raise ValueError(f"설치 파일 경로 또는 링크를 확인하세요. {name}")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
        raise ValueError(f"설치 파일 형식, 링크 또는 크기를 확인하세요. {name}")
    return path


def _digest(app, name):
    with _file(app, name).open("rb") as stream:
        return file_digest(stream, "sha256").digest(), os.fstat(stream.fileno()).st_size


def _row(app, name):
    digest, size = _digest(app, PACKAGES + name)
    return name.encode() + b",sha256=" + urlsafe_b64encode(digest).rstrip(b"=") + b"," + str(size).encode() + b"\n"


def _updates(app, *, signing):
    updates = {}
    for name, (native, original, masked) in zip(RECORDS, _PINS.values(), strict=True):
        record = _file(app, name, 64 << 10)
        data = record.read_bytes()
        if signing and sha256(data).hexdigest() != original:
            raise ValueError(f"서명 전 RECORD가 원본과 다릅니다. {name}")
        # These four generated RECORDs use LF and contain no quoted fields.
        # Validate the immutable bytes before following any paths from the data.
        prefix = native.encode() + b","
        rows = data.splitlines(keepends=True)
        matches = [i for i, row in enumerate(rows) if row.startswith(prefix)]
        if len(matches) != 1:
            raise ValueError(f"RECORD 서명 대상이 없거나 중복됩니다. {name}")
        index = matches[0]
        rows[index] = prefix + b",\n"
        if sha256(b"".join(rows)).hexdigest() != masked:
            raise ValueError(f"RECORD에 허용되지 않은 변경이 있습니다. {name}")
        for i, row in enumerate(rows[:-1]):  # Last row is the hashless RECORD itself.
            filename = row.partition(b",")[0].decode()
            actual = _row(app, filename)
            if i == index:
                rows[i] = actual
            elif row != actual:
                raise ValueError(f"설치 파일이 RECORD와 다릅니다. {filename}")
        expected = b"".join(rows)
        if expected != data:
            updates[record] = expected
    return updates


def verify(app: Path) -> None:
    """Require every recorded file's actual bytes and size to match its row."""
    if _updates(app, signing=False):
        raise ValueError("서명된 파일과 Python RECORD의 해시 또는 크기가 다릅니다.")


def refresh(app: Path) -> None:
    """Refresh only the staged copy between signing native files and the app."""
    if app.resolve().is_relative_to(Path(__file__).resolve().parents[2] / "output"):
        raise ValueError("배포 원본 대신 임시 작업 사본을 사용하세요.")
    # Check the complete set before writing anything. A failed signing run
    # discards the entire private staging directory.
    for record, expected in _updates(app, signing=True).items():
        with NamedTemporaryFile(dir=record.parent, delete=False) as temp:
            temp.write(expected)
        os.replace(temp.name, record)
    verify(app)


def describe(app: Path) -> dict:
    """Return post-signing engine hashes without modifying input provenance."""
    names = [ENGINE + name for name in (
        "Python/bin/python3", "Proxy/bin/nginx", "Proxy/libexec/nginx",
        "Proxy/lib/libcrypto.4.dylib", "Proxy/lib/libssl.4.dylib", "Proxy/lib/libpcre2-8.0.dylib",
    )]
    names.extend(PACKAGES + row[0] for row in _PINS.values())
    report = {}
    for name in sorted(names):
        digest, size = _digest(app, name)
        report[name] = dict(sha256=digest.hex(), size_bytes=size)
    return report
