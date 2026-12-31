"""Build-time staging for the private, movable Apple Silicon classroom rehearsal.

Only reviewed CPython files, locked server wheels, and the checked browser driver
are included. Do not ship a virtualenv, launch scripts or the developer's cache.
Run bin/python3 -IBS and add the adjacent packages directory explicitly.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import mac_rehearsal_runtime as deps, mac_trial_runtime as cpython
else:
    import mac_rehearsal_runtime as deps
    import mac_trial_runtime as cpython

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / ".cache/python-institution-build" / cpython.ARTIFACT
OFFLINE_ZIP = ROOT.parent / "output/Autograde-Python-R10.49.19/operations/offline/standard/macos-arm64.zip"
EXE = "bin/python3"
NODE = "packages/" + deps.NODE
NOTICE = cpython.NOTICES
NODE_SHA256 = "01664f317e265db40aafb46abcc7c3800fda6f315a07349219d9041da0722e8b"


def _interpreter(root: Path, archive: Path):
    inventory = {}
    for name, data, executable in cpython.files(archive):
        inventory[name] = [sha256(data).hexdigest(), executable]
        if name == cpython.RUNTIME + cpython.EXE and executable:
            relative = EXE  # ordinary file, not a symlink to a host interpreter
        elif name.startswith((cpython.RUNTIME + cpython.LIB, NOTICE)) and not executable:
            relative = name.removeprefix(cpython.RUNTIME)
        else:
            raise ValueError("전용 Python 배포 구성에 예기치 않은 항목이 있습니다.")
        if any(part in {"", ".", ".."} for part in relative.split("/")):
            raise ValueError("전용 Python 설치 경로가 올바르지 않습니다.")
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as f:
            f.write(data)
        target.chmod(0o700 if executable else 0o600)
    cpython.verify(inventory)


def _dependencies(root: Path, work: Path, offline_zip: Path):
    # Recreate the exact server lock from this checkout, without reading an
    # installed classroom or letting uv download dependencies or tools.
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("빌드 Mac에 uv 0.10.9가 필요합니다.")
    env = dict(PATH="/usr/bin:/bin", HOME=str(work), TMPDIR=str(work))
    if subprocess.check_output([uv, "--version"], env=env, text=True, timeout=10).split()[:2] != ["uv", "0.10.9"]:
        raise ValueError("검토한 uv 0.10.9를 사용하세요.")
    lock = subprocess.check_output([
        uv, "export", "--offline", "--no-cache", "--no-config", "--no-python-downloads",
        "--python", sys.executable, "--locked", "--extra", "server", "--no-dev", "--no-emit-project",
        "--no-header"], cwd=ROOT, env=env, timeout=45)
    (work / "release").mkdir()
    (work / "release/server-requirements.txt").write_bytes(lock)
    # stage() checks lock and carrier hashes, wheel RECORDs, and the exact
    # selected Playwright and greenlet RECORD entries, including all notices.
    deps.stage(work, work, offline_zip)
    (work / "python-packages").rename(root / "packages")
    (root / NOTICE / "server-requirements.txt").write_bytes(lock)
    if sha256((root / NODE).read_bytes()).hexdigest() != NODE_SHA256:
        raise ValueError("브라우저 실행 도구의 Node 지문이 다릅니다.")


def _check_load_commands(commands: str, count: int):
    # LC_ID_DYLIB is the library's own install name, not a dependency.
    if len(re.findall(r"(?m)^\s*cmd LC_BUILD_VERSION$", commands)) != count:
        raise ValueError("네이티브 실행 파일의 arm64 정보를 확인하세요.")
    for values in re.split(r"(?m)^Load command \d+\n", commands)[1:]:
        command = re.search(r"(?m)^\s*cmd (LC_\w+)$", values)
        if not command:
            raise ValueError("네이티브 라이브러리 목록을 읽을 수 없습니다.")
        name = command[1]
        if name == "LC_RPATH":
            allowed = ("@loader_path/../..", "@executable_path/../lib")
            paths = re.findall(r"(?m)^\s*path (.+?) \(offset ", values)
            ok = len(paths) == 1 and paths[0] in allowed
        elif name != "LC_ID_DYLIB" and ("DYLIB" in name or "DYLINKER" in name):
            paths = re.findall(r"(?m)^\s*name (.+?) \(offset ", values)
            ok = (len(paths) == 1 and paths[0].startswith(("/usr/lib/", "/System/Library/"))
                  and ".." not in Path(paths[0]).parts)
        else:
            continue
        if not ok:
            raise ValueError("Mac 기본 라이브러리 이외의 외부 경로가 발견되었습니다.")


def _native(root: Path) -> int:
    files = [EXE, NODE, *sorted(p.relative_to(root).as_posix() for p in root.rglob("*.so"))]
    env = dict(PATH="/usr/bin:/bin")
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--arch", "arm64", *files],
                   env=env, cwd=root, check=True, timeout=60)
    commands = subprocess.check_output(["/usr/bin/otool", "-arch", "arm64", "-l", *files],
                                       env=env, cwd=root, text=True, timeout=60)
    _check_load_commands(commands, len(files))
    return len(files)


_PROBE = """
import sys
from pathlib import Path
root = Path(sys.executable).resolve().parents[1]
if Path(sys.prefix) != root or sys.version_info[:3] != (3, 12, 16):
    raise ValueError("Unexpected interpreter")
sys.path.insert(0, str(root / "packages"))
import ctypes, sqlite3, ssl, _cffi_backend, greenlet, openpyxl, pyjevsim, python_multipart, uvicorn
from cryptography.fernet import Fernet
from playwright.sync_api import sync_playwright
if any(not Path(p).resolve().is_relative_to(root) for p in sys.path):
    raise ValueError("Unexpected import path")
with sync_playwright() as p:
    if p.chromium.name != 'chromium':
        raise ValueError("Browser driver unavailable")
"""


def probe(root: Path):
    """Check a relocated tree without user site, PYTHONPATH, external Node, or browser downloads."""
    root = root.resolve(strict=True)
    with TemporaryDirectory(dir=root.parent) as tmp:
        env = dict(HOME=tmp, TMPDIR=tmp, PATH="/usr/bin:/bin:/usr/sbin:/sbin")
        subprocess.run([root / EXE, "-IBS", "-c", _PROBE], cwd=tmp, env=env, check=True, timeout=60)
        if subprocess.check_output([root / NODE, "--version"], cwd=tmp, env=env, timeout=30).strip() != b"v26.15.0":
            raise ValueError("검증한 Node 버전이 아닙니다.")


def stage(dest: Path, *, archive: Path = ARCHIVE, offline_zip: Path = OFFLINE_ZIP) -> dict:
    """Publish into a new private folder only after all checks pass, with no external paths."""
    dest = dest.absolute()
    if os.path.lexists(dest) or dest.parent.resolve(strict=True) != dest.parent or not dest.parent.is_dir():
        raise ValueError("기존 파일이나 링크가 없는 새 Python 폴더를 지정하세요.")
    with TemporaryDirectory(dir=dest.parent, prefix=".bicycle-python-") as tmp:
        work = Path(tmp)
        root = work / "runtime"
        root.mkdir(mode=0o700)
        _interpreter(root, archive)
        _dependencies(root, work, offline_zip)
        count = _native(root)
        moved = work / "이동 확인"
        root.rename(moved)
        probe(moved)
        report = dict(python="3.12.16", executable=EXE, packages="packages", node=NODE,
                      node_version="26.15.0", node_sha256=NODE_SHA256, architecture="arm64",
                      native_files_checked=count, python_archive_sha256=cpython.ARCHIVE_SHA256,
                      python_tree_sha256=cpython.TREE_SHA256, offline_zip_sha256=deps.OFFLINE_PIN,
                      server_requirements_sha256=deps.LOCK_PINS["server-requirements.txt"],
                      browser_tool_records={k: list(v) for k, v in deps.REVIEWED.items()})
        (moved / NOTICE / "runtime.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if os.path.lexists(dest):
            raise ValueError("새 Python 폴더가 필요합니다.")
        moved.rename(dest)
    return report
