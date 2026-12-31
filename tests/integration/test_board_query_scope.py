"""The live board should not reprocess a semester of receipts on every poll."""
from contextlib import contextmanager
from datetime import timedelta

from test_assignment_participation import COURSE, NOW, enrolled, submit
from test_course_overview_counts import classroom
from test_instructor_ux import release
from test_instructor_web import setup

__all__ = ["classroom", "setup"]


def measured_read(catalog, state, monkeypatch, **options):
    # Compare approximate SQLite VM work on the same build, independent of disk
    # speed, query plan text, and contention from other tests.
    connect = state._connection
    steps = 0

    def progress():
        nonlocal steps
        steps += 100
        return 0

    @contextmanager
    def observe():
        with connect() as db:
            db.set_progress_handler(progress, 100)
            try:
                yield db
            finally:
                db.set_progress_handler(None, 0)

    with monkeypatch.context() as m:
        m.setattr(state, "_connection", observe)
        result = catalog.course_overview(COURSE, **options)
    assert steps > 0
    return result, steps


def test_poll_work_stays_bounded_as_prior_receipts_accumulate(classroom, monkeypatch):
    catalog, state = classroom
    for index in range(10):
        release(state, assignment_id=f"prior_{index}", due_at=NOW + timedelta(minutes=10))
    release(state, assignment_id="live")
    for index in range(40):
        _, token = enrolled(state, f"member-{index}")
        submit(state, token, "live", f"current-{index}", second=58)

    def read():
        return [measured_read(catalog, state, monkeypatch, **options) for options in (
            dict(assignment_id="live", include_progress=False),
            dict(include_progress=False),
            dict(include_progress=True),
        )]

    before = read()
    # Backfill 10 closed lessons x 40 students x 25 attempts, plus 25 older
    # attempts per student for today's lesson. Higher rowids but earlier times
    # must not make an old failure replace a newer, still waiting submission.
    with state._write() as db:
        db.execute("""
            WITH RECURSIVE attempts(n) AS (
                SELECT 1 UNION ALL SELECT n+1 FROM attempts WHERE n<25
            )
            INSERT INTO bundle_submission_requests (
                submission_id, student_id, session_id, assignment_id, endpoint,
                idempotency_key, request_hash, source_digest, source_size_bytes,
                state, received_at, updated_at
            )
            SELECT r.submission_id || '-' || a.assignment_id || '-' || n,
                   r.student_id, r.session_id, a.assignment_id, r.endpoint,
                   r.idempotency_key || '-' || n, r.request_hash, r.source_digest,
                   r.source_size_bytes, 'infra_failed',
                   strftime('%Y-%m-%dT%H:%M:', r.received_at) || printf('%02d.000000Z', n),
                   r.updated_at
            FROM bundle_submission_requests r CROSS JOIN bundle_assignment_releases a
            CROSS JOIN attempts WHERE r.assignment_id='live' AND a.course_key=:course
        """, {"course": COURSE})
        assert db.execute("SELECT changes()").fetchone()[0] == 11_000

    for (initial, baseline), (result, steps) in zip(before, read(), strict=True):
        row, = result["items"]
        assert row["assignment_id"] == "live" and row["submitted_students"] == 40
        assert row["waiting"] == 40 and row["errors"] == 0
        assert initial["items"][0]["resubmitted_students"] == 0
        assert result == {**initial, "items": [dict(initial["items"][0], resubmitted_students=40)]}
        assert steps <= 2 * baseline, (steps, baseline)
