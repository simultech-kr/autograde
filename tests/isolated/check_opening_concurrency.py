"""Compare two confirmations for one section, without an HTTP server or real enrollments."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from statistics import median
import sys
from threading import Barrier
from time import monotonic

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "tests/integration")]

from autograde.student_registration import StudentRegistration
from scripts.maintenance.qa_run import attempt
from scripts.qa_files import _cli_path
from test_course_opening import review, start
from test_instructor_web import Browser, setup
from test_preparation_roster_web import create


def check(root, count):
    browser, state, courses, *_ = setup.__wrapped__(root)
    base, key = create(browser)
    members = StudentRegistration(state)

    def csv(first):
        return ("student_key\n" + "\n".join(str(i) for i in range(first, first + count)) + "\n").encode()

    members.upload_eligibility(key, csv(2027000001))
    timings = []
    for _ in range(5):
        t = monotonic()
        page, receipt = review(browser, base)
        timings.append(round(1000 * (monotonic() - t), 2))
        assert f"등록 {count}명" in page and "2027000001" not in page
    change = members.preview_eligibility(key, csv(2027000002), "replace", actor="synthetic")
    members.apply_eligibility(key, change["change_id"], actor="synthetic")
    assert start(browser, base, receipt).status == 409
    before = courses.get_course(key)
    assert before["status"] == "preparation"

    # Both sessions must pass the initial check before either writes.
    sync = Barrier(2, timeout=10)
    courses.before_activate = lambda _: sync.wait()
    clients = [(b, review(b, base)[1]) for b in (browser, Browser(browser.web))]

    def begin(pair):
        b, token = pair
        return start(b, base, token).status

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = sorted(executor.map(begin, clients))
    current = courses.get_course(key)
    assert results == [303, 409] and current["status"] == "active"
    assert current["revision"] == before["revision"] + 1
    assert len(members.eligibility(key)) == count
    return dict(synthetic_roster=count, settings_requests=len(timings), local_controller_ms=timings,
                median_ms=median(timings), stale_status=409, concurrent_confirmations=results,
                active=True, revisions_added=1)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path, help="New result folder under build")
    dest = _cli_path(parser.parse_args().output)
    if (not __debug__ or os.name != "posix" or os.geteuid() == 0
            or not dest.is_relative_to(ROOT / "build") or dest == ROOT / "build"):
        parser.error("일반 사용자로 실행하고 build 아래에 새 결과 폴더를 지정하세요.")
    os.umask(0o077)
    with attempt(dest, ROOT / "src") as (scratch, report):
        runs = [check(scratch / str(n), n) for n in (40, 10_000)]
        report.update(passed=True, production_approved=False, synthetic=True, runs=runs,
                      temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*")
                                               if p.is_file() and not p.is_symlink()))
    print("PASS · 40 and 10,000 entries, one revision per section")
