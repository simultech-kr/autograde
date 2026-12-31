"""Read-only local AMD64 trial progress. No installation, start, restart or cleanup."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_classwork_x86 as control
from check_field_trial import _private_module
from scripts.qa_files import _cli_path, _require

previous = _private_module("history_progress")
previous.STEPS = dict(previous.STEPS, **{
    "HTTPS classroom · admin settings switched scoped Next.js results on, off and on with navigation verified":
        "관리자 설정 전환과 Next.js 결과 메뉴 확인",
    "diagnostic upgrade UPD-BACKUP-STALE unknown": "갱신 전 이전 백업 거부",
    "field verified after_recovery": "갱신 중단 후 기존 프로그램 복구 확인",
    "upgrade plan checked, replacing application": "기존 판에서 보호판으로 교체",
    "upgrade verified": "보호판 전환과 설정·수업 파일 대조",
    "Stale backup refused on changed report with unchanged receipt count": "보고서만 변경된 백업으로 복귀 거부",
    "field verified rollback_recovered": "복귀 중단 후 보호판 복구 확인",
    "rollback plan checked, replacing application": "직전 프로그램으로 복귀",
    "rollback verified": "복귀 후 설정과 수업 파일 대조",
    "field verified rolled_back": "직전 판 식별",
    "Replacement waiting, setup and startup refused": "새 설치의 복원 대기와 기동 차단 확인",
    "Restored new installation, offline counts matched": "새 설치에 복원 완료",
    "field verified restored": "복원한 서버의 파일과 접속 확인",
    "field verified stopped_files": "중지 상태에서 설치 파일 대조",
})

# This exact trace is from the pinned AMD64 checker, before the first upgrade.
# Its two infra_failed codes share one raise site. Do not guess which one fired.
_observe = previous.observations
_SUBMISSION_STOP = (
    b"AG-ERROR RuntimeError\n"
    b"AG-TRACE seat_update_guest.py 284 <module>\n"
    b"AG-TRACE seat_update_guest.py 237 exercise\n"
    b"AG-TRACE seat_lesson.py 641 exercise\n"
    b"AG-TRACE seat_lesson.py 594 _run_classroom\n"
    b"AG-TRACE seat_lesson.py 276 before\n"
    b"AG-TRACE seat_lesson.py 190 _submissions\n"
    b"AG-TRACE demo_python_class.py 365 submit\n"
    b"AG-TRACE demo_python_class.py 378 submit_bundle\n"
)


def observations(data, edition):
    result = _observe(data, edition)
    if (control.trial.amd.CHECKER == "136a60cd5c5bde4b1d9d2a100276ca62b9d6d3070709e4791d94718627dae409"
            and b"\n" + _SUBMISSION_STOP in b"\n" + data.replace(b"\r\n", b"\n")):
        result["phase"] = "이전 판에서 제출 접수 후 채점 중단"
        result["diagnostics"].append("submission.infra_failed")
    return result


previous.observations = observations


def status(media):
    runner = control.trial.amd64()
    output = control.OUTPUT
    names = previous._folder(output) if os.path.lexists(output) else set()
    _require(names in (set(), {"standard"}, set(previous.EDITIONS)), control.ERROR)
    work = HERE.parents[2] / "build/fresh80-amd/builder3"
    rows = {ed: (previous._edition(runner, media, output / ed, ed, work) if ed in names else {"state": "waiting"})
            for ed in previous.EDITIONS}
    verified = all(row["state"] == "record" for row in rows.values())
    if verified:
        control.check(media, output, verify=True)
    return dict(release=control.trial.RELEASE, previous=control.trial.PREVIOUS, editions=rows,
                both_verified=verified, physical_server=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--json", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    evidence = status(args.media)
    if args.json:
        print(json.dumps(evidence, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        previous.describe(evidence)
        if any("submission.infra_failed" in row.get("diagnostics", [])
               for row in evidence["editions"].values()):
            print("  갱신 전 모의 채점이 중단됐습니다. 작업자 중단과 격리 실행 실패를 이 기록만으로 구별할 수 없습니다.")
