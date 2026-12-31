"""Non-root operator commands for the optional dedicated .62 Ubuntu grading engine."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts import engine83_media as media
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read


RUNTIME = Path("/run/autograde-grader")
CLIENT = RUNTIME / "client"
SOCKET = RUNTIME / "docker.sock"
HOST = "unix://" + str(SOCKET)
CONFIG = Path("/etc/autograde-grader/daemon.json")
CONFIG_SHA = "52b3a0ebab6c156f158b7da5cda86120add85c9430ce65b18f4aebf12116ce83"
DOCKER = "/usr/bin/docker"
ARCH = {"x86_64": "amd64", "amd64": "amd64", "arm64": "arm64", "aarch64": "arm64"}
HINTS = {
    "ready": "전용 엔진과 채점 이미지를 확인했습니다. 실습 전 probe로 입력 파일 접근을 점검하세요.",
    "needs_grader": "준비된 이미지가 없습니다. 원본 통합 설치 ZIP으로 prepare를 실행하세요.",
    "installed": "전용 엔진에 채점기를 등록하고 Python 시험 실행을 확인했습니다.",
    "present": "기존 채점기 지문과 Python 시험 실행을 확인했습니다.",
    "passed": "모의 입력의 읽기 전용 연결과 격리 실행을 확인했습니다.",
    "unavailable": "전용 엔진에 연결할 수 없습니다. autograde-grader.service 상태를 확인하세요.",
    "platform": "Ubuntu 24.04, CPU와 채점기 종류를 확인하세요.",
    "account": "전용 운영 계정에서 Python 3.12 -ISB로 실행하세요. sudo와 관리자 계정은 허용하지 않습니다.",
    "permission": "전용 운영 계정과 autograde-engine 그룹, 전용 소켓 소유권 및 접근 권한을 확인하세요.",
    "configuration": "전용 엔진 설정과 설치 경로가 원본과 다릅니다. 관리자에게 대조를 요청하세요.",
    "engine": "전용 엔진의 경로 또는 식별 정보가 일치하지 않습니다. 다른 엔진으로 전환하지 않습니다.",
    "docker": "Ubuntu Docker 실행 파일과 전용 엔진의 응답을 확인하세요.",
    "changed": "점검 중 엔진이 교체됐습니다. 서비스 상태와 이미지를 다시 확인하세요.",
    "store": "전용 containerd 이미지 저장소와 overlayfs 설정을 확인하세요.",
    "identity": "등록된 이미지와 승인 지문이 다릅니다. 기존 이미지는 교체하지 않습니다.",
    "occupied": "다른 이미지 또는 컨테이너가 있습니다. 기존 작업을 먼저 확인하세요.",
    "media": "교과목 서버에 맞는 원본 R10.49.62 Ubuntu 통합 ZIP의 이름과 지문을 확인하세요.",
    "storage": "실행 계정의 임시 폴더 사용 권한과 여유 공간을 확인하세요.",
    "grader": "채점기 검증을 마치지 못했습니다. 원본과 전용 엔진을 확인하세요.",
    "load": "채점기 등록이 중단됐습니다. 메모리 여유와 전용 엔진 로그를 확인하세요.",
    "probe": "격리 실행을 확인하지 못했습니다. 전용 계정의 입력 읽기 권한과 엔진 자원을 확인하세요.",
    "command": "실행 명령을 확인하세요. run -- 뒤에 프로그램과 인자를 지정하세요.",
    "interrupted": "점검이 중단됐습니다. 다시 시작하기 전에 엔진 상태를 확인하세요.",
    "internal": "확인을 마치지 못했습니다. 전용 엔진과 도구의 지문을 대조하세요.",
}


class Failure(Exception):
    pass


def require(ok, code):
    if not ok:
        raise Failure(code)


def environment(source):
    """Scope selection to this process tree. Do not use a saved Docker context."""
    env = {k: v for k, v in source.items()
           if not k.startswith(("DOCKER_", "BUILDKIT_", "BUILDX_", "COMPOSE_", "BASH_FUNC_"))}
    dirs = [p for p in env.get("PATH", "").split(os.pathsep)
            if Path(p).is_absolute() and ".." not in Path(p).parts]
    env.update(DOCKER_HOST=HOST, DOCKER_CONFIG=str(CLIENT),
               PATH=os.pathsep.join(dict.fromkeys([*dirs, "/usr/bin", "/bin"])))
    return env


def check_cli(env):
    # Preserve an operator's selected Node.js, but never let a different Docker
    # binary intercept calls made by the original offline installer and workers.
    candidate = shutil.which("docker", path=env["PATH"])
    try:
        require(candidate and Path(candidate).resolve(strict=True) == Path(DOCKER), "docker")
    except (OSError, RuntimeError):
        raise Failure("docker") from None


def local(cpu):
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__ and sys.platform == "linux", "platform")
    require(os.getuid() == os.geteuid() != 0 and os.getgid() == os.getegid() != 0
            and not {"SUDO_UID", "SUDO_USER", "SUDO_GID"}.intersection(os.environ), "account")
    host = platform.freedesktop_os_release()
    require(cpu and host.get("ID") == "ubuntu" and host.get("VERSION_ID") == "24.04", "platform")


def endpoint():
    import grp
    try:
        parent = RUNTIME.lstat()
        sock = SOCKET.lstat()
    except FileNotFoundError:
        raise Failure("unavailable") from None
    except OSError:
        raise Failure("permission") from None
    try:
        group = grp.getgrnam("autograde-engine").gr_gid
        require(group != 0 and group in {os.getegid(), *os.getgroups()}
                and stat.S_ISSOCK(sock.st_mode) and sock.st_uid == 0 and sock.st_gid == group
                and stat.S_IMODE(sock.st_mode) == 0o660 and sock.st_nlink == 1, "permission")
    except KeyError:
        raise Failure("permission") from None
    try:
        for path in (RUNTIME.parent, RUNTIME, CLIENT, CONFIG.parent):
            info = path.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                    "configuration")
        require(not any(CLIENT.iterdir()) and CONFIG.lstat().st_uid == 0 and not CONFIG.lstat().st_mode & 0o022
                and sha256(_read(CONFIG, 4096)).hexdigest() == CONFIG_SHA, "configuration")
        cli = Path(DOCKER).lstat()
        require(stat.S_ISREG(cli.st_mode) and cli.st_uid == 0 and not cli.st_mode & 0o022, "docker")
    except (OSError, ValueError):
        raise Failure("configuration") from None
    return parent.st_dev, parent.st_ino, sock.st_dev, sock.st_ino, sock.st_ctime_ns


def docker(env, *args, timeout=15):
    require(env.get("DOCKER_HOST") == HOST and env.get("DOCKER_CONFIG") == str(CLIENT)
            and "DOCKER_CONTEXT" not in env, "engine")
    try:
        child = subprocess.run([DOCKER, "--host", HOST, *args], env=env, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout)
        require(child.returncode == 0 and len(child.stdout) <= 256 << 10, "docker")
        return child.stdout.decode("utf-8").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise Failure("docker") from None


def info(cpu, env):
    before = endpoint()
    raw = docker(env, "info", "--format", "{{json .}}")
    try:
        row = json.loads(raw, object_pairs_hook=_unique)
        require(row["OSType"] == "linux" and ARCH.get(row["Architecture"]) == cpu, "platform")
        require(row["Driver"] == "overlayfs"
                and ["driver-type", "io.containerd.snapshotter.v1"] in row["DriverStatus"], "store")
        require(row["DockerRootDir"] == str(RUNTIME / "data/docker")
                and row["Labels"] == ["io.autograde.engine=classroom-62"]
                and row["LoggingDriver"] == "none" and isinstance(row["ID"], str) and row["ID"]
                and not any(s.startswith(("name=rootless", "name=userns")) for s in row["SecurityOptions"]),
                "engine")
        require(before == endpoint(), "changed")
        return before, row["ID"]
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        raise Failure("engine") from None


def image_ready(cpu, env):
    pin = media.image(cpu)
    repo = pin.removeprefix("docker.io/library/").split("@")[0]
    tag = repo + ":offline"
    entries = docker(env, "image", "ls", "--all", "--quiet", "--no-trunc")
    if not entries:
        return False
    tagged = docker(env, "image", "ls", "--all", "--quiet", "--no-trunc", "--filter", "reference=" + tag)
    require(tagged, "identity")
    require(set(entries.splitlines()) == set(tagged.splitlines()) and len(set(entries.splitlines())) == 1, "occupied")
    found = []
    for ref in (tag, pin):
        result = docker(env, "image", "inspect", ref, "--format",
                        "[{{json .Os}},{{json .Architecture}},{{json .RepoDigests}},{{json .Id}}]")
        try:
            system, machine, digests, image_id = json.loads(result)
            require(system == "linux" and machine == cpu and type(digests) is list
                    and (pin in digests or pin.removeprefix("docker.io/library/") in digests)
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", image_id), "identity")
            found.append(image_id)
        except (ValueError, TypeError, RecursionError):
            raise Failure("identity") from None
    require(found[0] == found[1], "identity")
    return True


def probe(cpu, env):
    """Check the actual operator UID and a synthetic read-only bind without any student file."""
    script = ("import os,sys; p='/workspace/submission'; "
              "assert sys.version_info[:3]==(3,12,14) and os.getuid()!=0; "
              "assert os.statvfs(p).f_flag & os.ST_RDONLY and os.statvfs('/').f_flag & os.ST_RDONLY; "
              "assert open(p+'/input','rb').read()==b'41'; print('42')")
    try:
        with TemporaryDirectory(prefix="ag-bind-", dir="/tmp") as directory:
            entry = Path(directory) / "input"
            entry.write_bytes(b"41")
            entry.chmod(0o400)
            os.chmod(directory, 0o500)
            try:
                answer = docker(env, "run", "--rm", "--pull=never", "--network=none", "--read-only",
                                "--cap-drop=ALL", "--security-opt=no-new-privileges", "--log-driver=none",
                                "--user", f"{os.getuid()}:{os.getgid()}", "--pids-limit=16", "--memory=96m",
                                "--memory-swap=96m", "--cpus=1", "--entrypoint=/usr/local/bin/python3",
                                "--mount", f"type=bind,src={directory},dst=/workspace/submission,readonly",
                                media.image(cpu), "-ISB", "-c", script, timeout=45)
                require(answer == "42", "probe")
            finally:
                os.chmod(directory, 0o700)
    except (Failure, OSError):
        raise Failure("probe") from None


def act(args, cpu):
    local(cpu)
    env = environment(os.environ)
    check_cli(env)
    start = info(cpu, env)
    ready = image_ready(cpu, env)
    code = "ready" if ready else "needs_grader"
    if args.action == "prepare":
        require(not docker(env, "ps", "--all", "--quiet"), "occupied")
        require(info(cpu, env) == start, "changed")
        code = media.prepare(args.server, cpu, env)
        require(code in ("installed", "present") and image_ready(cpu, env), "grader")
    elif args.action == "probe":
        require(ready, "needs_grader")
        probe(cpu, env)
        code = "passed"
    require(info(cpu, env) == start, "changed")
    if args.action == "run":
        require(ready, "needs_grader")
        try:
            os.execvpe(args.command[0], args.command, env)
        except (OSError, ValueError):
            raise Failure("command") from None
    return code


def parse(argv):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Autograde 전용 임시 채점 엔진 · Ubuntu 24.04")
    modes = parser.add_subparsers(dest="action", required=True)
    for key, text in (("status", "엔진과 승인 이미지 확인"), ("prepare", "원본 ZIP에서 누락된 채점기만 등록"),
                      ("probe", "모의 입력 읽기와 Python 실행 점검")):
        sub = modes.add_parser(key, allow_abbrev=False, help=text)
        sub.add_argument("--json", action="store_true")
        if key == "prepare":
            sub.add_argument("--server", type=_cli_path, required=True, action="append")
    run = modes.add_parser("run", allow_abbrev=False, help="현재 운영 계정에서 지정한 명령에만 전용 엔진 적용")
    run.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.action == "run":
        if len(args.command) < 2 or args.command[0] != "--" or not args.command[1]:
            parser.error(HINTS["command"])
        args.command = args.command[1:]
    elif args.action == "prepare":
        if len(args.server) != 1:
            parser.error("원본 ZIP 한 개만 지정하세요.")
        args.server = args.server[0]
    return args


def main():
    args = parse(sys.argv[1:])
    cpu = ARCH.get(platform.machine())
    try:
        code = act(args, cpu)
        ok = code in ("ready", "installed", "present", "passed")
    except (Failure, media.MediaError) as exc:
        ok = False
        code = str(exc) if str(exc) in HINTS and str(exc) not in ("ready", "installed", "present", "passed") else "internal"
    except KeyboardInterrupt:
        code, ok = "interrupted", False
    except Exception:
        code, ok = "internal", False
    if getattr(args, "json", False):
        result = dict(schema="autograde.engine.v1", release="R10.49.62", cpu=cpu, ok=ok,
                      code=code, production_approved=False)
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"[{code}] {HINTS[code]}", file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1
