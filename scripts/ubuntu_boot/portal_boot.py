"""Optional, per-owner Ubuntu system service for an installed Autograde classroom."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import pwd
import re
import signal
import socket
import sqlite3
import ssl
import stat
import struct
import subprocess
import sys
import time
from urllib.parse import urlsplit

MANIFESTS = {
    "727d4f8070ea4308df9d8e94cf801e16b33f50259a45c317df391cfa0690e424": ("08ca712571a0", "standard"),
    "5e01533c797da985b6cd352d0b3a39b651aedc949f08655b8e277c1b6c3071fa": ("08ca712571a0", "google"),
    "5e80ad682b83de91a615f6f68ea526eb2effa1d695567076ffb1d25b4780d27c": ("6e6e9655ee88", "standard"),
    "401250d88ff9d9b134b77a7edf105bef5cd82b56ccaf229015492552593387fb": ("6e6e9655ee88", "google"),
}
ROUTES = dict.fromkeys(("api", "web", "api_route", "next", "instructor_portal", "student_portal",
                        "student_bootstrap", "instructor_login"), True)
CONTROL = ".autograde-boot.json"
UNIT = "autograde-portal@{}.service"
INTERNAL = (18080, 18081, 18082)


class Problem(Exception):
    def __init__(self, message, *, retry=False):
        super().__init__(message)
        self.retry = retry


def require(ok, message, *, retry=False):
    if not ok:
        raise Problem(message, retry=retry)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def private(path, *, directory=False):
    meta = path.lstat()
    require(path.is_absolute() and path.resolve(strict=True) == path and meta.st_uid == os.getuid()
            and not meta.st_mode & 0o077 and (stat.S_ISDIR(meta.st_mode) if directory else
                                              stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1),
            "설치 계정의 실제 전용 경로와 권한을 확인하세요. 폴더 700, 파일 600")


def load(path, limit=65536):
    private(path)
    require(path.stat().st_size <= limit, "설정 파일 크기를 확인하세요.")
    return path.read_bytes()


def save(path, values):
    # Never replace an earlier choice, including a link or an incomplete file.
    require(not os.path.lexists(path), "기존 자동 시작 설정을 보존했습니다. 중지 후 기존 설정을 따로 보관하세요.")
    raw = (json.dumps(values, ensure_ascii=False, indent=2) + "\n").encode()
    with path.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())


def owner():
    require(__debug__ and sys.platform == "linux" and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and os.getuid() == os.geteuid() != 0 and Path("/run/systemd/system").is_dir(),
            "Ubuntu 24.04에서 설치 계정으로 /usr/bin/python3.12 -ISB 명령을 사용하세요.")
    version = platform.freedesktop_os_release()
    account = pwd.getpwuid(os.getuid())
    require(version.get("ID") == "ubuntu" and version.get("VERSION_ID") == "24.04"
            and platform.machine() in ("x86_64", "aarch64")
            and re.fullmatch("[a-z_][a-z0-9_-]{0,31}", account.pw_name),
            "Ubuntu 24.04 장비와 일반 설치 계정 이름을 확인하세요.")
    home = Path(account.pw_dir)
    require(home.is_absolute() and home.resolve(strict=True) == home and home.stat().st_uid == os.getuid()
            and not home.stat().st_mode & 0o022, "설치 계정의 홈 경로와 쓰기 권한을 확인하세요.")
    return home / CONTROL, UNIT.format(account.pw_name)


def approved_source(root):
    # No import from the installation before verifying the source manifest and deployment code.
    folder = root / "source"
    raw = load(folder / ".autograde-source-manifest.json", 1 << 20)
    # Installation rewrites the packaged manifest in sorted filename order.
    manifest = json.loads(raw)
    require(isinstance(manifest, dict) and raw == (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode(),
            "설치 기록 형식을 확인하세요.")
    pin = digest(json.dumps(manifest, sort_keys=True).encode())
    require(pin in MANIFESTS, "자동 시작이 지원하는 설치 원본을 확인하세요.")
    subtree = folder / "scripts/deploy"
    for name, expected in manifest.items():
        if name.startswith("scripts/deploy/") and name.endswith(".py"):
            require(digest(load(folder / name, 2 << 20)) == expected, "설치한 운영 도구의 원본을 확인하세요.")
    allowed = {Path(n).parts[2] for n in manifest if n.startswith("scripts/deploy/")}
    require({p.name for p in subtree.iterdir()} - {"__pycache__"} == allowed,
            "설치한 운영 도구의 파일 목록을 확인하세요.")
    return pin, manifest


def fixed_settings(text):
    # Instructors can change the two Next.js course switches during a term.
    rows = list(csv.reader(io.StringIO(text), strict=True))
    require(rows and rows[0] == ["key", "value"] and all(len(row) == 2 for row in rows)
            and len({row[0] for row in rows}) == len(rows), "pilot.csv 형식과 중복 항목을 확인하세요.")
    return {k: v for k, v in rows[1:] if k not in ("instructor_next_results_enabled", "instructor_next_course_keys")}


def check_admin(root):
    db = root / "data/instructor-identities.sqlite3"
    require(db.is_file(), "init-admin으로 첫 관리자 계정을 생성하세요.")
    private(db)
    session = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        session.execute("PRAGMA trusted_schema=OFF")
        require(session.execute("SELECT 1 FROM instructors WHERE active=1 AND role='admin' LIMIT 1").fetchone(),
                "활성 관리자 계정을 확인하세요.")
    finally:
        session.close()


def tls_context(ca):
    if ca is not None:
        path = Path(ca)
        require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file()
                and not path.stat().st_mode & 0o022, "기관 CA 인증서의 절대 경로와 권한을 확인하세요.")
    return ssl.create_default_context(cafile=ca)


def proxy_command(root, profile, state, rendered):
    ports = sorted({urlsplit(profile[key]).port or 443 for key in ("web_url", "api_url")})
    require(all(1024 <= port <= 65535 and port not in INTERNAL for port in ports),
            "전용 HTTPS는 1024 이상의 포트만 지원합니다. 443은 기관 프록시를 사용하세요.")
    for name in ("config/nginx.conf", "config/nginx-next.locations.conf"):
        require(load(root / name) == rendered[name].encode(), "전용 Nginx 설정과 설치본이 다릅니다.")
    key = Path(profile["tls_key"])
    require(key.is_file() and not key.stat().st_mode & 0o077 and Path(profile["tls_certificate"]).is_file(),
            "전용 HTTPS 인증서와 개인키 권한을 확인하세요.")
    return ([state["binaries"]["nginx"], "-p", str(root) + "/", "-c", str(root / "config/nginx.conf"),
             "-g", "daemon off;"], ports)


@dataclass
class Site:
    root: Path
    deploy: object
    profile: dict
    selection: dict
    nginx: list
    ports: list
    context: ssl.SSLContext

    def endpoints(self, external=False):
        return self.deploy.readiness(self.profile, external=external, tls_context=self.context if external else None)


def inspect_site(options, *, configuring=False, starting=True):
    root = Path(options["root"])
    private(root, directory=True)
    require(options["proxy"] in ("existing", "dedicated"), "프록시 방식을 확인하세요.")
    require(not os.path.lexists(root / "run/upgrade.json"), "중단된 갱신을 recover-upgrade로 먼저 확인하세요.")
    state = json.loads(load(root / "installation.json", 4 << 20))
    require(state["status"] == "installed" and not state.get("for_restore"), "설치 또는 복원을 완료하세요.")
    pin, manifest = approved_source(root)
    selection = dict(root=str(root), proxy=options["proxy"], ca=options.get("ca"), schema=1,
                     manifest=pin, deployment=digest(load(root / "deployment.json")), uid=os.getuid())
    require(configuring or options == selection, "설치판이나 기관 설정이 변경됐습니다. 자동 시작 설정을 다시 검토하세요.")
    sys.pycache_prefix = "/dev/null"
    sys.path.insert(0, str(root / "source/scripts/deploy"))
    import deploy
    profile = deploy.load_profile(root / "deployment.json")
    require(profile["install_dir"] == str(root) and profile["platform"] == "ubuntu"
            and profile["deployment"] == "institution" and profile["http_server"] == "uvicorn-asgi"
            and profile["instructor_assignment_languages"] == "python"
            and profile.get("google_client_enabled", False) is (MANIFESTS[pin][1] == "google"),
            "Ubuntu 기관 설치 경로와 로그인 방식을 확인하세요.")
    deploy.check_platform(profile)
    for name in ("run", "logs", "data"):
        private(root / name, directory=True)
    require(deploy.installed(profile) == (root, state) and state["source_manifest"] == manifest,
            "설치 기록과 프로그램 원본을 확인하세요.")
    deploy._check_installed_copy(root, profile, state, manifest)
    rendered = deploy.render_installation(profile, root / "source", root)
    require(fixed_settings(load(root / "pilot.csv").decode("utf-8-sig")) == fixed_settings(rendered["pilot.csv"]),
            "분반 공개 설정 외의 pilot.csv 항목이 설치 정보와 다릅니다.")
    check_admin(root)
    if profile.get("google_client_enabled"):
        try:
            deploy.check_google_client(root, profile)
        except ValueError:
            raise Problem("Google 인증 파일과 등록 주소를 check-google로 확인하세요.") from None
    try:
        deploy.check_portal_runtime(root, profile)
    except Exception:
        raise Problem("설치된 Python 실행 환경과 pilot.csv 설정을 확인하세요.") from None
    try:
        require(Path("/var/run/docker.sock").is_socket(), "로컬 Docker 소켓을 확인하세요.", retry=True)
        engine = deploy._runner_platform(state["binaries"]["docker"], profile["runner_image"])
        require(engine == {"aarch64": "linux/arm64", "x86_64": "linux/amd64"}[platform.machine()],
                "채점 이미지가 이 서버 CPU와 일치하지 않습니다.")
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        raise Problem("로컬 Docker와 승인된 채점 이미지를 확인하세요.", retry=True) from None
    nginx, ports = [], []
    if options["proxy"] == "dedicated":
        nginx, ports = proxy_command(root, profile, state, rendered)
    if starting:
        require(not deploy.status(root)["running"], "수동 실행 중인 서버를 먼저 정상 종료하세요.")
        try:
            deploy._check_listener_ports((*INTERNAL, *ports))
        except OSError:
            raise Problem("내부 또는 전용 HTTPS 포트가 사용 중입니다. 기존 서비스는 유지했습니다.") from None
        if nginx:
            test = subprocess.run([*nginx, "-t"], capture_output=True, timeout=15)
            require(test.returncode == 0, "전용 Nginx와 인증서 설정을 확인하세요.")
    return Site(root, deploy, profile, selection, nginx, ports, tls_context(options.get("ca")))


def request(root, action, expected_pid=None):
    # Never send a shutdown request to an earlier manual instance or a stale PID file.
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(95 if action == "stop-report" else 3)
        client.connect(str(root / "run/control.sock"))
        pid, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        require(uid == os.getuid() and pid > 1 and (expected_pid == pid or
                (expected_pid is None and action == "status")), "실행 계정과 서버 제어 연결을 확인하세요.")
        client.sendall((action + "\n").encode())
        return pid, json.loads(client.recv(8192))


def operational(root, pid=None):
    pid, reply = request(root, "status", pid)
    require(reply.get("running") is True and reply.get("http_server") == "uvicorn-asgi"
            and reply.get("supports_stop_report") is True and set(reply["processes"]) == {"portal", "web"},
            "포털과 Next.js 실행 상태를 확인하세요.", retry=True)
    return pid


def notify(address, message):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
        channel.sendto(message.encode(), "\0" + address[1:] if address.startswith("@") else address)


def wait_for_clock(root, address=None):
    # Only a lower bound. Do not write the OS clock, inspect scores or change release times.
    files = [root / "deployment.json"]
    for name in ("state.sqlite3", "instructor-identities.sqlite3"):
        files.extend(root / "data" / (name + suffix) for suffix in ("", "-wal", "-journal"))
    latest = max((p.lstat().st_mtime for p in files if p.is_file()), default=0)
    if time.time() >= latest:
        return
    message = "서버 시각이 마지막 데이터 기록보다 이릅니다. 시스템 시각과 동기화 상태를 확인하세요."
    require(address, message)
    notify(address, "STATUS=clock_wait · " + message)
    print("clock_wait · " + message, file=sys.stderr, flush=True)
    end = time.monotonic() + 100
    while time.time() < latest:
        require(time.monotonic() < end, message, retry=True)
        time.sleep(.5)


def proxy_ready(site, proxy):
    if proxy is None:
        return True
    try:
        if (site.root / "run/nginx.pid").read_text().strip() != str(proxy.pid):
            return False
        for port in site.ports:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                pass
        return proxy.poll() is None
    except OSError:
        return False


def shutdown(site, portal, proxy):
    deadline = time.monotonic() + 118
    proxy_clean = True
    if proxy is not None and proxy.poll() is None:
        try:
            proxy.send_signal(signal.SIGQUIT)
            proxy_clean = proxy.wait(timeout=10) == 0
        except (OSError, subprocess.TimeoutExpired):
            proxy_clean = False
            # Still drain the portal. systemd will reap remaining cgroup processes.
            try:
                proxy.terminate()
            except OSError:
                pass
    if portal.poll() is not None:
        return False
    clean = False
    try:
        _, reply = request(site.root, "stop-report", portal.pid)
        clean = reply.get("portal_shutdown") == "clean"
    except (OSError, ValueError, Problem):
        # Only the still-owned direct child can be signalled.
        if portal.poll() is None:
            portal.terminate()
    return portal.wait(timeout=max(1, deadline - time.monotonic())) == 0 and clean and proxy_clean


def supervise(site, address):
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    root = site.root
    command = [root / ".venv/bin/python", "-EB", "-X", "pycache_prefix=/dev/null", root / "source/scripts/deploy/supervisor.py", "--root", root]
    proxy = None
    portal = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 70
        while not stopping:
            require(portal.poll() is None, "포털 시작 실패. logs/portal.log와 logs/web.log를 확인하세요.", retry=True)
            require(time.monotonic() < deadline, "내부 경로 준비 시간 초과. 포털과 Next.js를 확인하세요.", retry=True)
            try:
                operational(root, portal.pid)
                if site.endpoints() == ROUTES:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(.4)
        if site.nginx and not stopping:
            proxy = subprocess.Popen(site.nginx, cwd=root, stdin=subprocess.DEVNULL)
            deadline = time.monotonic() + 15
            while not stopping and not proxy_ready(site, proxy):
                require(proxy.poll() is None and time.monotonic() < deadline,
                        "전용 HTTPS 시작 실패. 포트와 logs/nginx-error.log를 확인하세요.", retry=True)
                time.sleep(.2)
        if not stopping:
            operational(root, portal.pid)
            notify(address, "READY=1\nSTATUS=내부 경로 8개와 채점 이미지 준비 완료 · HTTPS는 check로 확인하세요.")
        while not stopping:
            require(portal.poll() is None and (proxy is None or proxy.poll() is None),
                    "포털 또는 전용 프록시가 예기치 않게 종료됐습니다.", retry=True)
            time.sleep(.4)
    finally:
        try:
            notify(address, "STOPPING=1")
        finally:
            clean = shutdown(site, portal, proxy)
    require(clean, "정상 종료를 확인하지 못했습니다. 갱신 전 마지막 채점 내역을 확인하세요.", retry=True)
    print("Autograde portal_shutdown=clean", flush=True)


def parent_of(pid):
    process = Path(f"/proc/{pid}")
    require(process.stat().st_uid == os.getuid(), "실행 중인 프로세스의 소유자가 다릅니다.")
    rows = (process / "status").read_text().splitlines()
    return int(next(line.split()[1] for line in rows if line.startswith("PPid:")))


def check_unit(unit, pid):
    message = "자동 시작 서비스의 등록과 실행 상태를 확인하세요."
    main = parent_of(pid)
    require(main > 1 and parent_of(main) == 1, message)
    # A minimal Ubuntu installation can have PID 1 and systemctl without a system
    # D-Bus. Check the actual cgroup, command and persistent enablement link there.
    if not Path("/run/dbus/system_bus_socket").exists():
        units = Path("/etc/systemd/system")
        template = units / "autograde-portal@.service"
        link = units / "multi-user.target.wants" / unit
        require(link.is_symlink() and link.lstat().st_uid == 0 and link.resolve(strict=True) == template
                and template.stat().st_uid == 0 and not template.stat().st_mode & 0o022, message)
        process = Path(f"/proc/{main}")
        require(any(line.endswith("/" + unit) for line in (process / "cgroup").read_text().splitlines())
                and (process / "cmdline").read_bytes().split(b"\0") == [
                    b"/usr/bin/python3.12", b"-ISB", b"/usr/local/lib/autograde-boot/portal_boot.py", b"run", b""
                ], message)
        return
    result = subprocess.run(["/usr/bin/systemctl", "show", unit,
                             "--property=UnitFileState,ActiveState,SubState,User,MainPID,FragmentPath,NeedDaemonReload"],
                            check=True, timeout=10, capture_output=True, text=True)
    values = dict(line.split("=", 1) for line in result.stdout.splitlines())
    require(main == int(values["MainPID"]) and values["User"] == pwd.getpwuid(os.getuid()).pw_name
            and values["FragmentPath"] == "/etc/systemd/system/autograde-portal@.service"
            and values["ActiveState"] == "active" and values["SubState"] == "running"
            and values["UnitFileState"] == "enabled" and values["NeedDaemonReload"] == "no", "자동 시작 서비스의 등록과 실행 상태를 확인하세요.")


def check(site, unit):
    pid = operational(site.root)
    check_unit(unit, pid)
    checks = {"internal": site.endpoints(), "https": site.endpoints(external=True)}
    operational(site.root, pid)
    check_unit(unit, pid)
    return dict(ok=all(row == ROUTES for row in checks.values()), service=unit, enabled=True, docker=True,
                proxy=site.selection["proxy"], **checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(required=True, dest="action")
    setup = sub.add_parser("configure", allow_abbrev=False, help="자동 기동할 설치 폴더와 프록시 선택")
    setup.add_argument("--root", required=True)
    setup.add_argument("--proxy", required=True, choices=("existing", "dedicated"))
    setup.add_argument("--ca")
    sub.add_parser("check", help="서비스 등록·실행과 내부 및 HTTPS 주소 확인")
    sub.add_parser("run", help="systemd 전용")
    args = parser.parse_args()
    os.umask(0o077)
    settings, unit = owner()
    address = os.environ.get("NOTIFY_SOCKET")
    if args.action == "run":
        require(os.getppid() == 1 and address and ("/" + unit) in Path("/proc/self/cgroup").read_text(),
                "systemd를 통해 실행하세요.")
    # Match the system service even when the shell has a remote Docker context.
    os.environ.clear()
    os.environ.update(HOME=str(settings.parent), PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                      LANG="C.UTF-8", DOCKER_HOST="unix:///var/run/docker.sock", DOCKER_CONFIG="/usr/local/lib/autograde-boot",
                      PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1")
    if args.action == "configure":
        options = dict(root=args.root, proxy=args.proxy, ca=args.ca)
        site = inspect_site(options, configuring=True)
        save(settings, site.selection)
        print(json.dumps(dict(ok=True, proxy=args.proxy, service=unit, started=False,
                              release=MANIFESTS[site.selection["manifest"]][0])))
    else:
        require(settings.exists(), "먼저 configure로 설치 계정의 자동 시작 설정을 등록하세요.")
        options = json.loads(load(settings))
        root = Path(options["root"])
        private(root, directory=True)
        wait_for_clock(root, address if args.action == "run" else None)
        site = inspect_site(options, starting=args.action == "run")
        if args.action == "check":
            result = check(site, unit)
            print(json.dumps(result))
            return 0 if result["ok"] else 1
        supervise(site, address)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as error:
        print(str(error), file=sys.stderr)
        sys.exit(1 if error.retry else 78)
    except Exception as error:
        print("설치 원본, 설정과 실행 상태를 확인하세요.", type(error).__name__, file=sys.stderr)
        sys.exit(78)
