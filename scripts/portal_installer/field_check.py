"""Ubuntu 24.04 전용 시험 장비에서 Python 수업 설치판 d833beb51633을 점검합니다."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
from tempfile import mkdtemp, TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from scripts.classroom_trial import GRADERS, Stop, check_tools, prepare
from scripts.maintenance import qa_run
from scripts.portal_installer import field_cache, field_report as report, rehearsal as trial
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read


MACHINES = {"amd64": "x86_64", "arm64": "aarch64"}
PACKAGE = "Autograde-Check-ubuntu-{}.pyz"
LIMIT = 192 << 20
PINS = report.PINS


def operator(raw):
    digest = sha256(raw).hexdigest()
    edition = next((k for k, pin in PINS.items() if pin == digest), None)
    if not edition:
        raise Stop("설치판이 다르거나 손상됐습니다. d833beb51633 표준판 또는 Google 연동판 원본 ZIP을 확인하세요.")
    with ZipFile(BytesIO(raw)) as z:
        inner = sha256(z.read(edition + ".tar.gz")).hexdigest()
    return edition, verified_server(BytesIO(raw), edition, inner)


def payload(raw):
    with ZipFile(BytesIO(raw)) as z:
        names = z.namelist()
        if len(names) != len(set(names)) or sum(row.file_size for row in z.infolist()) > LIMIT:
            raise Stop("검사 파일의 중복 항목이나 크기를 확인하세요.")
        arch = z.read("target").decode("ascii")
        if arch not in MACHINES:
            raise Stop("검사기의 CPU 정보를 확인하세요.")
        cache = {n: z.read(n) for n in field_cache.PINS[arch]}
        field_cache.check(cache, arch)
        grader = z.read("grader.pyz")
        code = {n: z.read(n) for n in names if n.endswith(".py")}
        if (set(names) != {*code, *cache, "target", "grader.pyz", "code.json"}
                or sha256(grader).hexdigest() != GRADERS[arch]
                or z.read("code.json") != trial._encode({n: sha256(body).hexdigest() for n, body in code.items()})):
            raise Stop("검사 도구 구성 파일이 일치하지 않습니다. 원본을 다시 받으세요.")
        return arch, cache, grader, {n: code[n] for n in trial.DRIVER}


def environment(arch):
    if sys.platform != "linux" or os.getuid() != os.geteuid() or not os.getuid():
        raise Stop("전용 Ubuntu 24.04 시험 장비에서 일반 사용자로 실행하세요.")
    info = platform.freedesktop_os_release()
    if info.get("ID") != "ubuntu" or info.get("VERSION_ID") != "24.04":
        raise Stop("이 검사는 Ubuntu 24.04 LTS 전용입니다.")
    if platform.machine() != MACHINES[arch]:
        actual = next((a for a, name in MACHINES.items() if name == platform.machine()), None)
        if actual:
            raise Stop("CPU가 다릅니다. " + PACKAGE.format(actual) + " 파일을 사용하세요.")
        raise Stop("Ubuntu x86-64 또는 ARM64 장비에서 실행하세요.")
    if (os.environ.get("DOCKER_HOST", "") not in ("", "unix:///var/run/docker.sock")
            or os.environ.get("DOCKER_CONTEXT", "") not in ("", "default")):
        raise Stop("원격 Docker 설정을 사용할 수 없습니다. 시험 장비의 기본 로컬 Docker를 확인하세요.")
    if not Path("/var/run/docker.sock").is_socket():
        raise Stop("로컬 Docker 소켓을 찾지 못했습니다. 시험 장비에서 Docker 실행 상태를 확인하세요.")
    missing = [n for n in ("node", "npm", "nginx", "openssl", "docker", "git") if not shutil.which(n)]
    if missing:
        raise Stop("다음 프로그램의 설치와 PATH를 확인하세요 · " + ", ".join(missing))
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_CACHE_DIR="1", NEXT_TELEMETRY_DISABLED="1", npm_config_offline="true")
    return env


def verify_report(directory, edition, arch, pin):
    result = trial.pair(directory)
    report.validate(result, edition, arch, pin)
    if _read(directory / "RESULT.html", 256 << 10) != report.render(result):
        raise Stop("결과 화면이 검사 기록과 다릅니다. 같은 시험의 원본 파일 3개를 함께 확인하세요.")


def run(args, edition, raw, source, assets, env, kit, kit_hash):
    from institution_guard import exclusive_rehearsal

    arch, cache, grader, driver = assets
    out = args.output
    with qa_run.attempt(out, args.archive) as (work, result):
        env["HOME"] = str(work / "home")
        Path(env["HOME"]).mkdir()
        trial._write(work / "input/server.zip", raw)
        trial._write(work / "grader.pyz", grader)
        field_cache.extract(cache, work / "cache", arch)
        command = trial._driver(work, source, driver, env)
        print("의존성 준비 완료 · 채점 이미지 확인 중", flush=True)
        with exclusive_rehearsal():
            prepare(work, arch, args.install_grader, env)
        # The child owns the port lease throughout the test. Use a short path for its Unix socket.
        short = Path(mkdtemp(dir="/tmp", prefix="ag-class-"))
        folder = short / "run"
        print(f"모의 수업 시작 · 임시 위치 {short}", flush=True)
        trial._exercise([*command, "--operator", edition, "--sha256", PINS[edition], "--image", report.image(arch),
                         "--offline", work / "cache", "--archive", work / "input/server.zip", "--replacement",
                         "--output", folder], work, env)
        receipt = trial.pair(folder)
        total = sum(meta.st_size for p in work.rglob("*") if stat.S_ISREG((meta := p.lstat()).st_mode))
        result.update(passed=True, production_approved=False, trial=receipt, edition=edition, architecture=arch,
                      archive_sha256=PINS[edition], kit_sha256=kit_hash,
                      temporary_file_bytes=total + receipt["temporary_file_bytes"])
        final = dict(result, scratch_removed=True)
        report.validate(final, edition, arch, kit_hash)
        html = report.render(final)
        if _read(args.archive, 34 << 20) != raw or sha256(_read(kit, LIMIT)).hexdigest() != kit_hash:
            raise Stop("실행 중 설치판이나 검사기가 변경됐습니다. 원본을 확인하세요.")
    # The outer record includes the full nested record. Publish success only after
    # verifying that its private scratch tree was actually removed.
    if trial.pair(out) != final or trial.pair(folder) != receipt:
        raise Stop("결과 저장을 확인할 수 없어 임시 기록을 보존합니다.")
    for name in ("verified.json", "summary.json"):
        (folder / name).unlink()
    folder.rmdir()
    short.rmdir()
    trial._write(out / "RESULT.html", html)
    verify_report(out, edition, arch, kit_hash)
    print("복원과 재제출 확인 완료 · 결과 폴더의 RESULT.html을 여세요.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=_cli_path, required=True, help="원본 설치 ZIP")
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--verify-only", action="store_true", help="설치 ZIP과 검사기만 대조")
    modes.add_argument("--check", action="store_true", help="장비와 등록한 채점 이미지 점검")
    modes.add_argument("--run", action="store_true", help="설치·제출·중단·복원·재제출 시험")
    modes.add_argument("--verify-report", type=_cli_path, metavar="DIR", help="보관한 결과 대조")
    parser.add_argument("--output", type=_cli_path, help="결과를 저장할 새 폴더")
    parser.add_argument("--install-grader", action="store_true", help="시험 장비의 Docker에 채점 이미지 등록 허용")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        parser.error("python3.12 -ISB 명령으로 실행하세요.")
    if args.run != bool(args.output) or (args.install_grader and not args.run):
        parser.error("--run과 --output은 함께 사용하세요. --install-grader는 시험 실행 중에만 허용됩니다.")
    if args.run:
        trial._destination(args.output)
    os.umask(0o077)
    raw = _read(args.archive, 34 << 20)
    edition, source = operator(raw)
    kit = _cli_path(sys.argv[0])
    packed = _read(kit, LIMIT)
    pin = sha256(packed).hexdigest()
    assets = payload(packed)
    del packed
    arch = assets[0]
    print(("표준판" if edition == "standard" else "Google 연동판") + " · " + arch
          + " · d833beb51633 설치 ZIP과 오프라인 구성 확인", flush=True)
    if args.verify_only:
        return
    if args.verify_report:
        verify_report(args.verify_report, edition, arch, pin)
        print("검사기, 설치 ZIP과 결과 파일 3개가 일치합니다. 서비스를 실행하지 않았습니다.")
        return
    from institution_guard import GuardError, exclusive_rehearsal
    env = environment(arch)
    try:
        with exclusive_rehearsal(), TemporaryDirectory(dir="/tmp") as tmp:
            env["HOME"] = tmp
            check_tools(args.output, env)
            if args.check:
                trial._write(Path(tmp) / "grader.pyz", assets[2])
                prepare(Path(tmp), arch, False, env)
                print("기존 채점 이미지와 시험 장비 확인 완료 · 다음 단계는 --run입니다.")
                return
        run(args, edition, raw, source, assets, env, kit, pin)
    except GuardError as exc:
        raise Stop(str(exc)) from None


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit("검사 중단 · " + str(exc))
    except (ValueError, OSError, KeyError, TypeError, AssertionError, RuntimeError, BadZipFile,
            subprocess.SubprocessError) as exc:
        sys.exit(f"검사 중단 · 원본 파일, 결과 폴더, 권한과 남은 공간을 확인하세요. ({type(exc).__name__})")
