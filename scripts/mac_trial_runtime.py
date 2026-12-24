"""Select the private CPython interpreter from a pinned offline full build.

The install-only archive omits the distribution's build metadata and license
bundle. Keep these side by side with the shipped file inventory.
"""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

ARTIFACT = "cpython-3.12.16+20261215-aarch64-apple-darwin-pgo+lto-full.tar.zst"
ORIGIN = ("https://github.com/astral-sh/python-build-standalone/releases/download/"
          "20261215/" + ARTIFACT.replace("+", "%2B"))
ARCHIVE_SHA256 = "048c169011966390a1532ff083434b22a8e2fbbf8d70d8a315f4ed1b65152ba2"
EXE = "bin/python3.12"
LIB = "lib/python3.12/"
RUNTIME = ".local/python/"
NOTICES = "notices/private-python/"
# Digest over every selected filename, its checksum and executable bit, including notices.
TREE_SHA256 = "af31ced56601d446ea228984d82e718e62f412c1ad61b607d44fb4c41b3d15d8"


def select(name):
    if name == EXE:
        return True
    if not name.startswith(LIB):
        return False
    rel = Path(name.removeprefix(LIB))
    # Interpreter-only deployment. Keep the ensurepip wheel (and its notices),
    # but no global pip, SDK/static library, test suite or Tcl/Tk GUI tools.
    if set(rel.parts) & {"config-3.12-darwin", "site-packages", "__pycache__", "test", "tests",
                         "idlelib", "tkinter", "turtledemo"}:
        return False
    if rel.name == "turtle.py" or rel.name.startswith(("_tkinter.", "_test", "_ctypes_test.", "_xxtest")):
        return False
    return not name.endswith((".pyc", ".pyo"))


def tree_digest(index):
    items = {key: value for key, value in index.items() if key.startswith((RUNTIME, NOTICES))}
    return sha256(json.dumps(items, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify(index):
    if tree_digest(index) != TREE_SHA256:
        raise ValueError("전용 Python 파일 목록, 권한 또는 원본 해시가 다릅니다.")


def files(archive):
    # Check exactly the bytes used for extraction, not just the path. Apple's
    # libarchive supports zstd on the build host without an external package.
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size != 48432148:
        raise ValueError(f"전용 Python 원본을 확인하세요. {ARTIFACT}")
    data = archive.read_bytes()
    if sha256(data).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("전용 Python 배포 파일의 SHA-256이 일치하지 않습니다.")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["/usr/bin/tar", "-xf", "-", "-C", tmp, "python/install/" + EXE,
                        "python/install/" + LIB.rstrip("/"), "python/licenses", "python/PYTHON.json"],
                       input=data, check=True, timeout=90)
        root = Path(tmp) / "python"
        metadata = json.loads((root / "PYTHON.json").read_bytes())
        if (metadata["python_version"], metadata["target_triple"], metadata["python_exe"]) != (
                "3.12.16", "aarch64-apple-darwin", "install/" + EXE):
            raise ValueError("전용 Python 버전과 아키텍처를 확인하세요.")
        for item in sorted(root.rglob("*")):
            if item.is_symlink() or not (item.is_dir() or item.is_file()):
                raise ValueError("전용 Python 원본에는 일반 파일만 허용됩니다.")
            if item.is_dir():
                continue
            name = item.relative_to(root).as_posix()
            if name.startswith("install/"):
                name = name.removeprefix("install/")
                if select(name):
                    yield RUNTIME + name, item.read_bytes(), name == EXE
            else:
                yield NOTICES + name, item.read_bytes(), False
        record = {"source": ORIGIN, "sha256": ARCHIVE_SHA256, "version": "3.12.16",
                  "scope": "Autograde Python Mac trial only. See PYTHON.json and licenses/ for upstream details."}
        yield NOTICES + "SOURCE.json", (json.dumps(record, indent=2) + "\n").encode(), False
