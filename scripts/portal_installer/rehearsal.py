"""Ubuntu 24.04 ARM64용 기관 평가판 검사. 실제 학생이나 기존 서비스는 사용하지 않습니다."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
from tempfile import mkdtemp, TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from scripts.classroom_trial import GRADERS, IMAGES, Stop, check_tools, prepare
from scripts.maintenance import qa_run
from scripts.portal_installer import arm_cache, rehearsal_report
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read


PINS = {
    "standard": "2a15852f498f302b6815ecf8a63593a1aac9be08599440256dca8c1decc4bc71",
    "google": "8fcca8ba4976dd5ccc510d8aad50a917fa1a2680e8f139669613cf6adc008815",
}
IMAGE = "docker.io/library/autograde-kit-python-312-" + IMAGES["arm64"][:16] + "@sha256:" + IMAGES["arm64"]
GRADER = "grader/Autograde-Python-Grader-linux-arm64.pyz"
DRIVER = (
    "scripts/demo_python_class.py", "scripts/delivery_signature/verify.py", "scripts/maintenance/qa_run.py",
    "scripts/portal_installer/prepare.py", "scripts/qa_files.py",
    *("tests/isolated/" + module + ".py" for module in (
        "check_installed_class", "check_rubric_installation", "classroom_https", "institution_capacity",
        "institution_capacity_export", "institution_guard", "institution_web_capacity", "mixed_class",
        "python_class_load", "restore_artifacts", "restore_class", "test_institution_outage",
        "test_python_https_classroom", "test_python_institution_install", "test_python_lesson_export",
        "test_rubric_oci", "test_rubric_restore",
    )),
)
STEPS = {
    "preflight ": "서버 사전 점검 통과 · 설치 중",
    "installed and matched wheel": "설치 파일 대조 완료 · 교수자와 실습 준비 중",
    "Enrolled ": "가상 학생 40명 등록 완료 · 웹과 IDE 경로에서 동시 제출 중",
    "Setup ": "실습 수령 완료 · 첫 제출 40건의 채점 결과 확인 중",
    "first ": "첫 제출 검증 완료 · 마감 직전 재제출 시점을 기다리는 중",
    "second ": "재제출 40건 접수 완료 · 시험 서버 중단 준비 중",
    "Own supervisor interrupted": "시험 서버 중단 재현 · 미처리 제출 확인 중",
    "Reconciled ": "제출 80건 확인 · 백업 및 새 설치 준비 중",
    "Restored new installation": "복원 완료 · 원본과 학생별 접근 권한 확인 중",
    "Restored student checks": "제출 파일과 성적 대조 완료 · 복원 후 재제출 중",
    "Fresh IDE submission": "복원 후 재제출과 추가 백업 확인 완료",
}


def operator(raw):
    actual = sha256(raw).hexdigest()
    edition = next((k for k, pin in PINS.items() if actual == pin), None)
    if not edition:
        raise Stop("설치 ZIP 지문이 다릅니다. 58b007f9d7f6 표준판 또는 Google판 원본을 사용하세요.")
    with ZipFile(BytesIO(raw)) as z:
        digest = sha256(z.read(edition + ".tar.gz")).hexdigest()
    return edition, verified_server(BytesIO(raw), edition, digest)


def payload(raw):
    with ZipFile(BytesIO(raw)) as z:
        cache = {k: z.read(k) for k in arm_cache.PINS}
        arm_cache._check(cache)
        grader = z.read(GRADER)
        driver = {n: z.read(n) for n in DRIVER}
        if (sha256(grader).hexdigest() != GRADERS["arm64"] or len(set(z.namelist())) != len(z.namelist())
                or z.testzip() is not None):
            raise Stop("검사 도구의 구성 파일을 확인하세요.")
    return cache, grader, driver


def environment():
    if sys.platform != "linux" or platform.machine() != "aarch64" or os.getuid() == 0:
        raise Stop("전용 Ubuntu 24.04 ARM64 장비에서 일반 계정으로 점검하세요.")
    info = platform.freedesktop_os_release()
    if info.get("ID") != "ubuntu" or info.get("VERSION_ID") != "24.04":
        raise Stop("Ubuntu 24.04 LTS가 필요합니다.")
    if (os.environ.get("DOCKER_HOST", "") not in ("", "unix:///var/run/docker.sock")
            or os.environ.get("DOCKER_CONTEXT", "") not in ("", "default")
            or not Path("/var/run/docker.sock").is_socket()):
        raise Stop("시험 장비의 기본 로컬 Docker 소켓을 확인하세요. 원격 Docker 설정은 지원하지 않습니다.")
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_CACHE_DIR="1", NEXT_TELEMETRY_DISABLED="1", npm_config_offline="true")
    missing = [n for n in ("node", "npm", "nginx", "openssl", "docker", "git") if not shutil.which(n)]
    if missing:
        raise Stop("설치 및 PATH 확인 · " + ", ".join(missing))
    return env


def _write(path, raw):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)


def _encode(record):
    return (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def pair(directory):
    # Byte comparison also rejects duplicate fields and JSON true/1 or 40/40.0 substitutions.
    raw = _read(directory / "summary.json", 128 << 10)
    result = json.loads(raw)
    if (type(result) is not dict or result.get("scratch_removed") is not True or raw != _encode(result)
            or _read(directory / "verified.json", 128 << 10)
            != _encode({k: v for k, v in result.items() if k != "scratch_removed"})):
        raise Stop("검증 직후와 임시 폴더 정리 후의 결과가 일치하지 않습니다.")
    return result


def validate(result, edition, kit_hash):
    trial = result["trial"]
    if (result.keys() != {"trial", "kit_sha256", "archive_sha256", "edition", "passed", "production_approved",
                         "scratch_removed", "temporary_file_bytes"}
            or result["kit_sha256"] != kit_hash or result["archive_sha256"] != PINS[edition]
            or result["edition"] != edition or result["passed"] is not True or result["scratch_removed"] is not True
            or result["production_approved"] is not False or type(result["temporary_file_bytes"]) != int
            or type(trial["temporary_file_bytes"]) is not int or trial["temporary_file_bytes"] <= 0
            or result["temporary_file_bytes"] <= trial["temporary_file_bytes"] or trial["platform"] != "ubuntu"):
        raise Stop("검사 도구, 설치판 또는 시험 결과가 일치하지 않습니다.")
    rehearsal_report.validate(trial, edition, PINS[edition], IMAGE)


def verify_report(directory, edition, kit_hash):
    result = pair(directory)
    validate(result, edition, kit_hash)
    if _read(directory / "RESULT.html", 256 << 10) != rehearsal_report.render(result):
        raise Stop("결과 화면과 기록이 일치하지 않습니다.")


def _driver(work, source, driver, env):
    project = work / "driver"
    for name, data in driver.items():
        _write(project / name, data)
    for name, data in source.items():
        if name.startswith(("source/src/", "source/scripts/deploy/")):
            _write(project / name.removeprefix("source/"), data)
    venv = work / "checks"
    python = venv / "bin/python"
    for cmd in ([sys.executable, "-IB", "-m", "venv", venv],
                [python, "-IB", "-m", "pip", "install", "--no-index", "--no-deps", "--no-cache-dir",
                 *sorted((work / "cache/wheels").glob("*.whl"))]):
        subprocess.run(cmd, cwd=work, env=env, check=True, capture_output=True, timeout=120)
    return [python, "-IB", project / "tests/isolated/check_installed_class.py"]


def _exercise(command, work, env):
    # Only known progress markers leave the private exercise. Never echo tokens, credentials or a raw traceback.
    last = "설치 준비"
    with subprocess.Popen(command, cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        frames = []
        for raw in proc.stdout:
            line = raw.decode(errors="replace").rstrip()
            for prefix, label in STEPS.items():
                if line.startswith(prefix):
                    last = label
                    print(label, flush=True)
            frame = re.fullmatch(r'  File ".*/([A-Za-z0-9_]+\.py)", line (\d+), in .*', line)
            if frame:
                frames.append(":".join(frame.groups()))
            error = re.fullmatch(r"(?:\w+\.)*(\w+(?:Error|Exception|Timeout))(?:\s*:.*)?", line)
            if error:
                frames.append(error.group(1))
            status = re.fullmatch(r"(?:<run_path>\.)?DemoHTTPError: .* · HTTP ([45]\d\d)", line)
            if status:
                frames.append("HTTP " + status.group(1))
            missing = re.fullmatch(r"ModuleNotFoundError: No module named '([a-zA-Z_0-9.]+)'", line)
            if missing:
                frames.append(missing.group(1))
        if proc.wait() != 0:
            detail = " → ".join(frames[-5:]) or "종료 코드 " + str(proc.returncode)
            raise Stop(f"{last} 단계에서 중단했습니다. 시험 장비의 자원과 설치 조건을 확인하세요. ({detail})")


def _destination(out):
    if (os.path.lexists(out) or not out.parent.is_dir() or out.parent.resolve(strict=True) != out.parent
            or not out.name or out.name == ".."):
        raise Stop("이미 있거나 링크를 거치는 결과 경로입니다. 실제 상위 폴더에 새 이름을 지정하세요.")


def run(args, edition, raw, source, assets, env, kit, kit_hash):
    cache, grader, driver = assets
    out = args.output
    _destination(out)
    with qa_run.attempt(out, args.archive) as (work, result):
        env["HOME"] = str(work / "home")
        Path(env["HOME"]).mkdir()
        _write(work / "input/server.zip", raw)
        _write(work / "grader.pyz", grader)
        arm_cache.extract(cache, work / "cache")
        command = _driver(work, source, driver, env)
        print("오프라인 의존성 확인 완료 · 채점 이미지 점검 중", flush=True)
        prepare(work, "arm64", args.install_grader, env)
        # A short private path is required for the supervisor's Unix socket, even with a deep results path.
        short = Path(mkdtemp(dir="/tmp", prefix="ag-class-"))
        trial_dir = short / "run"
        print(f"설치 시험 시작 · 임시 경로 {short}", flush=True)
        _exercise([*command, "--operator", edition, "--sha256", PINS[edition], "--image", IMAGE,
                   "--offline", work / "cache", "--archive", work / "input/server.zip", "--replacement",
                   "--output", trial_dir], work, env)
        trial = pair(trial_dir)
        total = sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode))
        result.update(passed=True, production_approved=False, trial=trial, edition=edition,
                      archive_sha256=PINS[edition], kit_sha256=kit_hash,
                      temporary_file_bytes=total + trial["temporary_file_bytes"])
        final = dict(result, scratch_removed=True)
        validate(final, edition, kit_hash)
        html = rehearsal_report.render(final)
        if (_read(args.archive, 34 << 20) != raw or sha256(_read(kit, 180 << 20)).hexdigest() != kit_hash):
            raise Stop("진행 중 설치판 또는 검사 도구가 변경되었습니다.")
        for name in ("verified.json", "summary.json"):
            (trial_dir / name).unlink()
        trial_dir.rmdir()
        short.rmdir()
    _write(out / "RESULT.html", html)
    verify_report(out, edition, kit_hash)
    print("복원과 재제출 시험 통과 · 임시 사본 정리 완료 · 결과 폴더의 RESULT.html을 여세요.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", required=True, type=_cli_path, help="검사할 설치 ZIP 원본")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-only", action="store_true", help="설치판과 검사 도구 대조만 수행")
    mode.add_argument("--check", action="store_true", help="시험 장비와 기존 채점 이미지 실행 점검")
    mode.add_argument("--run", action="store_true", help="설치·동시 제출·복원·재제출 시험")
    mode.add_argument("--verify-report", type=_cli_path, metavar="DIR", help="기존 시험 기록과 화면 대조")
    parser.add_argument("--install-grader", action="store_true", help="실행 시 로컬 Docker에 시험 이미지 등록 허용")
    parser.add_argument("--output", type=_cli_path, help="시험 결과를 보관할 새 폴더")
    args = parser.parse_args()
    if not sys.flags.isolated or not sys.flags.no_site or not __debug__ or sys.version_info[:2] != (3, 12):
        parser.error("python3.12 -ISB 명령으로 실행하세요.")
    if args.run != bool(args.output) or args.install_grader and not args.run:
        parser.error("--run과 --output을 함께 사용하세요. --install-grader는 시험 실행 시에만 허용됩니다.")
    if args.run:
        _destination(args.output)
    os.umask(0o077)
    raw = _read(args.archive, 34 << 20)
    edition, source = operator(raw)
    kit = _cli_path(sys.argv[0])
    packed = _read(kit, 180 << 20)
    assets = payload(packed)
    kit_hash = sha256(packed).hexdigest()
    del packed
    print(("표준판" if edition == "standard" else "Google판") + " · 설치 ZIP과 오프라인 구성 파일 일치", flush=True)
    if args.verify_only:
        return
    if args.verify_report:
        verify_report(args.verify_report, edition, kit_hash)
        print("보관한 결과와 설치 ZIP, 검사 도구가 일치합니다. 서비스를 실행하지 않았습니다.")
        return
    from institution_guard import GuardError, exclusive_rehearsal
    env = environment()
    try:
        with exclusive_rehearsal(), TemporaryDirectory(dir="/tmp") as tmp:
            env["HOME"] = tmp
            check_tools(args.output, env)
            if args.check:
                _write(Path(tmp) / "grader.pyz", assets[1])
                prepare(Path(tmp), "arm64", False, env)
                print("장비와 채점 이미지 점검 통과 · 수업 시험은 --run으로 진행하세요.")
                return
    except GuardError as error:
        raise Stop(str(error)) from None
    run(args, edition, raw, source, assets, env, kit, kit_hash)


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit("검사 중단 · " + str(exc))
    except (ValueError, OSError, KeyError, TypeError, AssertionError, RuntimeError, BadZipFile,
            subprocess.SubprocessError) as exc:
        sys.exit(f"검사 중단 · 설치판, 검사 기록, 접근 권한과 남은 공간을 확인하세요. ({type(exc).__name__})")
