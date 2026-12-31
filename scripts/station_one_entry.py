"""Entry point embedded in one byte-pinned, internal Ubuntu classroom rehearsal kit."""
import argparse
from contextlib import contextmanager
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
from zipfile import ZipFile, ZIP_STORED

# Replaced at build time. No member, path or digest comes from a site-supplied manifest.
PACK = None
ERRORS = {
    "python": "관리자 권한 없이 Python 3.12에서 -ISB 옵션으로 실행하세요.",
    "media": "파일 이름, 용량과 별도 전달받은 SHA-256을 확인하세요. 링크를 사용할 수 없습니다.",
    "target": "Ubuntu 24.04와 CPU를 확인하세요. dpkg --print-architecture 결과와 같은 파일을 선택하세요.",
    "space": "실행 가능한 /tmp에 8 GiB 이상의 여유 공간을 준비하세요.",
    "output": "일반 계정이 쓸 수 있는 실제 경로에 새 결과 폴더를 지정하세요. 기존 경로와 링크는 사용할 수 없습니다.",
    "tools": "python3.12-venv, Node.js 24.15 이상 24.x 또는 26.x, npm, Git, Nginx, Docker와 PATH를 확인하세요.",
    "station": "운영 설정, sudo 환경 또는 기존 컨테이너가 감지됐습니다. 비어 있는 전용 시험 장비에서 실행하세요.",
    "ports": "루프백 TCP 18080~18082, UDP 18082가 비어 있는 시험 장비를 사용하세요.",
    "qa": "임시 Python 환경 준비에 실패했습니다. python3.12-venv와 /tmp 권한, CPU를 확인하세요.",
    "engine": "로컬 Linux Docker의 소켓, 접근 권한, CPU와 컨텍스트를 확인하세요.",
    "store": "이미지 등록에는 containerd 이미지 저장소가 필요합니다. 전용 시험 장비를 확인하세요.",
    "grader": "기존 채점 이미지와 해당 CPU의 지문을 확인하세요. 운영 이미지를 삭제하지 마세요.",
    "needs_grader": "채점 이미지가 없습니다. 전용 시험 장비에서만 --rehearse와 --install-grader를 함께 지정하세요.",
    "trial": "모의 수업에 실패했습니다. 시험 서버의 도구와 채점 환경을 확인하세요.",
    "restore": "복원 또는 재제출 확인에 실패했습니다. 장비와 임시 저장 공간을 확인하세요.",
    "receipt": "이 판의 기준과 결과가 다릅니다. 결과를 인수 기록으로 사용하지 마세요.",
    "interrupted": "시험이 중단되었습니다. 장비의 시험 프로세스와 임시 경로를 확인하세요.",
    "internal": "원본 파일과 전용 시험 환경을 확인하세요. 지원 요청에는 오류 코드만 전달하세요.",
}


class Stop(Exception):
    pass


def need(condition, code):
    if not condition:
        raise Stop(code)


@contextmanager
def step(code):
    try:
        yield
    except Stop:
        raise
    except Exception:
        raise Stop(code) from None


def real_directory(path):
    return path.anchor == "/" and ".." not in path.parts and path.resolve(strict=True) == path and path.is_dir()


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


def unpack(package, folder, spec):
    """Only materialize exact named, size-limited bytes in a fresh, private directory."""
    with step("media"):
        need(real_directory(package.parent) and package.name == spec["file"], "media")
        before = package.lstat()
        need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size < 210 << 20, "media")
        with os.fdopen(os.open(package, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as src, ZipFile(src) as z:
            need(stamp(before) == stamp(os.fstat(src.fileno())), "media")
            names = z.namelist()
            pins = spec["pins"]
            need(names == ["__main__.py", *sorted(pins)], "media")
            need(z.getinfo("__main__.py").file_size < 64 << 10 and not z.comment, "media")
            for name in names:
                info = z.getinfo(name)
                need(info.compress_type == ZIP_STORED and not info.flag_bits and not info.extra and not info.comment
                     and info.external_attr >> 16 == 0o100600 and info.file_size == info.compress_size, "media")
                if name == "__main__.py":
                    continue
                size, pin = pins[name]
                need(name in ("station.pyz", "grader.pyz", "components.json", spec["installer"])
                     or re.fullmatch(r"wheels/[A-Za-z0-9_.+-]+\.whl", name), "media")
                need(size == info.file_size and 0 < size <= 160 << 20, "media")
                dest = folder / name
                dest.parent.mkdir(mode=0o700, exist_ok=True)
                with z.open(info) as body, dest.open("xb") as output:
                    result = sha256()
                    while chunk := body.read(1 << 20):
                        result.update(chunk)
                        output.write(chunk)
                    need(output.tell() == size and result.hexdigest() == pin, "media")
            need(stamp(before) == stamp(package.lstat()) == stamp(os.fstat(src.fileno())), "media")


def prerequisites(cpu, package, output):
    with step("target"):
        need(sys.platform == "linux" and platform.machine() == {"amd64": "x86_64", "arm64": "aarch64"}[cpu], "target")
        host = platform.freedesktop_os_release()
        need(host.get("ID") == "ubuntu" and host.get("VERSION_ID") == "24.04", "target")
    with step("output"):
        if output is not None:
            need(real_directory(output.parent) and not os.path.lexists(output)
                 and os.access(output.parent, os.W_OK | os.X_OK), "output")
    with step("station"):
        need(not {"SUDO_USER", "AUTOGRADE_CONFIG", "AUTOGRADE_PILOT_CONFIG"}.intersection(os.environ), "station")
        dirs = [package.parent, Path.cwd(), Path.home()]
        if output:
            dirs.append(output.parent)
        for path in dirs:
            need(not any(os.path.lexists(p / m) for p in (path, *path.parents)
                         for m in ("pilot.csv", "deployment.json", "data/state.sqlite3", "run/control.sock")), "station")
    with step("space"):
        need(os.access("/tmp", os.W_OK | os.X_OK) and shutil.disk_usage("/tmp").free >= 8 << 30, "space")
    with step("tools"):
        path = os.environ["PATH"]
        need(all(Path(p).is_absolute() for p in path.split(os.pathsep)), "tools")
        need(all(shutil.which(k, path=path) for k in ("docker", "node", "git", "npm", "nginx")), "tools")


def run(command, env, code, timeout=180, *, structured=False):
    with step(code):
        child = subprocess.run(command, cwd=env["HOME"], env=env, timeout=timeout,
                               stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE)
        if structured:
            data = json.loads(child.stdout)
            need(type(data.get("ok")) is bool and child.returncode == int(not data["ok"]), code)
            return data
        need(child.returncode == 0, code)
        return child.stdout.decode().strip()


def engine(env):
    """Resolve one Unix socket before QA runs. No context switching or remote execution."""
    with step("engine"):
        endpoint = os.environ.get("DOCKER_HOST")
        if not endpoint or os.environ.get("DOCKER_CONTEXT"):
            config = {**env, "HOME": str(Path.home())}
            for name in ("DOCKER_CONFIG", "DOCKER_CONTEXT"):
                if name in os.environ:
                    config[name] = os.environ[name]
            endpoint = run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                           config, "engine", 30)
        need(endpoint.startswith("unix:///") and endpoint.isprintable() and not any(c in endpoint for c in "?#")
             and stat.S_ISSOCK(Path(endpoint[7:]).stat().st_mode), "engine")
        env["DOCKER_HOST"] = endpoint


def qa_python(work, env):
    with step("qa"):
        wheels = sorted((work / "wheels").glob("*.whl"))
        need(len(wheels) == 25, "qa")
        run([sys.executable, "-ISB", "-m", "venv", work / "env"], env, "qa", 420)
        py = work / "env/bin/python"
        pip = [py, "-IB", "-m", "pip", "--isolated", "--disable-pip-version-check", "--no-cache-dir"]
        run([*pip, "install", "--no-index", "--no-deps", "--only-binary=:all:", *wheels], env, "qa", 600)
        run([*pip, "check"], env, "qa")
        return py

def station(py, work, spec, env, *args):
    rehearsal = "--rehearse" in args
    response = run([py, "-ISB", work / "station.pyz", "--archive", work / spec["installer"],
                    "--edition", spec["edition"], "--json", *args], env, "trial" if rehearsal else "media",
                   None if rehearsal else 420, structured=True)
    if not response["ok"]:
        reason = response.get("code")
        raise Stop(reason if reason in ERRORS else "internal")
    action = "rehearse" if rehearsal else "verify" if "--verify-only" in args else "preflight"
    expected = {"action": action, "release": spec["release"], "target": "ubuntu-" + spec["cpu"],
                "edition": spec["edition"], "archive_sha256": spec["pins"][spec["installer"]][1],
                "synthetic": True, "services_started": rehearsal, "rehearsal_passed": rehearsal,
                "external_google_account_tested": False, "production_approved": False}
    if rehearsal:
        expected.update(scores=[60, 100, 60], previous_best=100, clean_stops=2, restored=True)
    need(all(response.get(k) == v and type(response[k]) is type(v) for k, v in expected.items()), "receipt")
    return expected


def grader(py, work, spec, env, mode):
    data = run([py, "-ISB", work / "grader.pyz", mode, "--json"], env, "grader", 480, structured=True)
    if not data["ok"]:
        raise Stop("store" if data.get("error") == "store" else "grader")
    need(data.get("arch") == spec["cpu"] and data.get("production_approved") is False, "grader")
    if mode == "--verify-only":
        need(data.get("status") == "verified", "grader")
    else:
        need(data.get("status") in {"installed", "reused"} and data.get("probe") == "ok"
             and data.get("runner_image") == spec["runner_image"], "grader")
    return data["status"]


def missing_image(env, spec):
    # An unsuccessful inspect does not by itself mean it is safe to install.
    tag = spec["runner_image"].split("@")[0].split("/")[-1] + ":offline"
    ids = run(["docker", "image", "ls", "--all", "-q", "--no-trunc", "--filter", "reference=" + tag],
              env, "engine", 30)
    need(not ids, "grader")
    need(not run(["docker", "ps", "--all", "--quiet"], env, "engine", 30), "station")
    with step("store"):
        drivers = json.loads(run(["docker", "info", "--format", "{{json .DriverStatus}}"], env, "engine", 30))
        need(["driver-type", "io.containerd.snapshotter.v1"] in drivers, "store")


def classroom(args, spec, work, env):
    if not args.json:
        print("시험 환경과 채점기를 확인하고 있습니다.", flush=True)
    engine(env)
    py = qa_python(work, env)
    installed = False
    try:
        verified = station(py, work, spec, env)
    except Stop as exc:
        if exc.args != ("grader",):
            raise
        missing_image(env, spec)
        if args.preflight:
            return dict(code="needs_grader", action="preflight", ready=False, message=ERRORS["needs_grader"])
        need(args.install_grader, "needs_grader")
        installed = grader(py, work, spec, env, "--install") == "installed"
        verified = station(py, work, spec, env)
    if args.preflight:
        return dict(**verified, ready=True, code="ready", message="사전 점검 통과 · 모의 수업을 진행할 수 있습니다.")
    need(args.rehearse is not None, "output")
    if not args.json:
        print("설치와 제출, 백업·복원, 재제출을 시험합니다. 완료될 때까지 기다려 주세요.", flush=True)
    result = station(py, work, spec, env, "--rehearse", args.rehearse)
    return dict(**result, code="passed", ready=True, grader_installed=installed,
                message="모의 수업과 복원 통과 · 최신 60점 · 이전 최고 100점 · 결과 폴더의 RESULT.html을 여세요.")


def execute(args, spec, package):
    need(__debug__ and sys.platform in ("linux", "darwin") and sys.version_info[:2] == (3, 12)
         and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
         and os.getuid() == os.geteuid() != 0, "python")
    if not args.verify_only:
        prerequisites(spec["cpu"], package, args.rehearse)
    with step("space"), TemporaryDirectory(prefix="ag-practice-", dir="/tmp") as temp:
        work = Path(temp).resolve(strict=True)
        unpack(package, work, spec)
        env = dict(PATH=os.environ.get("PATH", os.defpath), LANG="C.UTF-8", HOME=str(work), TMPDIR=str(work),
                   PIP_CONFIG_FILE=os.devnull, NEXT_TELEMETRY_DISABLED="1", PYTHONDONTWRITEBYTECODE="1")
        verified = station(sys.executable, work, spec, env, "--verify-only")
        grader(sys.executable, work, spec, env, "--verify-only")
        if args.verify_only:
            return dict(**verified, code="verified", ready=False,
                        message="파일 대조 통과 · 장비와 모의 수업은 아직 확인하지 않았습니다.")
        with step("internal"):
            return classroom(args, spec, work, env)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "한 가지 점검 모드를 선택하세요. --install-grader는 --rehearse에서만 사용할 수 있습니다.\n")


def parse(argv):
    parser = Parser(allow_abbrev=False, description="기관 내부용 Ubuntu 모의 수업 점검 · 실제 인수와 배포 승인은 별도입니다.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-only", action="store_true", help="동봉 파일 대조만 수행. Docker를 사용하지 않습니다.")
    mode.add_argument("--preflight", action="store_true", help="전용 시험 장비 확인. 채점 이미지와 서비스는 설치하지 않습니다.")
    mode.add_argument("--rehearse", type=Path, metavar="NEW_FOLDER", help="모의 수업과 복원 뒤 새 폴더에 결과 저장")
    parser.add_argument("--install-grader", action="store_true", help="누락된 채점 이미지를 로컬에 등록합니다. 시험 후에도 유지됩니다.")
    parser.add_argument("--json", action="store_true", help="JSON 결과 출력")
    args = parser.parse_args(argv)
    if args.install_grader and not args.rehearse:
        parser.error("")
    if args.rehearse:
        args.rehearse = args.rehearse.absolute()
    return args


def main(argv=None):
    args = parse(argv)
    result = dict(ok=False, release=PACK["release"], edition=PACK["edition"], target="ubuntu-" + PACK["cpu"],
                  ready=False, synthetic=True, rehearsal_passed=False, external_google_account_tested=False,
                  production_approved=False)
    try:
        result.update(execute(args, PACK, Path(sys.argv[0]).absolute()), ok=True)
    except (Exception, KeyboardInterrupt) as exc:
        code = "interrupted" if isinstance(exc, KeyboardInterrupt) else "internal"
        if isinstance(exc, Stop) and exc.args and exc.args[0] in ERRORS:
            code = exc.args[0]
        result.update(code=code, message=ERRORS[code])
    if args.json:
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    else:
        print(result["release"], result["edition"], result["target"], "[" + result["code"] + "]",
              result["message"], file=sys.stdout if result["ok"] else sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
