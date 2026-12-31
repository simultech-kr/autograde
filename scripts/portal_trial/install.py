"""Private, offline installer for the two-role Mac classroom. Stdlib only."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import unicodedata
from zipfile import BadZipFile, ZipFile
import zlib

INDEX = "REPLACE_WITH_INVENTORY_SHA256"
VERSION = "10.49.2"
BUILD = "1049.2"
INSTALL_DIR = "AutogradeTrial-" + BUILD.replace(".", "-")
MINIMUM = "15.0"
APP = "Autograde Python.app"
GRADER = "Autograde-Python-Grader-linux-arm64.pyz"
SYSTEM = "/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin"
LIMIT = 1024 * 1024 * 1024


class InstallationError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise InstallationError(message)


def inventory(archive, pin):
    invalid = "설치 파일 목록이 손상됐습니다. 담당자에게 원본과 SHA-256을 다시 받으세요."
    entries = archive.infolist()
    require(2 < len(entries) <= 20000 and archive.getinfo("index.json").file_size <= 6 << 20, invalid)
    raw = archive.read("index.json")
    require(sha256(raw).hexdigest() == pin, invalid)
    index = json.loads(raw)
    require(isinstance(index, dict) and len(index) + 2 == len(entries), invalid)
    require({"__main__.py", "index.json", *index} == {entry.filename for entry in entries}, invalid)
    seen = set()
    total = 0
    for name, record in index.items():
        require(name.startswith((".local/", ".runtime/", APP + "/", "notices/", "wheels/")), invalid)
        require(not any(p in ("", ".", "..") for p in name.split("/"))
                and not re.search(r"[\\:\x00-\x1f]", name), invalid)
        key = unicodedata.normalize("NFD", name.casefold())
        require(key not in seen, invalid)
        seen.add(key)
        entry = archive.getinfo(name)
        total += entry.file_size
        require(entry.file_size <= 192 << 20 and total <= LIMIT, invalid)
        require(isinstance(record, list) and len(record) == 2 and isinstance(record[0], str)
                and re.fullmatch("[0-9a-f]{64}", record[0])
                and type(record[1]) is bool, invalid)
    require(not any(str(p) in seen for key in seen for p in Path(key).parents), invalid)
    return index


def transfer(archive, index, root=None):
    for name, (digest, executable) in index.items():
        with archive.open(name) as stream:
            data = stream.read()
        require(sha256(data).hexdigest() == digest, "설치 파일 내용이 변경됐습니다. 원본을 다시 받으세요.")
        if root is not None:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(data)
            path.chmod(0o700 if executable else 0o600)


def check_target(root):
    require(root.is_absolute() and root.resolve() == root and not re.search(r"[\s:\x00-\x1f]", str(root)),
            "시연 폴더는 공백·콜론·심볼릭 링크 없이 실제 경로로 지정하세요.")
    require(not os.path.lexists(root), "이미 사용 중인 폴더입니다. 기존 폴더를 유지하고 새 경로를 지정하세요.")
    require(root.parent.is_dir(), "상위 폴더를 먼저 만드세요.")
    require(shutil.disk_usage(root.parent).free >= 2 * LIMIT, "설치할 디스크에 2 GiB 이상 여유 공간이 필요합니다.")


def check_host():
    require(sys.version_info[:2] == (3, 12) and sys.implementation.name == "cpython",
            "venv와 ensurepip를 포함한 CPython 3.12로 실행하세요.")
    major = platform.mac_ver()[0].split(".")[0]
    require(platform.system() == "Darwin" and platform.machine() == "arm64"
            and major.isdigit() and int(major) >= int(MINIMUM.split(".")[0]), "이 시험본은 Apple Silicon Mac과 macOS 15 이상이 필요합니다.")
    require(os.geteuid() != 0, "관리자 권한 없이 시연할 사용자 계정에서 실행하세요.")
    require(os.access("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", os.X_OK),
            "응용 프로그램에 Google Chrome을 설치하세요.")
    require(shutil.which("docker", path=SYSTEM), "Docker Desktop을 설치하고 로컬 엔진을 실행하세요.")
    require(not any(os.environ.get(key) for key in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG")),
            "Docker 연결을 덮어쓰는 환경 변수가 있습니다. 로컬 Docker Desktop을 선택하고 새 터미널에서 실행하세요.")


def execute(argv, env, message, timeout=120):
    try:
        subprocess.run(argv, env=env, check=True, timeout=timeout, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise InstallationError(message) from exc


def check_grader(python, package, env, register):
    steps = {
        "docker": "Docker Desktop이 실행 중인지, 현재 사용자에게 사용 권한이 있는지 확인하세요.",
        "remote": "원격 Docker 연결입니다. 이 Mac의 로컬 엔진을 선택하세요.",
        "platform": "Apple Silicon Mac에서 Linux ARM64 엔진을 선택하세요.",
        "missing": "채점 이미지가 없습니다. 설치 명령에 --install-grader를 추가하면 로컬에 등록합니다.",
        "store": "Docker Desktop의 containerd 이미지 저장소를 확인하세요.",
        "identity": "기존 이미지가 지정된 버전과 다릅니다. 태그를 변경하지 말고 담당자에게 문의하세요.",
        "load": "채점 이미지 등록을 마치지 못했습니다. Docker 저장 공간과 엔진을 확인하세요.",
        "probe": "Python 채점 시험에 실패했습니다. Docker의 실행 권한과 자원 한도를 확인하세요.",
    }
    error = "Docker Desktop에서 로컬 Linux 엔진과 채점 이미지 상태를 확인하세요."
    try:
        result = subprocess.run(
            [python, "-IB", package, "--json", "--install" if register else "--check"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=300)
        data = json.loads(result.stdout)
        require(isinstance(data, dict), error)
        if result.returncode or data.get("ok") is not True or data.get("probe") != "ok":
            raise InstallationError(steps.get(str(data.get("error")), error))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise InstallationError(error) from exc


def provision(root, register):
    local = root / ".local"
    venv = local / "venv"
    python = venv / "bin/python"
    env = {key: os.environ[key] for key in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR") if key in os.environ}
    env.update(PATH=SYSTEM, PIP_CONFIG_FILE=os.devnull)
    execute(["/usr/bin/codesign", "--verify", "--strict", root / APP], env,
            "앱 무결성 확인에 실패했습니다. 설치본과 macOS 정책을 확인하세요.")
    # Reject mixed releases here so a failed Finder check cannot strand the
    # new folder after provisioning has already registered the Docker image.
    with (root / APP / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    require(isinstance(info, dict) and info.get("CFBundleShortVersionString") == VERSION
            and info.get("CFBundleVersion") == BUILD,
            "설치 파일과 시연 앱 버전이 다릅니다. 같은 버전의 원본을 다시 받으세요.")
    print("2/3  전용 Python 환경과 포털을 준비합니다.", flush=True)
    # The Finder bootstrap is temporary. The venv must keep working after
    # the installer and its scratch folder have both been removed.
    private = local / "python/bin/python3.12"
    require(private.resolve() == private and private.is_file() and os.access(private, os.X_OK),
            "동봉한 Python 실행 파일을 확인하세요.")
    execute([private, "-IB", "-m", "venv", venv], env, "동봉한 Python으로 수업 환경을 만들 수 없습니다.")
    require(python.resolve() == private, "수업용 Python 실행 경로를 확인하세요.")
    wheels = sorted((root / "wheels").glob("*.whl"))
    pip = [python, "-IB", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
    execute([*pip, "install", "--no-compile", "--no-index", "--no-deps", *wheels], env,
            "동봉한 Python 패키지를 설치하지 못했습니다. Python 버전과 남은 용량을 확인하세요.")
    execute([*pip, "check"], env, "동봉한 Python 패키지 간 의존성 검사에 실패했습니다.")
    shutil.rmtree(root / "wheels")
    # Reuse Playwright's pinned Node executable. Never resolve an external Node as a fallback.
    node = local / "bin/node"
    node.parent.mkdir()
    node.symlink_to("../venv/lib/python3.12/site-packages/playwright/driver/node")
    require(node.resolve().is_relative_to(venv) and os.access(node, os.X_OK), "내장 Node.js 실행 파일을 확인하세요.")
    env["PATH"] = f"{local}/nginx/commands:{local}/bin:{SYSTEM}"
    resources = root / APP / "Contents/Resources"
    probe = """import sys
from pathlib import Path
import cryptography, defusedxml, openpyxl, python_multipart, pyjevsim, uvicorn
import ssl, sqlite3
base = Path(sys.argv[2]) / '.local/python'
if (sys.version_info[:3] != (3, 12, 16) or Path(sys.base_prefix) != base
        or not Path(ssl.__file__).is_relative_to(base) or not Path(sqlite3.__file__).is_relative_to(base)):
    raise RuntimeError("Invalid embedded Python")
sys.path.insert(0, sys.argv[1])
import trial
"""
    execute([python, "-IB", "-c", probe, resources, root], env,
            "동봉한 Python과 수업 모듈을 읽지 못했습니다. 파일 권한과 설치본을 확인하세요.")
    verify = """import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import trial
source = Path(sys.argv[2]) / '.runtime/Autograde-Institution-Python/source'
trial.verify_source(source)
trial.verify_web(source)
"""
    execute([python, "-IB", "-c", verify, resources, root], env,
            "서버와 학생 포털의 파일 검증에 실패했습니다. 같은 버전의 원본 설치 파일을 다시 받아 주세요.")
    tools = """import sys
sys.path.insert(0, sys.argv[1])
import trial
trial.browser_check()
trial.check_tools()
"""
    execute([python, "-IB", "-c", tools, resources], env,
            "Chrome 또는 내장 웹 도구를 실행하지 못했습니다. Chrome 설치와 macOS 실행 권한을 확인하세요.")
    print("3/3  로컬 Docker에서 Python 채점기를 점검합니다.", flush=True)
    check_grader(python, local / GRADER, env, register)
    # The image's stdin probe cannot detect denied host mounts. Run the installed
    # server's pinned example through the same readonly workspace as a submission.
    print("정답과 오답을 각각 5개 항목으로 채점합니다.", flush=True)
    grading = """import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import trial
trial.docker_check()
sys.path.insert(0, str(Path(sys.argv[2]) / '.runtime/Autograde-Institution-Python/source/src'))
from autograde.operations_python import exercise_python
trial.verify_grading(exercise_python('docker', trial.IMAGE))
"""
    execute([python, "-IB", "-c", grading, resources, root], env,
            "실제 채점에 실패했습니다. Docker Desktop에서 이 Mac의 임시 폴더를 읽을 수 있는지, "
            "컨테이너 실행 권한과 여유 공간이 있는지 확인한 뒤 설치를 다시 실행하세요.", timeout=240)
    print("실제 채점 확인 완료 · 정답 100점 · 오답 0점", flush=True)


def install(archive, index, root, register):
    check_target(root)
    root.mkdir(mode=0o700)
    created = root.lstat()
    try:
        transfer(archive, index, root)
        provision(root, register)
    except BaseException:
        # The destination was created exclusively for this run. Never remove an existing install.
        if os.path.lexists(root) and os.path.samestat(created, root.lstat()):
            shutil.rmtree(root)
        raise


def main():
    parser = argparse.ArgumentParser(description=f"Autograde Python {VERSION} · 교수자 내부 시연용", allow_abbrev=False)
    parser.add_argument("--install", action="store_true", help="새 전용 폴더에 시연 앱 설치")
    parser.add_argument("--install-grader", action="store_true", help="로컬 Docker에 지정된 채점 이미지가 없으면 등록")
    parser.add_argument("--output", type=Path, help=f"설치할 새 폴더 (기본 ~/Applications/{INSTALL_DIR})")
    args = parser.parse_args()
    if not args.install and (args.output or args.install_grader):
        parser.error("설치하려면 --install을 함께 지정하세요.")
    os.umask(0o077)
    try:
        print("1/3  시연 파일을 검사합니다." if args.install else "설치 파일 검사 중", flush=True)
        with ZipFile(sys.argv[0]) as archive:
            index = inventory(archive, INDEX)
            if not args.install:
                transfer(archive, index)
                print("내부 파일 확인 완료 · 외부에서 전달받은 SHA-256도 대조하세요. 설치하려면 --install을 사용하세요.")
                return 0
            check_host()
            if args.output is None:
                apps = Path.home() / "Applications"
                if not apps.exists():
                    apps.mkdir(mode=0o700)
                root = apps / INSTALL_DIR
            else:
                root = args.output.absolute()
            install(archive, index, root, args.install_grader)
            print(f"준비 완료 · Finder에서 다음 앱을 여세요.\n{root / APP}\n모의 수업 전용입니다. 실제 학생 정보를 입력하지 마세요.")
            return 0
    except InstallationError as exc:
        print(f"준비 중단 · {exc}", file=sys.stderr)
    except (BadZipFile, KeyError, ValueError, RuntimeError, EOFError, zlib.error, plistlib.InvalidFileException):
        print("준비 중단 · 설치 파일이 손상됐습니다. 원본을 확인하세요.", file=sys.stderr)
    except OSError:
        print("준비 중단 · 저장 위치의 권한과 용량을 확인한 뒤 새 폴더에서 다시 시도하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
