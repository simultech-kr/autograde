"""Local Mac rehearsal entry. This file runs under Python 3.12 in isolated mode."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import stat
import subprocess
import sys
import unicodedata

HOME = Path(__file__).resolve().parent
SOURCE = Path("Autograde-Institution-Python/source")
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
RELEASES = ("R10.49.21", "R10.49.22", "R10.49.22-r2", "R10.49.23-focus", "R10.49.24")
FALLBACK = "바로 시연하려면 같은 폴더에서 START.html을 열고 자전거 실습 또는 수업 화면을 선택하세요."


def contents(root):
    """Check every local executable input including framework output and npm.
    Reject external links. Finder metadata is not executable and may be added
    at any time. The manifest itself is pinned from the entry command.
    """
    pins = {}
    for parent, dirs, files in os.walk(root, onerror=_raise):
        base = Path(parent)
        for name in dirs + files:
            path = base / name
            relative = path.relative_to(root).as_posix()
            key = unicodedata.normalize("NFC", relative)
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if key in pins or any(ord(c) < 32 for c in key):
                raise ValueError("경로가 중복되거나 올바르지 않습니다.")
            if stat.S_ISLNK(info.st_mode):
                target = os.readlink(path)
                if (os.path.isabs(target) or not path.resolve(strict=True).is_relative_to(root)
                        or not path.is_file()):
                    raise ValueError("실행 폴더 밖으로 연결된 파일이 있습니다.")
                pins[key] = "link:" + target
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("일반 파일과 내부 링크만 허용합니다.")
            if name == ".DS_Store" or key == "runtime.json":
                continue
            with path.open("rb") as stream:
                pins[key] = file_digest(stream, "sha256").hexdigest()
    return pins


def _raise(error):
    raise error


@contextmanager
def exclusive(path):
    """Keep double-clicks from inspecting the live classroom's temporary TLS files."""
    import fcntl
    with path.open("rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def integrity(root, pin):
    file = root / "runtime.json"
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 8 << 20:
        raise ValueError("실행 파일 목록을 확인하세요.")
    data = file.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("설치 기록이 변경되었습니다.")
    manifest = json.loads(data)
    if (manifest["release"] not in RELEASES or manifest["files"] != contents(root)
            or not (root / SOURCE / "web/.next/BUILD_ID").is_file()):
        raise ValueError("설치 파일이 누락되거나 변경되었습니다.")
    return manifest


def tool(*args):
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, text=True, check=True, timeout=10)
        return proc.stdout.strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None


def engine(image, run=tool):
    if os.environ.get("DOCKER_HOST"):
        return "원격 Docker 설정이 있습니다. Docker Desktop의 로컬 환경에서 열어 주세요."
    context = run("docker", "context", "show")
    if not context or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", context):
        return "Docker Desktop 설치와 현재 연결 설정을 확인하세요."
    host = run("docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}")
    if not host or not host.startswith("unix:///"):
        return "이 Mac의 Docker Desktop을 선택하세요. 원격 채점기에는 연결하지 않습니다."
    if not run("docker", "--context", context, "version", "--format", "{{.Server.Version}}"):
        return "Docker Desktop을 켜고 엔진이 시작될 때까지 기다린 뒤 다시 실행하세요."
    if run("docker", "--context", context, "image", "inspect", image,
           "--format", "{{.Os}}/{{.Architecture}}") != "linux/arm64":
        return "Python 채점기 이미지가 없습니다. 전산 담당자에게 이 판의 Mac용 채점기 등록을 요청하세요."
    os.environ["DOCKER_CONTEXT"] = context
    return None


def ready(manifest):
    failures = []

    def result(name, reason):
        print(("확인 필요" if reason else "준비 완료") + " · " + name + (" — " + reason if reason else ""), flush=True)
        if reason:
            failures.append(name)

    result("Mac", None if (platform.system(), platform.machine(), sys.version_info[:2], os.geteuid() != 0)
           == ("Darwin", "arm64", (3, 12), True) else "Apple Silicon Mac에서 일반 사용자로 실행하세요.")
    node = tool("node", "--version")
    result("수업 포털", None if node and re.fullmatch(r"v26\.\d+\.\d+", node)
           else "준비된 Node.js를 실행할 수 없습니다. 시연 폴더를 새로 준비하세요.")
    result("로컬 HTTPS", None if tool("nginx", "-v") is not None else "Nginx 설치와 실행 경로를 확인하세요.")
    result("Git", None if tool("git", "--version") else "Git을 설치한 뒤 다시 실행하세요.")
    result("Chrome", None if CHROME.is_file() and os.access(CHROME, os.X_OK)
           else "응용 프로그램 폴더에 Google Chrome을 설치하세요.")
    result("채점기", engine(manifest["image"]))
    try:
        import playwright.sync_api
        import cryptography
        import python_multipart
        import greenlet
    except (ImportError, OSError):
        result("Python 실행 환경", "시연용 라이브러리를 로드하지 못했습니다. 새 폴더에 다시 준비하세요.")
    else:
        result("Python 실행 환경", None)
    return not failures


def main():
    with exclusive(Path(__file__)) as acquired:
        if not acquired:
            print("이미 시연 또는 점검이 진행 중입니다. Chrome에서 수업 전환 창을 선택하거나 점검이 끝난 뒤 다시 실행하세요.",
                  file=sys.stderr)
            return 1
        return launch()


def launch():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--manifest", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--diagnose", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    for name in list(os.environ):
        if name.startswith(("NODE_", "PLAYWRIGHT_", "PWDEBUG", "DEBUG", "NEXT_PUBLIC_")):
            os.environ.pop(name, None)
    print("Autograde Python · 시연 파일을 확인합니다.", flush=True)
    try:
        manifest = integrity(HOME, args.manifest)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        print("시연 파일을 확인할 수 없습니다. 이 Mac에서 새 폴더에 다시 준비하세요.", file=sys.stderr)
        return 1
    print(f"Autograde Python · {manifest['release']} · 설치 파일 확인 완료", flush=True)
    packages = HOME / "python-packages"
    sys.path.insert(0, str(packages))
    os.environ["PLAYWRIGHT_NODEJS_PATH"] = str(packages / "playwright/driver/node")
    os.environ["PATH"] = os.pathsep.join((str(packages / "playwright/driver"), str(HOME / "proxy/commands"),
                                         "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
                                         "/usr/sbin", "/sbin", "/Applications/Docker.app/Contents/Resources/bin"))
    if not ready(manifest):
        return 1
    if args.diagnose:
        print("실행 환경 확인 완료 · 실제 채점과 화면 점검은 ‘실행 환경 점검.command’를 사용하세요.")
        return 0
    sys.argv = ["faculty_feedback_live.py"] + (["--check"] if args.check else [])
    try:
        runpy.run_path(str(HOME / sys.argv[0]), run_name="__main__")
    except SystemExit as error:
        if isinstance(error.code, str) and error.code.startswith(("시연 중단", "점검을 취소")):
            print(error.code, file=sys.stderr)
            return 1
        if not error.code:
            return 0
        print("수업 창 시작 실패 · Chrome 실행 권한과 Docker Desktop의 상태를 확인하세요.", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"수업 확인 실패({type(error).__name__}) · 로컬 HTTPS와 채점기 실행 권한을 확인하세요.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        status = main()
    except KeyboardInterrupt:
        status = 130
    if status:
        print(FALLBACK, file=sys.stderr)
    sys.exit(status)
