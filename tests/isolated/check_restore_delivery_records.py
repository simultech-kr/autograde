"""Replay the classroom replacement checks without starting an installer, browser or VM."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(HERE.parents[1])]
import check_board_restore as vm
from check_guided_records import finished, match
from scripts import ubuntu_board_restore as page
from scripts.maintenance import qa_run, stable_run
from scripts.qa_files import _cli_path, _read, _require

MODULES = ["board_restore_lesson", "restore_setup_bundle", "board_restore_setup", "board_restore_page",
           "board_restore_records", "publication_move", "publication_operations", "transfer_review",
           "transfer_content", "transfer_publications", "transfer_check", "transfer_review_vm", "stable_run"]
WIDTHS = [320, 375, 768, 1024, 1366]
THEMES = ["light", "dark"]
ERROR = "수업 서버 교체 판과 양쪽 시험 기록, 점검표와 복원 도구를 확인하세요."


def unit_summary(count):
    _require(type(count) is int and count >= 450, ERROR)
    return dict(passed=True, production_approved=False, tests=count, modules=MODULES, failed=0, skipped=0, errors=0)


def units(media, output):
    with stable_run.attempt(output, media) as (temp, proof):
        proof.update(unit_summary(qa_run.run_tests(HERE.parents[1], media, temp, MODULES)))
    match(finished(output), proof, "tests")
    print("Regression checks:", proof["tests"])


def verify(media, records):
    _require(records.resolve(strict=True) == records and media.resolve(strict=True) == media, ERROR)
    document = page.render(media)
    digest = sha256(document).hexdigest()
    _require(page.publish(media, media / f"Autograde-Ubuntu-Restore-{vm.BOARD}.html", verify=True) == digest
             and _read(records / "restore.html", len(document)) == document, ERROR)
    servers = records / "servers"
    vm.run(media, servers, check=True)
    pins = {ed: finished(servers / ed / "trial")["reports"] for ed in vm.EDITIONS}
    match(finished(records / "browser"), dict(
        passed=True, production_approved=False, release=vm.BOARD, synthetic=True, external_requests=0,
        page_sha256=digest, widths=WIDTHS, themes=THEMES, print_mocked=True, rejected=136,
        editions=list(vm.EDITIONS), views=len(WIDTHS)*len(THEMES)*len(vm.EDITIONS), report_pins=pins), "browser")
    tests = finished(records / "tests")
    match(tests, unit_summary(tests.get("tests")), "tests")
    print(vm.BOARD, "· standard + Google · offline checks OK · regression tests", tests["tests"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify", type=_cli_path)
    group.add_argument("--test-output", type=_cli_path)
    args = parser.parse_args()
    if args.verify:
        verify(args.media, args.verify)
    else:
        units(args.media, args.test_output)
