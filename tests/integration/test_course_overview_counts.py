"""Project the latest formal receipt onto a section or a single lesson."""
from contextlib import contextmanager
from datetime import timedelta
import sqlite3

import pytest

from autograde import instructor_assignment_catalog
from autograde.platform_state import utc_iso
from test_assignment_participation import COURSE, NOW, enrolled, submit
from test_instructor_ux import release
from test_instructor_web import setup
from test_submission_timeline import grade

__all__ = ["setup"]
CHECK = NOW + timedelta(minutes=30)


@pytest.fixture
def classroom(setup, monkeypatch):
    browser, state, *_ = setup
    monkeypatch.setattr(instructor_assignment_catalog, "utc_iso", lambda: utc_iso(CHECK))
    return browser.web.catalog, state


def assert_counts(row, *, submitted, resubmitted=0, published=0, waiting=0, errors=0):
    assert row["submitted_students"] == submitted == published + waiting + errors
    assert row["resubmitted_students"] == resubmitted <= submitted
    assert row["published_students"] == published
    assert row["waiting"] == waiting
    assert row["errors"] == errors


def test_publication_tracks_latest_not_previous_best_or_transport_retry(classroom):
    catalog, state = classroom
    release(state, assignment_id="addition", at=NOW)
    _, token = enrolled(state, "student-a")
    enrolled(state, "student-b")

    def compare(**counts):
        full = catalog.course_overview(COURSE, include_progress=True)
        focused = catalog.course_overview(COURSE, include_progress=False, assignment_id="addition")
        assert focused["items"] == full["items"]
        assert "progress" not in focused
        assert full["progress"]["received"] == counts["submitted"]
        row, = focused["items"]
        assert row["enrolled"] == 2 and row["accepted_students"] == 0
        assert_counts(row, **counts)

    compare(submitted=0)
    first = submit(state, token, "addition", "z_first")
    # A transport retry with the same idempotency key must not count twice.
    assert submit(state, token, "addition", "z_first").submission_id == first.submission_id
    compare(submitted=1, waiting=1)
    grade(state, first.submission_id, 10, at=first.received_at)
    compare(submitted=1, published=1)

    # All three requests share a timestamp and sort in reverse lexical order.
    second = submit(state, token, "addition", "m_second")
    assert second.received_at == first.received_at
    compare(submitted=1, resubmitted=1, waiting=1)
    grade(state, second.submission_id, 6, publish=False, at=second.received_at)
    compare(submitted=1, resubmitted=1, waiting=1)
    state.publish_bundle_result(second.submission_id, at=second.received_at)
    compare(submitted=1, resubmitted=1, published=1)
    last = submit(state, token, "addition", "a_third")
    assert last.received_at == first.received_at
    compare(submitted=1, resubmitted=1, waiting=1)
    grade(state, last.submission_id, 0, at=last.received_at)
    best = state.get_bundle_previous_best(last.submission_id, at=CHECK)
    assert best["submission_id"] == first.submission_id and best["score"] == 10
    # A published zero and an absent receipt are distinct. Three attempts are
    # still one student, and web-like submissions need no IDE acceptance.
    compare(submitted=1, resubmitted=1, published=1)


def test_latest_error_and_late_publication_are_scoped_to_current_roster(classroom):
    catalog, state = classroom
    release(state, assignment_id="lab")
    release(state, assignment_id="other")
    people = [enrolled(state, "private-" + name) for name in ("one", "two", "three", "four")]
    old = submit(state, people[0][1], "lab", "pending")
    grade(state, old.submission_id, 9, publish=False, at=old.received_at)
    current = submit(state, people[0][1], "lab", "failed", second=1)
    state.transition_bundle_submission(current.submission_id, "queued", at=current.received_at)
    state.transition_bundle_submission(current.submission_id, "infra_failed", at=current.received_at,
                                       failure_code="worker_interrupted", failure_message="private-failure")
    state.publish_bundle_result(old.submission_id, at=CHECK)
    for i, (_, token) in enumerate(people[1:]):
        for seq in range(2):
            sent = submit(state, token, "lab", f"lab{i}_{seq}", second=seq)
            grade(state, sent.submission_id, 8, at=sent.received_at)
    submit(state, people[1][1], "other", "one_attempt")
    state.set_student_active(people[2][0].id, False)
    state.upsert_enrollment(student_id=people[3][0].id, course_key=COURSE, active=False)

    snapshot = catalog.course_overview(COURSE, include_progress=True)
    by_id = {row["assignment_id"]: row for row in snapshot["items"]}
    assert all(row["enrolled"] == 2 for row in by_id.values())
    assert_counts(by_id["lab"], submitted=2, resubmitted=2, published=1, errors=1)
    assert_counts(by_id["other"], submitted=1, waiting=1)
    assert snapshot["progress"]["received"] == 3
    assert all(value not in str(snapshot) for value in ("private-", current.submission_id, "receipt-"))


def test_exact_focus_before_limit_keeps_title_context_and_one_read(classroom, monkeypatch):
    catalog, state = classroom
    for index in range(7):
        release(state, assignment_id=f"lab{index}", due_at=NOW + timedelta(days=index + 1))
    _, token = enrolled(state, "member")
    first = submit(state, token, "lab6", "first")
    grade(state, first.submission_id, 7, at=first.received_at)
    submit(state, token, "lab6", "next", second=1)
    default = catalog.course_overview(COURSE, include_progress=False)
    assert default["count"] == 7 and len(default["items"]) == 5
    assert all(row["submitted_students"] == 0 for row in default["items"])
    title = catalog.list(COURSE, assignment_id="lab6")["items"][0]["title_context"]
    connect = state._connection
    sql = []

    @contextmanager
    def observe():
        with connect() as db:
            db.set_trace_callback(sql.append)

            def allowed(action, table, column, *_):
                if action == sqlite3.SQLITE_READ and (
                    table in {"bundle_submission_results", "bundle_submission_receipts"}
                    or (table == "bundle_submission_requests" and
                        column not in {"student_id", "assignment_id", "received_at", "state", "ROWID"})
                    or (table == "platform_students" and column not in {"id", "active"})
                ):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            db.set_authorizer(allowed)
            yield db

    monkeypatch.setattr(state, "_connection", observe)
    data = catalog.course_overview(COURSE, include_progress=False, assignment_id="lab6")
    assert len([q for q in sql if q.lstrip().upper().startswith(("SELECT", "WITH"))]) == 1
    assert data["count"] == 1 and "progress" not in data
    selected, = data["items"]
    assert selected["assignment_id"] == "lab6" and selected["total"] == 1
    assert selected["title_context"] == title and title
    assert_counts(selected, submitted=1, resubmitted=1, waiting=1)


def test_unavailable_focus_never_falls_back_to_another_assignment(classroom):
    catalog, state = classroom
    release(state, assignment_id="live")
    release(state, assignment_id="foreign", course="come3105")
    release(state, assignment_id="closed", due_at=CHECK)
    release(state, assignment_id="future", opens_at=CHECK + timedelta(seconds=1))
    release(state, assignment_id="hidden")
    release(state, assignment_id="inactive")
    state.set_bundle_assignment_availability("hidden", course_key=COURSE, ready=False)
    state.set_bundle_assignment_availability("inactive", course_key=COURSE, active=False)
    for key in ("foreign", "closed", "future", "hidden", "inactive", "missing", "LIVE", "", "%"):
        assert catalog.course_overview(COURSE, include_progress=False, assignment_id=key) == {
            "count": 0, "items": [], "generated_at": utc_iso(CHECK)}
    with pytest.raises(ValueError):
        catalog.course_overview(COURSE, include_progress=True, assignment_id="live")
    with pytest.raises(ValueError):
        catalog.course_overview(COURSE, include_progress=False, assignment_id=["live"])
