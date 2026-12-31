"""Opt-in forty-student receipt reads. No grader, external address or existing class."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier, Thread
from time import monotonic
from types import SimpleNamespace
import argparse
import os
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / name) for name in ("tests/integration", "src", ".")]

from autograde.asgi_server import create_asgi_server
from autograde.platform_http import DEFAULT_MAX_CONCURRENT_REQUESTS
from scripts.maintenance import qa_run
from test_course_portal import portal, register_member, API
from test_accepted_assignment_catalog import accept
from test_codeoss_api_failure_scenarios import COURSE, bundle
from test_codeoss_receipt_lookup import FIRST_KEY, SECOND_KEY, _lookup, _records, _upload

SEATS = 40


def cohort(site, folder, notices):
    state = site[2][COURSE].state
    site[2][COURSE].notify_bundle_submission = notices.append
    body = bundle(site, folder)
    # Identical assignment, keys and bytes across students. Only the active
    # session and exact key can distinguish the right receipt and latest ID.
    seats = []
    for number in range(1, SEATS + 1):
        key = f"2026{number:04d}"
        if number > 1:
            register_member(state, key, [COURSE])
        token = accept(site, student=key)["access_token"]
        first, second = [_upload(site, token, body, k) for k in (FIRST_KEY, SECOND_KEY)]
        seats.append((token, first, second))
    assert len(notices) == len(set(notices)) == SEATS * 2
    return seats


def exercise(site, folder):
    notices = []
    seats = cohort(site, folder, notices)
    unchanged = _records(site), tuple(notices)
    state = site[2][COURSE].state
    with state._connection() as db, ThreadPoolExecutor(max_workers=SEATS) as pool:
        # Keep the single SQLite writer slot occupied. Even session activity
        # updates from the lookup path would block or fail the entire run.
        db.execute("BEGIN IMMEDIATE")
        delays = []
        for key in (FIRST_KEY, SECOND_KEY, "not-yet-committed"):
            barrier = Barrier(SEATS)

            def lookup(seat):
                token, first, second = seat
                barrier.wait(timeout=15)
                start = monotonic()
                wanted = first if key == FIRST_KEY else second if key == SECOND_KEY else None
                reply = _lookup(site, token, key, latest=second if wanted else None)
                assert (reply["submission_id"] if reply else None) == wanted
                return (monotonic() - start) * 1000

            samples = sorted(pool.map(lookup, seats))
            assert len(samples) == SEATS and db.in_transaction
            delays.append(dict(reads=SEATS, p95_ms=round(samples[37], 1), maximum_ms=round(samples[-1], 1)))
        db.rollback()
    assert unchanged == (_records(site), tuple(notices))
    return dict(students=SEATS, submissions=len(notices), notifications=len(notices),
                read_attempts=SEATS * 3, writer_reserved=True, data_unchanged=True,
                first=delays[0], latest=delays[1], unknown=delays[2])


def run(output):
    if not __debug__:
        raise RuntimeError("Assertions required")
    with qa_run.attempt(output, ROOT.parent / "output") as (work, report):
        with contextmanager(portal.__wrapped__)(work, SimpleNamespace()) as original:
            with create_asgi_server(("127.0.0.1", 0), original[1].facade, public_base_url=API,
                                    max_pending_requests=DEFAULT_MAX_CONCURRENT_REQUESTS) as api:
                thread = Thread(target=api.serve_forever, daemon=True)
                thread.start()
                try:
                    assert api.wait_started()
                    facts = exercise((original[0], api, *original[2:]), work)
                finally:
                    api.request_shutdown()
                    thread.join(5)
                    assert not thread.is_alive()
            assert api.socket.fileno() == -1
        report.update(facts, passed=True, production_approved=False, synthetic=True, real_grader=False,
                      loopback_only=True, concurrent=api.max_concurrent_requests, pending=api.max_pending_requests,
                      temporary_file_bytes=sum(p.lstat().st_size for p in work.rglob("*")
                                               if stat.S_ISREG(p.lstat().st_mode)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        run(args.output)
    except (Exception, KeyboardInterrupt) as exc:
        line = exc.__traceback__
        while line.tb_next and line.tb_next.tb_frame.f_code.co_filename == __file__:
            line = line.tb_next
        sys.exit(f"실습실 접수 조회 시험 중단 ({type(exc).__name__}, burst.py {line.tb_lineno})")
