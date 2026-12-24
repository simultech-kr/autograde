"""Read-only prerequisites for the R10.35 Ubuntu x86-64 test server."""
import sys

if __name__ == "__main__" and not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    sys.exit("python3 -ISB check-ubuntu.py [--json] 명령으로 실행하세요.")

import json
import os
from pathlib import Path
import re
import shutil
import subprocess


_USAGE = "python3 -ISB check-ubuntu.py [--json]"
_ARCHES = ("x86_64", "amd64")
_INFO = "[{{json .OSType}},{{json .Architecture}},{{json .DriverStatus}}]"
_ENGINE = "설치 계정으로 로컬 Docker 엔진 실행 상태와 소켓 사용 권한을 확인하세요."


def _ubuntu():
    try:
        lines = Path("/etc/os-release").read_text(encoding="utf-8").splitlines()
        for key, value in (("ID", "ubuntu"), ("VERSION_ID", "24.04")):
            fields = [s for s in lines if s.startswith(key + "=")]
            if len(fields) != 1 or fields[0] not in (f"{key}={value}", f'{key}="{value}"'):
                return False
        return sys.platform == "linux"
    except (OSError, UnicodeError):
        return False


def _python():
    try:
        import ensurepip
        import venv
        return (sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12)
                and callable(venv.EnvBuilder) and bool(ensurepip.version()))
    except (ImportError, OSError, AttributeError, ValueError, IndexError):
        return False


def _tool(name):
    # Never resolve programs through relative PATH entries or the delivery tree.
    root = Path(__file__).resolve().parent
    for folder in os.get_exec_path():
        if os.path.isabs(folder):
            file = shutil.which(name, path=folder)
            if file and root not in Path(file).parents:
                try:
                    if root not in Path(file).resolve(strict=True).parents:
                        return file
                except (OSError, RuntimeError):
                    continue
    return None


def _run(tool, *args):
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    if args[0] != "--version":
        for key in ("HOME", "DOCKER_CONFIG", "XDG_RUNTIME_DIR"):
            if key in os.environ:
                env[key] = os.environ[key]
        if args[0] == "context" and os.environ.get("DOCKER_CONTEXT"):
            env["DOCKER_CONTEXT"] = os.environ["DOCKER_CONTEXT"]
    try:
        result = subprocess.run([tool, *args], cwd="/", env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=15)
        if result.returncode:
            if args == ("--version",) and b"libatomic.so.1" in result.stderr:
                return "libatomic.so.1"
        elif len(result.stdout) <= 16384:
            return result.stdout.decode("utf-8").rstrip("\r\n")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pass
    return ""


def _node(version):
    if version == "libatomic.so.1":
        return "libatomic.so.1을 찾지 못했습니다. 관리자에게 libatomic1 설치를 요청한 뒤 node --version을 확인하세요."
    match = re.fullmatch(r"v(24|26)\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})", version)
    if match and (match[1] == "26" or int(match[2]) >= 15):
        return ""
    return "Node.js 24.15.0 이상 24.x 또는 26.x 정식 버전을 준비하고 node --version을 확인하세요."


def _engine(tool):
    address = None if os.environ.get("DOCKER_CONTEXT") else os.environ.get("DOCKER_HOST")
    if not address:
        address = _run(tool, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not address:
        return _ENGINE
    if (not re.fullmatch(r"unix:///(?:[^/?#%\\\s]+/)*[^/?#%\\\s]+", address)
            or not address.isprintable() or any(s in (".", "..") for s in address.split("/"))):
        return "Docker 컨텍스트를 로컬 Unix 소켓으로 설정하세요. 원격 엔진에는 접속하지 않습니다."
    try:
        info = json.loads(_run(tool, "--host", address, "info", "--format", _INFO))
    except (ValueError, RecursionError):
        return _ENGINE
    if not isinstance(info, list) or len(info) != 3:
        return _ENGINE
    system, arch, drivers = info
    if system != "linux" or arch not in _ARCHES:
        return "Linux x86-64용 Docker 엔진인지 확인하세요. ARM64에는 별도 설치본이 필요합니다."
    if drivers is None:
        drivers = []  # Some classic Docker image stores omit DriverStatus.
    if not isinstance(drivers, list) or not all(isinstance(row, list) and len(row) == 2
                                                and all(isinstance(s, str) for s in row) for row in drivers):
        return _ENGINE
    if [v for k, v in drivers if k == "driver-type"] != ["io.containerd.snapshotter.v1"]:
        return "채점기 최초 설치에는 Docker의 containerd 이미지 저장소가 필요합니다. 관리자에게 문의하세요."
    return ""


def check():
    checks = []

    def add(key, label, issue):
        checks.append(dict(id=key, label=label, ok=not issue, action=issue))

    add("os", "Ubuntu 24.04 LTS", "" if _ubuntu() else "Ubuntu 24.04 LTS 서버에서 다시 확인하세요.")
    add("cpu", "x86-64 CPU", "" if hasattr(os, "uname") and os.uname().machine in _ARCHES
        else "uname -m 출력을 확인하고 서버 CPU에 맞는 설치본을 선택하세요.")
    add("user", "일반 사용자", "" if hasattr(os, "geteuid") and os.geteuid()
        else "sudo 없이 설치 전용 일반 사용자로 실행하세요.")
    add("python", "CPython 3.12 · venv · ensurepip", "" if _python()
        else "CPython 3.12와 python3.12-venv를 준비하세요. 설치할 터미널에서 python3 --version이 3.12인지 확인한 뒤 python3 -ISB check-ubuntu.py를 다시 실행하세요.")
    for tool in ("git", "nginx", "openssl", "npm"):
        add(tool, tool + " 실행 파일", "" if _tool(tool) else f"{tool} 설치와 설치 계정의 PATH 설정을 확인하세요.")
    node, docker = _tool("node"), _tool("docker")
    add("node", "Node.js 정식 버전", _node(_run(node, "--version") if node else ""))
    add("docker", "로컬 Docker · Linux x86-64 · containerd", _engine(docker) if docker
        else "Docker CLI 설치와 설치 계정의 PATH 설정을 확인하세요.")
    ok = all(row["ok"] for row in checks)
    return dict(schema="autograde.ubuntu-host.v1", ok=ok, host_only=True, grading_verified=False,
                production_approved=False, checks=checks,
                next_step=("START.html의 채점기 준비 단계에서 파일을 검증한 뒤 --install과 --check를 진행하세요."
                           if ok else "위 항목을 해결하고 같은 명령으로 다시 점검하세요."))


def main(args):
    if args == ["--help"]:
        print(_USAGE)
        return 0
    if args not in ([], ["--json"]):
        print(_USAGE, file=sys.stderr)
        return 2
    result = check()
    if args:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("Ubuntu x86-64 · 서버 설치 전 점검")
        for row in result["checks"]:
            print(("통과" if row["ok"] else "확인 필요") + " · " + row["label"], row["action"])
        print(result["next_step"])
        print("호스트 준비 상태만 확인했습니다. 실제 채점과 운영 승인은 별도로 확인하세요.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
