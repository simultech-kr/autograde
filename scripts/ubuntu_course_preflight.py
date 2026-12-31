"""Read-only Ubuntu host checks before installing the ac34029ae9c2 institution kit.

Run the trusted file outside the delivery directory using python3.12 -ISB.
No installation, network service, image registration, login or signature check.
"""
import sys

if __name__ == "__main__" and not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    sys.exit("python3.12 -ISB ubuntu_course_preflight.py [--archive ZIP] [--disk-dir DIR] [--json]")

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess


RELEASE = "ac34029ae9c2"
# Only reviewed outer ZIPs. Never open a manifest or execute a helper supplied alongside the ZIP.
KITS = {
    ("standard", "amd64"): (164113525, "401d13bad90a2133b6280c508abf3a70ea8b0c6099cf54f9adc0c3dc8771ae04"),
    ("google", "amd64"): (164128990, "e90e99122f01b3ba11282768bf01d4794fb0612d1a2686deb1cf6fc179de72ec"),
    ("standard", "arm64"): (161532571, "49717ef7234cd889e782fcf3c1006707bcf059fbe818a861f38d0893049295bd"),
    ("google", "arm64"): (161548036, "d3c69122c6dfb2eecd345ca361925b37598c9fb1c0d2360a82ce6b51f5cc4af8"),
}
HOST_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}
SOCKET = Path("/var/run/docker.sock")
ENDPOINT = "unix:///var/run/docker.sock"
INFO = "[{{json .OSType}},{{json .Architecture}},{{json .DriverStatus}}]"
DISK_ADVISORY_GIB = 8
PORTS = (18080, 18081, 18082)


def _stamp(st):
    return st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _matches(path, size, digest):
    """Read at most the expected size. Reject changes, pipes, devices and aliases."""
    try:
        initial = path.lstat()
        if (not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1 or initial.st_size != size
                or path.absolute() != path.resolve(strict=True)):
            return False
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(path, flags), "rb") as f:
            if _stamp(os.fstat(f.fileno())) != _stamp(initial):
                return False
            hashed = hashlib.sha256()
            remaining = size
            while remaining:
                block = f.read(min(remaining, 1 << 20))
                if not block:
                    return False
                hashed.update(block)
                remaining -= len(block)
            return (hashed.hexdigest() == digest and _stamp(initial) == _stamp(os.fstat(f.fileno()))
                    == _stamp(path.lstat()))
    except (OSError, RuntimeError, ValueError, AttributeError):
        return False


def _ubuntu():
    try:
        version = platform.freedesktop_os_release()
        return sys.platform == "linux" and version.get("ID") == "ubuntu" and version.get("VERSION_ID") == "24.04"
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


def _tools(archive):
    # Match the installer PATH but never use the delivery tree or a relative search path.
    try:
        blocked = {Path(__file__).resolve().parent, Path.cwd()}
        delivery = archive.parent.resolve() if archive else None
        tools = {}
        for name in ("node", "npm", "git", "nginx", "openssl", "docker"):
            exe = shutil.which(name)
            if exe and os.path.isabs(exe):
                path = Path(exe)
                dirs = (path.parent, path.parent.resolve(strict=True), path.resolve(strict=True).parent)
                if any(d in blocked or (delivery and d.is_relative_to(delivery)) for d in dirs):
                    continue
                tools[name] = exe
        return tools
    except (OSError, RuntimeError, ValueError):
        return {}


def _probe(tools, name, *args):
    """Do not inherit Docker contexts, user profiles, Node hooks, npm credentials or proxies."""
    if name not in tools:
        return ""
    env = dict(PATH=os.pathsep.join([str(Path(tools.get("node", "/usr/bin/node")).parent), os.defpath]),
               HOME="/nonexistent", LC_ALL="C", npm_config_userconfig=os.devnull, npm_config_offline="true",
               npm_config_logs_max="0", npm_config_update_notifier="false")
    try:
        run = subprocess.run([tools[name], *args], cwd="/", env=env, stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=12)
        if name == "node" and run.returncode and b"libatomic.so.1" in run.stderr:
            return "libatomic.so.1"
        if run.returncode == 0 and len(run.stdout) <= 16384:
            return run.stdout.decode("utf-8").rstrip("\r\n")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pass
    return ""


def _node(version):
    # Same stable major/minor requirement as the packaged deploy._probe_prerequisites.
    match = re.fullmatch(r"v(24|26)\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})", version)
    return bool(match and (match[1] == "26" or int(match[2]) >= 15))


def _docker(tools, arch):
    if os.getenv("DOCKER_HOST", "") not in ("", ENDPOINT) or os.getenv("DOCKER_CONTEXT", "") not in ("", "default"):
        return "기본 로컬 Docker 소켓을 사용하는 터미널에서 다시 점검하세요. 다른 엔진에는 연결하지 않습니다."
    if "docker" not in tools:
        return "설치 계정에서 Docker CLI 실행 경로를 확인하세요."
    issue = "로컬 Docker 실행 상태와 설치 계정의 기본 소켓 접근 권한을 확인하세요."
    try:
        if not SOCKET.is_socket():
            return issue
        info = json.loads(_probe(tools, "docker", "--host", ENDPOINT, "info", "--format", INFO))
    except (OSError, ValueError, RecursionError):
        return issue
    if not isinstance(info, list) or len(info) != 3:
        return issue
    system, machine, storage = info
    if system != "linux" or machine not in (arch, *[k for k, v in HOST_ARCH.items() if v == arch]):
        return "서버 CPU와 같은 아키텍처의 Linux Docker 엔진을 준비하세요."
    if not isinstance(storage, list) or not all(isinstance(row, list) and len(row) == 2 for row in storage):
        return issue
    if [v for k, v in storage if k == "driver-type"] != ["io.containerd.snapshotter.v1"]:
        return "채점기 등록에 필요한 Docker containerd 이미지 저장소를 관리자와 확인하세요."
    return ""


def _occupied():
    # Read the kernel's listener table without connecting to or binding a port.
    used = set()
    for name in ("tcp", "tcp6"):
        try:
            lines = (Path("/proc/net") / name).read_text("ascii").splitlines()
        except FileNotFoundError:
            if name == "tcp6":
                continue
            return None
        except (OSError, UnicodeError):
            return None
        if not lines or "local_address" not in lines[0]:
            return None
        for line in lines[1:]:
            fields = line.split()
            if len(fields) < 4 or not re.fullmatch("[0-9A-Fa-f]+:[0-9A-Fa-f]{4}", fields[1]):
                return None
            if fields[3] == "0A":
                used.add(int(fields[1].split(":")[1], 16))
    return used


def _space(path):
    try:
        if not path.is_dir():
            return "기존 폴더를 지정해 여유 공간을 확인하세요."
        if shutil.disk_usage(path).free < DISK_ADVISORY_GIB * (1 << 30):
            return "여유 공간이 8 GiB 미만입니다. 설치·임시 빌드·백업에 필요한 공간을 확인하세요."
    except (OSError, ValueError):
        return "사용할 볼륨의 여유 공간을 직접 확인하세요."
    return ""


def check(archive=None, disk_dir=Path(".")):
    checks = []

    def add(key, label, issue="", severity="blocked"):
        checks.append(dict(id=key, label=label, status=severity if issue else "pass", action=issue))

    ubuntu = _ubuntu()
    arch = HOST_ARCH.get(platform.machine())
    user = hasattr(os, "geteuid") and os.getuid() == os.geteuid() != 0
    add("os", "Ubuntu 24.04", "" if ubuntu else "대상 Ubuntu 24.04 서버에서 실행하세요.")
    add("cpu", "서버 CPU", "" if arch else "x86-64 또는 ARM64 서버를 사용하세요.")
    add("account", "설치 전용 일반 계정", "" if user else "sudo 없이 설치 계정으로 다시 실행하세요.")
    add("python", "Python 3.12 · venv · ensurepip", "" if _python() else "CPython 3.12와 python3.12-venv를 준비하세요.")

    edition = None
    if archive is not None:
        match = re.fullmatch(rf"Autograde-Classroom-{RELEASE}-(standard|google)-(amd64|arm64)\.zip", archive.name)
        if not match:
            add("archive", "설치 ZIP", "이 버전의 원본 ZIP을 파일명 변경 없이 지정하세요.")
        elif match[2] != arch:
            add("archive", "설치 ZIP", "서버 CPU와 일치하는 설치판을 선택하세요.")
        elif not _matches(archive, *KITS[match.groups()]):
            add("archive", "설치 ZIP", "링크가 없는 원본 ZIP의 읽기 권한·용량·SHA-256을 확인하세요.")
        else:
            edition = match[1]
            add("archive", "설치 ZIP · 크기 및 SHA-256")

    if ubuntu and arch and user:
        tools = _tools(archive)
        for name in ("git", "nginx", "openssl"):
            add(name, name, "" if name in tools else f"{name} 설치와 설치 계정의 PATH를 확인하세요.")
        node = _probe(tools, "node", "--version")
        add("node", "Node.js 정식 버전", "" if _node(node) else
            "관리자에게 libatomic1 설치를 요청하세요." if node == "libatomic.so.1" else
            "Node.js 24.15 이상 24.x 또는 26.x 정식 버전으로 준비하세요.")
        npm = _probe(tools, "npm", "--version") if "node" in tools else ""
        add("npm", "npm", "" if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", npm) else "npm --version 출력을 확인하세요.")
        add("docker", "로컬 Docker · containerd", _docker(tools, arch))
        ports = _occupied()
        for port in PORTS:
            add(f"port_{port}", f"내부 포트 {port}", "포트 사용 여부를 직접 확인하세요." if ports is None else
                f"{port} 포트를 이미 사용 중입니다. 기존 서비스를 유지하고 다른 장비를 검토하세요." if port in ports else "")
        add("space", "설치 위치 여유 공간", _space(disk_dir), "warning")
        add("temporary", "임시 볼륨 여유 공간", _space(Path(os.getenv("TMPDIR") or "/tmp")), "warning")
    else:
        add("tools", "도구 및 내부 포트", "지원하는 서버에서 설치 계정으로 실행하면 점검합니다.", "skipped")

    ok = all(row["status"] != "blocked" for row in checks)
    return dict(schema="autograde.ubuntu-course-preflight.v1", release=RELEASE, arch=arch, edition=edition,
                ok=ok, checks=checks, archive_matched=edition is not None, publisher_verified=False,
                grading_verified=False, production_approved=False,
                next_step=("공급사 지문과 서명을 별도로 검증하고 START.html의 설치 전 점검을 진행하세요." if ok else
                           "필수 항목을 해결하고 같은 명령으로 다시 점검하세요."))


def main(argv=None):
    cli = argparse.ArgumentParser(allow_abbrev=False, description="Ubuntu 24.04 수업 서버 설치 전 읽기 전용 점검")
    cli.add_argument("--archive", type=Path, help="CPU에 맞는 원본 ZIP을 선택하면 내용 지문도 비교합니다.")
    cli.add_argument("--disk-dir", type=Path, default=Path("."), help="설치 상위 폴더. 기본은 현재 위치이며 8 GiB는 계획용 권장치입니다.")
    cli.add_argument("--json", action="store_true", help="경로·계정·명령 출력을 뺀 점검 기록")
    args = cli.parse_args(argv)
    report = check(args.archive, args.disk_dir)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Autograde {RELEASE} · Ubuntu 24.04 · {report['arch'] or 'CPU 확인 필요'}")
        labels = dict(blocked="필수 확인", warning="권장 확인", skipped="생략", **{"pass": "통과"})
        for row in report["checks"]:
            print(f"[{labels[row['status']]}] {row['label']}  {row['action']}".rstrip())
        print("설치 전 환경만 확인합니다. 공급사 서명·채점·운영 승인 여부는 별도로 확인하세요.")
        print(report["next_step"])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
