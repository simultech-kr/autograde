"""Opt-in restart check for a trusted, locally prepared Mac --history classroom.

Run on the Apple Silicon preparation Mac with Docker Desktop and Chrome ready.
No existing lecture is stopped. Only this check's own child receives TERM.
"""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import platform
import select
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time


STAGE = "준비 중 · 교수자·학생 포털, 로그인, 채점 API".encode()
STOPPED = "점검을 취소했습니다.".encode()
READY = "포털·로그인·채점 API 8개 경로 확인".encode()
GRADED = "점검 통과 · 실제 3건 채점".encode()
FINISHED = "시연 종료 · 임시 수업을 정리했습니다.".encode()


class CheckFailed(Exception):
    """Only fixed, non-sensitive messages may be displayed."""


def require(ok, message):
    if not ok:
        raise CheckFailed(message)


def private(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(kind and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "본인만 접근할 수 있는 설치 폴더와 일반 파일이 필요합니다.")


def verify_installation(home):
    """Validate against this checkout's launcher, not code imported from --home."""
    require(home.is_absolute() and home.resolve(strict=True) == home,
            "직접 준비한 Mac 시연 폴더의 실제 절대 경로를 지정하세요.")
    private(home, directory=True)
    runtime = home / ".live"
    private(runtime, directory=True)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from scripts import prepare_python_rehearsal as build
        from scripts.faculty_tryout import mac_start
    finally:
        sys.path.pop(0)
    command = home / build.CHECK
    manifest = runtime / "runtime.json"
    private(command)
    private(manifest)
    require(manifest.stat().st_size <= 8 << 20 and command.stat().st_size <= 8192 and os.access(command, os.X_OK),
            "설치 기록과 점검 실행 파일을 확인하세요.")
    pin = sha256(manifest.read_bytes()).hexdigest()
    launcher = sha256(Path(mac_start.__file__).read_bytes()).hexdigest()
    require(command.read_bytes() == build.launcher(launcher, pin, check=True).encode(),
            "검증된 점검용 실행 파일이 아닙니다.")
    data = mac_start.integrity(runtime, pin)
    require(data["release"] == build.HISTORY_RELEASE
            and data["files"].get("mac_room.py") == sha256((build.TEMPLATES / "mac_room.py").read_bytes()).hexdigest()
            and data["files"].get("launch.py") == launcher,
            "임시 인증서를 분리하는 새 Mac --history 설치본을 준비하세요.")
    return command, pin


def interrupt_at_portal(child, runtime, scratch):
    output = bytearray()
    deadline = time.monotonic() + 150
    while STAGE not in output:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([child.stdout], [], [], remaining)[0]:
            break
        chunk = os.read(child.stdout.fileno(), 8192)
        if not chunk:
            break
        output.extend(chunk)
        require(len(output) <= 256 << 10, "시작 단계에서 예상보다 많은 출력이 발생했습니다.")
    require(STAGE in output and child.poll() is None, "포털 점검 단계에 진입하지 못했습니다. 다른 시연이 실행 중인지 확인하세요.")
    require(not any(runtime.glob("Autograde-Institution-Python/source/build/tls-class-*")),
            "설치 폴더에서 임시 TLS 자료를 발견했습니다.")
    keys = list(scratch.glob("feedback-*/https-*/leaf.key"))
    require(len(keys) == 1, "현재 점검 전용 임시 인증서 위치를 확인할 수 없습니다.")
    private(keys[0])
    child.send_signal(signal.SIGTERM)
    output.extend(child.communicate(timeout=65)[0])
    require(child.returncode != 0 and STOPPED in output and b"Traceback" not in output,
            "중단 요청이 정상 처리되지 않았습니다.")


def run_once(command, scratch, *, interrupt):
    # Do not inherit shell hooks, proxy settings or an existing browser profile.
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_CONFIG")
           if k in os.environ}
    env.update(PATH="/usr/bin:/bin", TMPDIR=str(scratch), LANG="en_US.UTF-8")
    with subprocess.Popen([str(command)], cwd=command.parent, stdin=subprocess.DEVNULL, env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
                          start_new_session=True) as child:
        try:
            if interrupt:
                interrupt_at_portal(child, command.parent / ".live", scratch)
            else:
                output, _ = child.communicate(timeout=150)
                require(child.returncode == 0 and all(marker in output for marker in (READY, GRADED, FINISHED)),
                        "재시작 후 포털 점검, 실제 채점 또는 정리 확인에 실패했습니다.")
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=65)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=10)
    require(not any(scratch.glob("feedback-*")) and not any(scratch.rglob("leaf.key")),
            "점검이 끝난 뒤 임시 수업 자료가 남았습니다.")


def verify(home):
    require(platform.system() == "Darwin" and platform.machine() == "arm64"
            and sys.version_info[:2] == (3, 12) and os.geteuid() != 0,
            "Apple Silicon Mac의 일반 사용자 계정에서 Python 3.12로 실행하세요.")
    os.umask(0o077)
    command, pin = verify_installation(home)
    for interrupt in (True, False):
        print("포털 준비 중 점검 프로세스 중단" if interrupt else "같은 설치본에서 새 모의 수업 점검", flush=True)
        with TemporaryDirectory(prefix="ag-restart-", dir="/private/tmp") as private_tmp:
            run_once(command, Path(private_tmp), interrupt=interrupt)
        require(verify_installation(home) == (command, pin), "시연 설치 파일이 변경되었습니다.")
    print("PASS · 정상 중단, 임시 수업 삭제, 재실행, 8개 경로와 실제 채점 3건, 설치 파일 일치")


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "사용법은 --help에서 확인하세요.\n")


if __name__ == "__main__":
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--home", required=True, type=Path, metavar="TRUSTED_ABSOLUTE_MAC_FOLDER",
                        help="Absolute path of a private Mac --history build you prepared and trust")
    options = parser.parse_args()
    try:
        verify(options.home)
    except CheckFailed as issue:
        raise SystemExit(str(issue)) from None
    except KeyboardInterrupt:
        raise SystemExit("재시작 점검을 취소했습니다.") from None
    except Exception:
        raise SystemExit("재시작 점검 실패 · 설치 파일과 실행 환경을 확인하세요.") from None
