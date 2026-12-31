"""Read-only checks preceding a new compact trial. Do not print supplied profile values."""
from __future__ import annotations

from contextlib import closing
import errno
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import ssl
import stat
import subprocess
import sys
from urllib.parse import urlsplit

from scripts.delivery_signature.verify import _regular
from scripts.deploy import deployment_config as config


def require(condition, hint):
    if not condition:
        raise ValueError(hint)


def machine():
    cpu = platform.machine()
    if sys.platform == "darwin" and cpu == "arm64":
        return "macos-arm64"
    if sys.platform == "linux" and cpu in ("aarch64", "x86_64"):
        release = platform.freedesktop_os_release()
        if release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04":
            return "ubuntu-" + ("amd64" if cpu == "x86_64" else "arm64")
    raise ValueError("Ubuntu 24.04 x86-64·ARM64 또는 Apple Silicon Mac에서 실행하세요.")


def profile_from(path, target):
    with _regular(path) as (stream, size):
        require(0 < size <= config.MAX_PROFILE_BYTES, "설정 파일은 64 KiB 이내의 JSON이어야 합니다.")
        raw = stream.read(size + 1)
    try:
        contents = json.loads(raw.decode("utf-8"), object_pairs_hook=config._pairs, parse_constant=config._constant)
        require(isinstance(contents, dict) and set(contents).isdisjoint({"ssh_target", "ssh_port"}), "")
        profile = config.validate_profile(contents)
    except (ValueError, RecursionError):
        raise ValueError("설정 형식이 맞지 않습니다. START.html에서 필수 항목을 확인한 뒤 다시 저장하세요.") from None
    require(profile["deployment"] == "institution" and profile["platform"] == target.split("-")[0],
            "서버와 설정 파일의 운영체제가 다릅니다. 설치 대상에서 실행하세요.")
    require(profile.get("http_server") == "uvicorn-asgi" and profile.get("instructor_assignment_languages") == "python"
            and not profile["course_keys"], "새 Python 수업 전용 설정을 사용하세요. 수업은 설치 후 등록합니다.")
    require(not any(urlsplit(profile[key]).hostname.endswith(".example.edu") for key in ("web_url", "api_url"))
            and not profile["runner_image"].startswith("registry.example.edu/"),
            "예시 주소와 이미지 대신 시험 장비의 값을 지정하세요.")
    return profile


def location(root):
    require(not os.path.lexists(root), "이미 존재하는 폴더입니다. 새 경로를 지정하세요. 기존 서버는 inspect로 확인하세요.")
    require(len(os.fsencode(root / "run/control.sock")) <= 100,
            "설치 경로가 깁니다. run/control.sock을 포함해 100바이트 이내가 되도록 줄이세요.")
    for folder in root.parents:
        if os.path.lexists(folder):
            require(not folder.is_symlink() and folder.is_dir(), "설치 경로에 링크나 일반 파일이 있습니다. 실제 폴더를 선택하세요.")
    ancestor = next(p for p in root.parents if p.is_dir())
    require(os.access(ancestor, os.W_OK | os.X_OK),
            "설치 계정이 상위 폴더에 쓸 수 없습니다. 설치 전용 일반 계정에 허용된 경로를 선택하세요.")
    return "새 설치 경로와 제어 소켓 길이를 확인했습니다."


def listener(ports, *, proxy=False):
    for port in sorted(set(ports)):
        try:
            with closing(socket.socket(socket.AF_INET)) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                # The generated Nginx configuration binds all IPv4 interfaces.
                # Only reserve the address briefly. Never call listen().
                sock.bind(("0.0.0.0" if proxy else "127.0.0.1", port))
        except OSError as e:
            if proxy and port < 1024 and e.errno == errno.EACCES:
                raise PermissionError("낮은 포트의 사용 여부는 프록시 담당자가 확인해야 합니다.") from None
            if e.errno == errno.EADDRINUSE:
                if proxy:
                    raise ValueError(f"포트 {port} 사용 중입니다. 다른 포트를 고르거나 기존 프록시를 사용할지 확인하세요.") from None
                raise ValueError(f"내부 포트 {port} 사용 중입니다. 다른 시험 장비에서 설치하거나 담당자에게 확인하세요.") from None
            raise ValueError(f"포트 {port} 사용 여부를 확인할 수 없습니다.") from None
    return "로컬 주소에서 포트 충돌이 감지되지 않았습니다. 실행 시 다시 확인하세요."


def _handshake(server, certificate, hostname):
    # Check the supplied pair and the names locally. Do not add a root to the
    # system store, make a network request or claim trust on any student device.
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.hostname_checks_common_name = False
    client.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    client.load_verify_locations(cafile=str(certificate))
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    remote = server.wrap_bio(outgoing, incoming, server_side=True)
    local = client.wrap_bio(incoming, outgoing, server_hostname=hostname)
    for _ in range(12):
        try:
            local.do_handshake()
            return
        except ssl.SSLWantReadError:
            pass
        try:
            remote.do_handshake()
        except ssl.SSLWantReadError:
            pass
    raise ValueError("인증서의 형식과 개인키 일치 여부를 확인하세요.")


def tls(profile):
    cert, key = (Path(profile[name]) for name in ("tls_certificate", "tls_key"))
    require(cert.is_file() and key.is_file(), "인증서와 개인키 파일을 찾을 수 없습니다. 두 경로를 확인하세요.")
    require(not cert.samefile(key), "공개 인증서와 개인키는 별도 파일로 지정하세요.")
    require(not stat.S_IMODE(key.stat().st_mode) & 0o077, "개인키를 소유자만 읽을 수 있도록 권한을 확인하세요.")
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    try:
        server.load_cert_chain(cert, key, password=lambda: b"")
        for role, field in (("포털", "web_url"), ("채점 API", "api_url")):
            try:
                _handshake(server, cert, urlsplit(profile[field]).hostname)
            except ssl.SSLCertVerificationError:
                raise ValueError(f"{role} 주소와 인증서의 대상 이름, 유효기간, 용도를 확인하세요.") from None
    except ssl.SSLError:
        raise ValueError("인증서와 개인키가 서로 맞는 PEM 파일인지 확인하세요.") from None
    return "두 주소와 인증서·개인키를 메모리에서 대조했습니다. 학생 기기의 인증서 신뢰는 별도 확인하세요."


def local_engine(env):
    require(shutil.which("docker", path=env["PATH"]), "설치 계정에서 Docker 명령을 실행할 수 있게 준비하세요.")
    endpoint = env.get("DOCKER_HOST", "")
    if not endpoint or env.get("DOCKER_CONTEXT"):
        result = subprocess.run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                                stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=10)
        require(result.returncode == 0, "로컬 Docker 컨텍스트를 확인하세요.")
        endpoint = result.stdout.strip()
    require(endpoint.startswith("unix:///") and not any(c in endpoint for c in "\r\n?#")
            and stat.S_ISSOCK(Path(endpoint[7:]).stat().st_mode),
            "이 시험판은 로컬 Docker 엔진이 필요합니다. Unix 소켓과 실행 계정 권한을 확인하세요.")
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = endpoint
    return "로컬 Docker 소켓을 선택했습니다. 원격 엔진에는 연결하지 않습니다."


def binaries(env):
    missing = [name for name in ("node", "npm", "git", "nginx") if not shutil.which(name, path=env["PATH"])]
    require(not missing, "설치 계정에서 찾을 수 없는 도구 · " + ", ".join(missing))
    for name, args in (("npm", ["--version"]), ("git", ["--version"]), ("nginx", ["-v"])):
        result = subprocess.run([name, *args], env=env, cwd=env["TMPDIR"], stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=15)
        require(result.returncode == 0, f"{name} 실행 파일과 설치 상태를 확인하세요.")
    return "웹 빌드 및 프록시 도구를 찾았습니다."
