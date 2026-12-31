"""Compare the stopped installation's pending work at the two backup checks."""
import sqlite3
import time


def _grading_at_switch(root):
    # The active supervisor and writers are excluded by switch(). For plans
    # the live database may change, so omit this measurement altogether.
    try:
        with _offline_state(root) as (db, _):
            end = time.monotonic() + 5
            db.set_progress_handler(lambda: int(time.monotonic() > end), 10000)
            interrupted, waiting, running, total = db.execute("""
                SELECT count(*) FILTER (WHERE state='infra_failed'
                         AND failure_code IN ('worker_interrupted','sandbox_execution_failed')),
                       count(*) FILTER (WHERE state IN ('accepted','queued')),
                       count(*) FILTER (WHERE state='running'), count(*)
                  FROM bundle_submission_requests
                 WHERE state IN ('received','accepted','queued','running','infra_failed','assessment_failed')
            """).fetchone()
    except (OSError, sqlite3.Error, ValueError):
        raise ValueError('grading_state_unverified · 서비스와 채점 작업을 중지하고 제출 기록을 확인하세요.') from None
    return dict(interrupted=interrupted, waiting=waiting, running=running,
                other_failures=total-interrupted-waiting-running)
