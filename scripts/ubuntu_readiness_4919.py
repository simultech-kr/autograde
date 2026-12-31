"""Read-only preflight for the unopened Autograde R10.49.19 Ubuntu evaluation kit."""
import sys

USAGE = "python3.12 -ISB ubuntu_readiness_4919.py --edition standard|google [--offline] [--json]"
if __name__ == "__main__" and not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    sys.exit(USAGE)

from hashlib import sha256
from http.client import HTTPException, HTTPResponse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess


SETUP = "Autograde-Python-Setup-R10.49.19.zip"
EDITIONS = {"standard": "표준판", "google": "Google 선택판"}
# Do not trust a checksum file placed beside the delivery.
PINS = {
    SETUP: (116018267, "4deab7cd2d53f471616a2652fea6b0f3c20e7b05889a404cbc3b666270c57763"),
    "offline/standard/ubuntu-amd64.zip": (110405532, "94f7a4297cadc45b54e9734900efa8c00b8418c13eddc0b2912f4ea297f33d7d"),
    "offline/google/ubuntu-amd64.zip": (111435168, "039e07610a71fa8423f0957d8d2bbf94d4902f57085d8f59d3efc6e41ee7a9b5"),
}
ARCHES = ("x86_64", "amd64")
PORTS = {18080: "IDE API", 18081: "웹 서버", 18082: "Next.js"}
ENGINE = "관리자에게 로컬 Docker 실행 상태와 설치 계정의 소켓 권한 확인을 요청하세요."
REMOTE = ("이 장비의 기본 Docker 또는 rootless Unix 소켓을 사용하세요. "
          "DOCKER_HOST, DOCKER_CONTEXT와 현재 컨텍스트를 확인하세요. 원격 엔진에는 접속하지 않습니다.")
SQLITE_MIN = (3, 37, 0)
PYTHON_QUERY = (
    "import sys,venv,ensurepip,sqlite3; print(sys.implementation.name,sys.version_info[:2],"
    f"bool(ensurepip.version() and sqlite3.sqlite_version_info >= {SQLITE_MIN!r} and callable(venv.EnvBuilder)))"
)
TOOL_PATH = "관리자가 설치한 도구를 PATH 앞에 두고 현재 폴더·수령 폴더·개인용 도구 경로를 제외하세요."


def archive_issue(root, name):
    """Open only pinned regular files. Never follow a link through offline/ or the ZIP."""
    size, expected = PINS[name]
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW
        directory = os.open(root, flags | os.O_DIRECTORY)
        try:
            *parents, leaf = name.split("/")
            for part in parents:
                child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
                os.close(directory)
                directory = child
            fd = os.open(leaf, flags | os.O_NONBLOCK, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if stat.S_ISREG(info.st_mode) and info.st_size == size:
                digest = sha256()
                for _ in range((size >> 20) + 1):
                    digest.update(stream.read(1 << 20))
                if not stream.read(1) and digest.hexdigest() == expected:
                    return ""
    except FileNotFoundError:
        return f"점검기 위치를 기준으로 {name} 원본을 준비하세요."
    except (OSError, ValueError, AttributeError, NotImplementedError):
        return f"{name}의 읽기 권한과 경로를 확인하세요. 바로 가기나 심볼릭 링크는 사용할 수 없습니다."
    return f"{name}의 크기 또는 SHA-256이 다릅니다. 압축을 다시 만들지 말고 해당 판의 원본을 다시 받으세요."


def ubuntu():
    try:
        release = Path("/etc/os-release").read_text(encoding="utf-8").splitlines()
        for key, value in (("ID", "ubuntu"), ("VERSION_ID", "24.04")):
            lines = [line for line in release if line.startswith(key + "=")]
            if len(lines) != 1 or lines[0] not in (f"{key}={value}", f'{key}="{value}"'):
                return False
        return sys.platform == "linux"
    except (OSError, UnicodeError):
        return False


def outside_container():
    if sys.platform != "linux" or os.environ.get("container"):
        return False
    if any(os.path.lexists(f) for f in ("/.dockerenv", "/run/.containerenv", "/run/systemd/container")):
        return False
    try:
        groups = Path("/proc/1/cgroup").read_text(encoding="utf-8")
        return not re.search(r"/(?:docker|kubepods|lxc|libpod|containerd)(?:[./-]|$)", groups)
    except (OSError, UnicodeError):
        return False


def python_ready():
    try:
        import ensurepip
        import sqlite3
        import venv
        return (sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12)
                and sqlite3.sqlite_version_info >= SQLITE_MIN and callable(venv.EnvBuilder) and bool(ensurepip.version()))
    except (ImportError, OSError, ValueError, AttributeError, IndexError):
        return False


def tool(name, root, *, directory=False):
    """Check the first PATH match rather than silently bypassing a shadowed binary."""
    try:
        found = shutil.which(name)
        if not found:
            return None
        path = Path(found)
        if not path.is_absolute() or ".." in path.parts:
            return None
        resolved = path.resolve(strict=True)
        if resolved.name not in (name, {"npm": "npm-cli.js", "python3": "python3.12"}.get(name)):
            return None
        if not resolved.is_file() or not any(resolved.is_relative_to(p) for p in ("/usr", "/opt")):
            return None
        for blocked in (root, Path.cwd()):
            if resolved.is_relative_to(blocked) or path.is_relative_to(blocked):
                return None
        for item in (resolved, *resolved.parents, *path.parents):
            info = item.stat()
            if info.st_uid or info.st_mode & 0o022:
                return None
        return path.parent if directory else resolved
    except (OSError, RuntimeError, ValueError):
        return None


def run(program, *args, node=None):
    if not program:
        return ""
    # No inherited loader flags, Node options, Git hooks, npm logs, home config or cwd scripts.
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": "/dev/null"}
    if node:
        env.update(PATH=f"{node.parent}:/usr/bin:/bin", npm_config_logs_max="0",
                   npm_config_userconfig="/dev/null", npm_config_cache="/dev/null",
                   npm_config_offline="true", npm_config_update_notifier="false")
    try:
        result = subprocess.run([program, *args], stdin=subprocess.DEVNULL, capture_output=True,
                                env=env, cwd="/", timeout=15)
        if result.returncode:
            return "libatomic.so.1" if b"libatomic.so.1" in result.stderr else ""
        data = result.stderr if args == ("-v",) else result.stdout
        return data.decode("ascii").strip() if len(data) <= 1024 else ""
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return ""


def node_issue(version):
    if version == "libatomic.so.1":
        return "관리자에게 libatomic1 설치를 요청한 뒤 node --version을 확인하세요."
    match = re.fullmatch(r"v(24|26)\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})", version)
    if match and (match[1] == "26" or int(match[2]) >= 15):
        return ""
    return "Node.js 24.15.0 이상인 24.x 또는 26.x 정식 버전을 준비하세요. " + TOOL_PATH


def read_config(file):
    # Context metadata only. Never echo user config, credentials, endpoints or daemon responses.
    fd = os.open(file, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > 1 << 20:
            raise ValueError
        obj = json.loads(stream.read((1 << 20) + 1))
        if not isinstance(obj, dict):
            raise ValueError
        return obj


def docker_socket():
    local = {"/var/run/docker.sock", "/run/docker.sock", f"/run/user/{os.geteuid()}/docker.sock"}
    host = os.environ.get("DOCKER_HOST", "")
    context = os.environ.get("DOCKER_CONTEXT", "")
    if host and host not in {"unix://" + p for p in local}:
        raise ValueError
    if not host or context:
        folder = Path(os.environ.get("DOCKER_CONFIG") or Path.home() / ".docker")
        if not folder.is_absolute():
            raise ValueError
        if not context:
            try:
                context = read_config(folder / "config.json").get("currentContext", "")
            except FileNotFoundError:
                context = ""
        if context in ("", "default"):
            return "/var/run/docker.sock"
        if not isinstance(context, str):
            raise ValueError
        key = sha256(context.encode()).hexdigest()
        info = read_config(folder / "contexts/meta" / key / "meta.json")
        if info.get("Name") != context:
            raise ValueError
        host = info["Endpoints"]["docker"]["Host"]
    if not isinstance(host, str) or not host.startswith("unix://") or host[7:] not in local:
        raise ValueError
    return host[7:]


def engine_info(path):
    # One read-only request, no CLI plugin discovery, proxies, redirects or TCP fallback.
    info = os.stat(path, follow_symlinks=False)
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid not in (0, os.geteuid()):
        raise OSError
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
        stream.settimeout(10)
        stream.connect(path)
        stream.sendall(b"GET /info HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        with HTTPResponse(stream) as response:
            response.begin()
            if response.status != 200:
                raise OSError
            return json.loads(response.read((1 << 20) + 1))


def engine_issue():
    try:
        local = docker_socket()
    except (OSError, RuntimeError, TypeError, ValueError, KeyError):
        return REMOTE
    try:
        data = engine_info(local)
        if not isinstance(data, dict) or not {"OSType", "Architecture"} <= data.keys():
            return ENGINE
        if data.get("OSType") != "linux" or data.get("Architecture") not in ARCHES:
            return "Linux x86-64(amd64)용 로컬 Docker 엔진을 준비하세요."
        rows = data.get("DriverStatus") or []
        if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 2
                                                  and all(isinstance(s, str) for s in r) for r in rows):
            return ENGINE
        if [v for k, v in rows if k == "driver-type"] != ["io.containerd.snapshotter.v1"]:
            return ("이번 Ubuntu 점검에는 기존 등록 여부와 관계없이 containerd 이미지 저장소가 필요합니다. "
                    "기존 이미지를 보존하고 전용 시험 장비의 Docker 설정을 관리자와 확인하세요.")
        return ""
    except (OSError, HTTPException, ValueError, RecursionError):
        return ENGINE


def port_issue(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
        return ""
    except OSError:
        return f"127.0.0.1:{port} 사용 권한과 다른 서비스의 점유를 확인하세요. 기존 서비스는 중단하지 마세요."


def check(root, edition, offline):
    rows = []

    def add(key, label, issue):
        rows.append(dict(id=key, label=label, ok=not issue, action=issue))

    add("setup", "설치 원본 ZIP · SHA-256", archive_issue(root, SETUP))
    if offline:
        name = f"offline/{edition}/ubuntu-amd64.zip"
        add("offline", f"오프라인 의존성 · {EDITIONS[edition]} · SHA-256", archive_issue(root, name))
    user = sys.platform == "linux" and os.geteuid() == os.getuid() != 0
    add("os", "Ubuntu 24.04 LTS", "" if ubuntu() else "Ubuntu 24.04 LTS 시험 서버에서 실행하세요.")
    add("cpu", "x86-64 CPU", "" if hasattr(os, "uname") and os.uname().machine in ARCHES
        else "uname -m 결과가 x86_64인 Ubuntu 장비를 사용하세요.")
    add("host", "컨테이너 외부", "" if outside_container()
        else "가상 머신 또는 실제 장비의 Ubuntu 셸에서 직접 실행하세요.")
    add("user", "일반 사용자", "" if user else "sudo 없이 설치 전용 일반 사용자로 실행하세요.")
    add("python", "점검기 · CPython 3.12와 venv, ensurepip, SQLite 3.37 이상", "" if python_ready()
        else "관리자에게 CPython 3.12, python3.12-venv 및 SQLite 3.37 이상 설치를 요청하세요.")
    programs = {name: tool(name, root) if user else None for name in
                ("python3", "git", "openssl", "nginx", "node", "npm", "docker")}
    python = run(programs["python3"], "-ISB", "-c", PYTHON_QUERY)
    add("python3", "설치 명령 python3 · CPython 3.12와 필수 모듈", "" if python == "cpython (3, 12) True"
        else "python3도 CPython 3.12 및 python3.12-venv와 SQLite 3.37 이상을 사용해야 합니다. " + TOOL_PATH)
    for name, flag, prefix in (("git", "--version", "git version "), ("openssl", "version", "OpenSSL "),
                               ("nginx", "-v", "nginx version: nginx/"), ("docker", "--version", "Docker version ")):
        add(name, name + " 실행", "" if run(programs[name], flag).startswith(prefix)
            else f"{name} 설치와 {name} {flag} 실행을 확인하세요. " + TOOL_PATH)
    node = programs["node"]
    add("node", "Node.js 24.15 이상 24.x 또는 26.x", node_issue(run(node, "--version")))
    npm = run(programs["npm"], "--version", node=node) if node else ""
    add("npm", "npm 버전 응답", "" if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][\w.+-]+)?", npm)
        else "Node.js에 포함된 npm을 준비한 뒤 npm --version을 확인하세요. " + TOOL_PATH)
    add("engine", "로컬 Docker · Linux amd64 · containerd 저장소",
        engine_issue() if user else "Ubuntu 일반 사용자로 다시 점검하세요.")
    for port, label in PORTS.items():
        add(f"port_{port}", f"{label} · {port}", port_issue(port))
    failures = sum(not row["ok"] for row in rows)
    next_step = ("설치 ZIP의 출처를 별도 경로로 확인하세요. 새 비공개 폴더에 풀어 START.html에서 "
                 f"Ubuntu x86-64와 {EDITIONS[edition]}을 선택하세요."
                 if not failures else "확인 필요 항목을 해결한 뒤 같은 명령으로 다시 점검하세요.")
    return dict(schema="autograde.ubuntu.readiness.v1", release="R10.49.19", edition=edition, offline=offline,
                ok=not failures, failures=failures, checks=rows, next_step=next_step,
                grading_verified=False, production_approved=False)


def main(args):
    if args == ["--help"]:
        print(USAGE)
        return 0
    if args.count("--edition") == 1:
        index = args.index("--edition")
        edition = args[index + 1] if index + 1 < len(args) else None
        flags = args[:index] + args[index + 2:]
        if edition in EDITIONS and len(set(flags)) == len(flags) and set(flags) <= {"--offline", "--json"}:
            data = check(Path(__file__).resolve().parent, edition, "--offline" in flags)
            if "--json" in flags:
                print(json.dumps(data, ensure_ascii=False))
            else:
                print(f"Autograde R10.49.19 · Ubuntu 신규 설치 전 점검 · {EDITIONS[edition]}")
                for row in data["checks"]:
                    print(("통과" if row["ok"] else "확인 필요") + " · " + row["label"])
                    if not row["ok"]:
                        print("  " + row["action"])
                print(f"확인 필요 {data['failures']}건 · {data['next_step']}")
                print("설치, 채점, 운영 승인은 별도로 확인하세요.")
            return 0 if data["ok"] else 1
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
