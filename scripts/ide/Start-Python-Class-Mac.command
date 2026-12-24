#!/bin/bash
# R10.14 instructor pilot. Only the two verified local release archives are used.
set -eu
umask 077
cd -P -- "$(/usr/bin/dirname "$0")"
export PATH="/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:$HOME/.docker/bin"
unset PYTHONHOME PYTHONPATH
if ! command -v python3.12 >/dev/null; then
  echo '교수자 Mac에 Python 3.12가 필요합니다. 학생 PC에서는 별도 설치 없이 연습할 수 있습니다.' >&2
  exit 1
fi
exec python3.12 -IB - "$@" 3<&0 <<'PY'
from pathlib import Path
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path.cwd()
APP = "Autograde IDE.app"
CODE = "9c24f4642936a706a1388c8b5146cf86fc85fbc490269cc99e7edfa4102e16bb"
IDE = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
CLASS = "0327931ecc0fc81c2e00888dbfcb5c139667905496a0bbdc505df4c71b809990"


def need(value, reason):
    if not value:
        raise SystemExit("시연 준비 중단 · " + reason)


def extract(directory, name, pin):
    # Verify a private copy so a change to the original cannot race extraction.
    path = ROOT / name
    message = name + " 파일을 확인할 수 없습니다. 교수자 ZIP 전체를 새 폴더에 풀어 주세요."
    need(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size < 700 << 20, message)
    target = directory / name
    with path.open("rb") as source, target.open("xb+") as copy:
        shutil.copyfileobj(source, copy)
        copy.seek(0)
        need(hashlib.file_digest(copy, "sha256").hexdigest() == pin, message)
    subprocess.run(["/usr/bin/ditto", "-x", "-k", target, directory], check=True, timeout=300)
    target.unlink()


def verify(app):
    error = "이 폴더의 IDE가 시연판과 일치하지 않습니다. 기존 앱을 덮어쓰지 않았습니다. 새 폴더에서 시작하세요."
    need(app.is_dir() and app.resolve() == app, error)
    meta = subprocess.run(["/usr/bin/codesign", "--display", "--verbose=4", app],
                          capture_output=True, timeout=15)
    need(meta.returncode == 0 and ("CandidateCDHashFull sha256=" + CODE).encode() in meta.stderr.splitlines(), error)
    need(subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app],
                        capture_output=True, timeout=120).returncode == 0, error)


def start():
    need(sys.argv[1:] in ([], ["--check"]), "파일을 두 번 클릭하거나 --check로 점검하세요.")
    need(platform.system() == "Darwin" and platform.machine() == "arm64", "Apple Silicon Mac에서 실행하세요.")
    check = bool(sys.argv[1:])
    os.dup2(3, 0)
    os.close(3)
    app = ROOT / APP
    print("Python 반복문 수업 · 교수자 자료와 전용 IDE를 확인합니다.", flush=True)
    with tempfile.TemporaryDirectory(prefix="ag-show-", dir="/private/tmp") as scratch:
        directory = Path(scratch)
        extract(directory, "Autograde-Python-Class.zip", CLASS)
        if not os.path.lexists(app):
            print("처음 한 번만 이 폴더에 IDE를 설치합니다. 압축을 푸는 동안 창을 열어 두세요.", flush=True)
            with tempfile.TemporaryDirectory(prefix=".ag-app-", dir=ROOT) as temp:
                extract(Path(temp), APP + ".zip", IDE)
                candidate = Path(temp) / APP
                verify(candidate)
                # Fail closed if a concurrent launch created the destination.
                need(not os.path.lexists(app), "다른 시작 창을 닫고 다시 실행하세요.")
                os.rename(candidate, app)
        verify(app)
        lesson = directory / "Autograde-Python-Class"
        scripts = lesson / "teacher/server/scripts"
        student = lesson / "student/Autograde-Python-Lab.html"
        subprocess.run([scripts / "prepare-python-demo.command", "--prepare-only"], check=True, cwd=scripts)
        if check:
            subprocess.run([scripts / "demo-python.command", "--check", "--lab", "signal"], check=True, cwd=scripts)
            print("점검 완료 · IDE 서명, 임시 수업과 실제 채점을 확인했습니다. 학생 IDE의 화면 조작은 별도입니다.")
            return
        print("시연 전용 수업이 열립니다. 학생 IDE 열기 → 수령 코드 발급 순서로 진행하세요.", flush=True)
        print("종료할 때 학생 IDE에서 실습을 끝낸 뒤 시연 끝내기를 누르세요. 브라우저 다운로드는 직접 정리하세요.", flush=True)
        if subprocess.run(["/usr/bin/open", "-a", "Google Chrome", student]).returncode:
            print("Chrome을 열지 못했습니다. 학생용 연습 ZIP을 별도로 열어 주세요.", flush=True)
        subprocess.run([scripts / "teach-python.command", "--runtime", "docker", "--lab", "signal",
                        "--browser-lab", student, "--mac-ide-app", app], cwd=scripts, check=True)


try:
    start()
except (OSError, subprocess.SubprocessError):
    sys.exit("준비를 마치지 못했습니다. 위 안내와 쓰기 권한, 디스크 여유 공간, Git과 Docker Desktop 실행 상태를 확인하세요.")
except KeyboardInterrupt:
    sys.exit("시연을 중단했습니다. 내려받은 파일은 별도로 정리하세요.")
PY
