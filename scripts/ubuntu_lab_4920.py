"""Offline Python classroom acceptance. Run the built Ubuntu-Lab.pyz, not this source."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from zipfile import BadZipFile, ZipFile

if __package__:
    from . import ubuntu_lab_4919 as common, ubuntu_trial_guard_4920 as guard
else:
    import ubuntu_lab_4919 as common, ubuntu_trial_guard_4920 as guard

RELEASE = "R10.49.20"
SETUP = f"Autograde-Python-Setup-{RELEASE}.zip"
SETUP_PIN = (116020327, "209bea5282dab99d622ec36b3d057ddc108dfcf7780b99c81a05a30d5ed27e9d")
FEEDBACK_PIN = "41b272bd46b87c2e9a415ce6b993d66dc98a333c1f5f7cc6ab3e43f346a2aea2"
TEST_PIN = "386e0b12ae90ddea68492e3c2bb071bf3eb3307d1df00ae8fd14fd0b7cb57639"
FEEDBACK = "Feedback-Check.pyz"
HINTS = {
    "web_capacity_first": "첫 동시 제출이 끝나지 않았습니다. 채점기와 접수 상태를 분리해 확인하세요. "
                          "빈 시험 장비에서 --run 대신 --probe-workers 2로 격리 채점을 점검할 수 있습니다.",
    "install": "초기 설치와 반복 설치를 확인하세요. 시스템 여유 공간과 Python·Node.js 패키지 점검 기록이 필요합니다.",
    "install_timeout": "첫 설치가 900초를 넘었습니다. CPU와 디스크 여유, Next.js 빌드 및 오프라인 캐시를 확인하세요.",
    "repeat_install_timeout": "반복 설치가 120초를 넘었습니다. 첫 설치 과정이 종료됐는지, 설치 폴더가 사용 중인지 확인하세요.",
    "cleanup": "임시 시험 환경 정리를 확인해야 합니다. 기존 수업 서버를 종료하지 말고 전산 담당자에게 문의하세요.",
    "interrupted": "시험이 중단됐습니다. 시험 전용 서버의 종료와 포트 반환을 확인한 뒤 다시 시도하세요.",
}
require = common.require
Stop = common.Stop


def record(path):
    """Reject ambiguous duplicate fields and nonstandard numbers even in failed runs."""
    def distinct(items):
        obj = dict(items)
        require(len(obj) == len(items), "기록에 중복된 항목이 있습니다.")
        return obj

    def invalid(_):
        raise Stop("기록의 수치 형식을 확인하세요.")

    require(path.resolve(strict=True) == path, "심볼릭 링크가 없는 시험 기록이 필요합니다.")
    obj = json.loads(common.offline.local(path, 64 << 10), object_pairs_hook=distinct, parse_constant=invalid)
    require(isinstance(obj, dict), "실행 결과 형식을 확인하세요.")
    return obj


def verify_feedback(data, edition, start, end):
    spec = common.offline.WEB_RELEASES[f"{RELEASE}-{edition}"]
    expected = dict(schema="autograde.batch-feedback-check.v2", release=RELEASE, edition=edition, mode="run",
                    passed=True, workers=8, synthetic=True, production_approved=False, kit_sha256=spec.kit,
                    image_sha256=common.GRADER, image_platform="linux/amd64", runner_sha256=spec.checker,
                    tool_sha256=FEEDBACK_PIN, test_sha256=TEST_PIN)
    require(all(type(data.get(k)) is type(v) and data[k] == v for k, v in expected.items())
            and "failed_stage" not in data, "공통 피드백 결과와 선택한 설치판을 확인하세요.")
    stamp = datetime.fromisoformat(data["started_utc"])
    require(stamp.tzinfo is not None and start <= stamp <= end, "이번 시험의 공통 피드백 기록이 필요합니다.")
    metrics = data["metrics"]
    require(metrics == common.COUNTS and all(type(v) is int for v in metrics.values()),
            "20명의 피드백 확인과 재제출 수치가 일치하지 않습니다.")


def patch_feedback(tool, folder, env, edition):
    # Keep the installation archive intact. Run the checked maintenance tool
    # separately, without replacing the earlier Feedback-Check.pyz on disk.
    with ZipFile(tool) as archive:
        data = archive.read("maintenance/" + FEEDBACK)
    require(sha256(data).hexdigest() == FEEDBACK_PIN, "피드백 점검기의 지문이 다릅니다.")
    target = folder / "maintenance"
    target.mkdir(mode=0o700)
    common.save(target / FEEDBACK, data)
    # Verify against the same extracted edition before starting any services.
    common.run_tool(folder, env, "maintenance/" + FEEDBACK, "--root", folder / "server",
                    "--edition", edition, "--verify-only", output=subprocess.DEVNULL)
    return target / FEEDBACK


def trial(folder, env, tool, args, result, label):
    code = guard.run([sys.executable, "-ISB", tool, *args], cwd=folder, env=env)
    paths = list(folder.glob(result))
    if code:
        reason = ""
        if len(paths) == 1:
            try:
                stage = record(paths[0]).get("failed_stage")
                reason = HINTS.get(stage, "")
            except (OSError, ValueError, TypeError, RecursionError, Stop, common.offline.Stop):
                pass
        raise Stop(f"{label} 중단 · {reason or '이번 실행의 결과 폴더와 터미널 안내를 확인하세요.'}")
    require(len(paths) == 1, f"이번 {label} 기록이 한 개여야 합니다.")
    return paths[0]


def rehearse(folder, env, edition, feedback, *, register=False, feedback_only=False):
    if not feedback_only:
        print("4/4 · 첫 설치·반복 설치와 20명의 공식 제출을 검사합니다.", flush=True)
        args = ["--edition", edition, "--run"]
        if register:
            args.append("--install-grader")
        # The original, pinned Ubuntu checker verifies its own JSON, HTML,
        # scores and freshness. A failed process cannot be rescued by a file.
        report = trial(folder, env, folder / common.UBUNTU, args,
                       f"Ubuntu-{edition}-*/Autograde-Web-*/classroom-20.json", "모의 수업")
        require(report.resolve(strict=True) == report and report.with_suffix(".html").is_file(),
                "이번 모의 수업의 원본 결과를 확인하세요.")
        print("모의 수업 결과 ·", report.with_suffix(".html"), flush=True)
    print("별도 임시 수업에서 20명의 공통 피드백과 재제출을 검사합니다.", flush=True)
    start = datetime.now(timezone.utc)
    args = ["--root", folder / "server", "--edition", edition, "--run", "--report", folder / "feedback.json"]
    path = trial(folder, env, feedback, args, "feedback.json", "공통 피드백")
    verify_feedback(record(path), edition, start, datetime.now(timezone.utc))
    print("공통 피드백 확인 20명 · 재제출 20명 ·", path)


def _stage_probe(tool, source, edition, folder):
    """Only use data from the pinned setup and the selected, pinned server archive."""
    with ZipFile(BytesIO(common.read_original(source, SETUP))) as setup:
        carrier = setup.read(f"Autograde-Python-Institution-{RELEASE}.zip")
    with ZipFile(BytesIO(carrier)) as kit:
        data = kit.read(edition + "/" + common.offline.KIT)
    require(sha256(data).hexdigest() == common.offline.WEB_RELEASES[RELEASE + "-" + edition].kit,
            "선택한 서버 설치 원본의 지문을 확인하세요.")
    prefix = "Autograde-Institution-Python/source/src/"
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as server:
        for item in server:
            if not item.name.startswith(prefix + "autograde/"):
                continue
            target = folder / item.name.removeprefix(prefix)
            require(item.isreg() and target.resolve().is_relative_to(folder), "예제 파일 구성을 확인하세요.")
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with server.extractfile(item) as stream:
                common.save(target, stream.read())
    with ZipFile(tool) as archive:
        common.save(folder / "probe.py", archive.read("ubuntu_grader_probe_4920.py"))


def probe_workers(tool, home, edition, env, count):
    print(f"공용 서버 설정을 변경하지 않고 채점기 {count}개로 정답과 오답을 동시에 점검합니다.", flush=True)
    with tempfile.TemporaryDirectory(dir=home, prefix="autograde-probe-") as work:
        folder = Path(work)
        _stage_probe(tool, tool.parent, edition, folder)
        rc = guard.run([sys.executable, "-ISB", folder / "probe.py", str(count)], cwd=folder, env=env)
    if rc:
        raise Stop("채점기 점검 실패 · 장비 여유와 작업자 수별 결과를 비교하고 컨테이너 정리를 확인하세요.")
    print("채점기 예제 통과 · 20명 동시 제출과 포털 점수 조회는 전체 시험에서 별도로 확인하세요.")
    return 0


def options(argv):
    parser = ArgumentParser(description=f"Ubuntu 24.04 Python 수업 검수 · {RELEASE}", allow_abbrev=False)
    parser.add_argument("--edition", choices=common.ready.EDITIONS, required=True)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--json", action="store_true", help="장비 점검만 실행하고 JSON 출력")
    actions.add_argument("--prepare", action="store_true", help="서비스 실행 없이 의존성까지 준비")
    actions.add_argument("--run", action="store_true", help="새 수업과 공통 피드백을 모두 검증")
    actions.add_argument("--feedback-only", action="store_true", help="등록된 채점기로 공통 피드백만 다시 검사")
    actions.add_argument("--probe-workers", type=int, choices=(1, 2, 4, 8),
                         help="등록된 채점기에서 예제 정답과 오답으로 동시 실행만 검사")
    parser.add_argument("--install-grader", action="store_true", help="승인한 시험 장비에 채점기 이미지 등록")
    args = parser.parse_args(argv)
    if args.install_grader and not args.run:
        parser.error("--install-grader는 --run과 함께 사용하세요.")
    return args


def handle(tool, home, args):
    source, edition = tool.parent, args.edition
    require(common.RELEASE == RELEASE and common.ready.PINS.get(SETUP) == SETUP_PIN,
            "배포된 Ubuntu-Lab.pyz로 실행하세요.")
    status = common.ready.check(source, edition, True)
    if args.json:
        print(json.dumps(status, ensure_ascii=False))
        return int(not status["ok"])
    print(f"1/4 · {RELEASE} · Ubuntu 장비 점검 · {common.ready.EDITIONS[edition]}")
    for row in status["checks"]:
        print(("통과" if row["ok"] else "확인 필요") + " · " + row["label"])
        if not row["ok"]:
            print("  " + row["action"])
    if not status["ok"]:
        print("확인 필요", status["failures"], "건 · 해결한 뒤 같은 명령으로 다시 점검하세요.")
        return 1
    if not any((args.run, args.feedback_only, args.prepare, args.probe_workers)):
        print("장비 점검 통과 · 준비와 채점은 실행하지 않았습니다.")
        return 0
    env = common.environment(source, home)
    require(home.is_dir() and home.resolve(strict=True) == home and home.stat().st_uid == os.geteuid()
            and not home.stat().st_mode & 0o022 and all(ch.isprintable() for ch in str(home)),
            "본인의 홈 폴더와 쓰기 권한을 확인하세요.")
    if args.probe_workers:
        return probe_workers(tool, home, edition, env, args.probe_workers)
    folder = Path(tempfile.mkdtemp(dir=home, prefix=f"autograde-{edition}-"))
    print("새 수령 폴더 ·", folder, flush=True)
    server = common.prepare(source, edition, folder, env)
    feedback = patch_feedback(tool, folder, env, edition)
    print("설치 안내 ·", server / "INSTALL.md")
    print("오프라인 설정 ·", folder / "verified-offline.env")
    if args.prepare:
        print("준비 완료 · 모의 수업과 채점은 아직 진행하지 않았습니다. GUIDE.md를 확인하세요.")
    else:
        rehearse(folder, env, edition, feedback, register=args.install_grader, feedback_only=args.feedback_only)
        if args.feedback_only:
            print("공통 피드백만 통과 · 20명 제출 시험 결과는 별도로 확인하세요.")
        else:
            print("모의 수업과 공통 피드백 시험 통과 · 기관 운영 승인 및 교내망 검수는 별도입니다.")
    return 0


def main():
    args = options(sys.argv[1:])
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__):
        raise SystemExit("python3.12 -ISB Ubuntu-Lab.pyz 로 실행하세요.")
    os.umask(0o077)
    try:
        tool = Path(sys.argv[0]).absolute()
        require(tool.resolve(strict=True) == tool, "도구와 입력 파일을 직접 복사한 폴더에서 실행하세요.")
        return handle(tool, Path.home(), args)
    except Stop as exc:
        print("확인 필요 ·", exc, file=sys.stderr)
    except KeyboardInterrupt:
        print("시험 중단 · 시험 서버의 종료와 포트 반환을 확인하세요.", file=sys.stderr)
    except (KeyError, TypeError, AttributeError, ValueError, OSError, BadZipFile, RecursionError,
            common.offline.Stop, subprocess.SubprocessError):
        print("실행 중단 · 원본 ZIP, 시험 기록, 사용자 권한과 남은 저장 공간을 확인하세요.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
