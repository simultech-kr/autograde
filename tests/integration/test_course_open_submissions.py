"""The next action on a course overview must reflect its entire open catalog."""

import sqlite3
from contextlib import contextmanager
from datetime import timedelta

import pytest
from test_assignment_participation import COURSE, NOW, enrolled, submit
from test_instructor_ux import release
from test_instructor_web import setup  # noqa: F401

from autograde import instructor_assignment_catalog, python_practice_store
from autograde.platform_state import utc_iso

AS_OF = NOW + timedelta(minutes=30)
OTHER = "come3105"


@pytest.fixture
def room(setup, monkeypatch):  # noqa: F811 - pytest resolves the imported fixture by name
    browser, state, courses, _, admin = setup
    monkeypatch.setattr(
        instructor_assignment_catalog, "utc_iso", lambda: utc_iso(AS_OF)
    )
    return browser.web.catalog, state, courses, admin


def overview(catalog, *, page=1):
    return catalog.list(COURSE, visibility="open", include_progress=True, page=page)


@pytest.mark.parametrize(
    "args",
    [
        {"visibility": "open"},
        {"visibility": "open", "include_progress": "true"},
        {"visibility": "open", "include_progress": True, "search": "CLI"},
        {"visibility": "open", "include_progress": True, "assignment_id": "one"},
        {"visibility": "closed", "include_progress": True},
        {"include_progress": True},
    ],
)
def test_progress_only_for_an_explicit_whole_open_catalog(room, args):
    catalog, state, *_ = room
    release(state, assignment_id="one")
    assert "progress" not in catalog.list(COURSE, **args)


def test_empty_and_ineligible_releases_never_suggest_a_first_submission(room):
    catalog, state, _, admin = room
    expected = {
        "received": 0,
        "assignment_id": None,
        "title": None,
        "title_context": None,
        "due_at": None,
    }
    assert overview(catalog)["progress"] == expected
    _, token = enrolled(state, "001")
    _, other_token = enrolled(state, "001", OTHER)
    release(state, course=OTHER, assignment_id="foreign")
    submit(state, other_token, "foreign", "other_section", course=OTHER)
    release(state, assignment_id="closed", due_at=AS_OF)
    submit(state, token, "closed", "before_close")
    release(state, assignment_id="future", opens_at=AS_OF + timedelta(seconds=1))
    for name, flag in (("paused", "active"), ("hidden", "ready")):
        release(state, assignment_id=name)
        submit(state, token, name, name)
        state.set_bundle_assignment_availability(
            name, course_key=COURSE, **{flag: False}
        )
    admin.create_draft(COURSE, title="Not published")
    page = overview(catalog)
    assert page["count"] == 0 and not page["items"]
    assert page["progress"] == expected


def test_practice_save_download_and_instructor_preview_are_not_receipts(room):
    catalog, state, _, admin = room
    student, token = enrolled(state, "001")
    release(state, assignment_id="practice", environment_package="python-3.12")
    state.record_bundle_download(
        download_id="only-a-download",
        access_token_hash=token,
        course_key=COURSE,
        assignment_id="practice",
        at=NOW + timedelta(minutes=2),
    )
    with state._write() as db:
        python_practice_store.save(
            db, COURSE, student.id, "practice", "a" * 64, "none", b"print('private')"
        )
    draft = admin.create_draft(COURSE, title="Not published")
    job = admin.queue_check(COURSE, draft["draft_id"], draft["revision"], True)
    # A validation job's temporary release is not a published CLI exercise,
    # even if marked ready while the instructor previews it.
    release(state, assignment_id="preview", due_at=AS_OF + timedelta(minutes=1))
    with state._write() as db:
        db.execute(
            "UPDATE instructor_assignment_jobs SET assignment_id=? WHERE job_id=?",
            ("preview", job["job_id"]),
        )
    submit(state, token, "preview", "teacher_preview")
    page = overview(catalog)
    assert page["count"] == 1
    assert page["progress"] == {
        "received": 0,
        "assignment_id": "practice",
        "title": "CLI <Lab>",
        "title_context": "",
        "due_at": None,
    }


def test_progress_uses_active_student_release_pairs_and_latest_receipt_order(room):
    catalog, state, courses, _ = room
    release(state, assignment_id="alpha", due_at=AS_OF + timedelta(days=1))
    release(state, assignment_id="beta")
    _, first = enrolled(state, "001")
    _, second = enrolled(state, "002")
    withdrawn, former = enrolled(state, "003")
    disabled, blocked = enrolled(state, "004")
    initial = submit(state, first, "alpha", "first")
    for phase in ("queued", "running"):
        state.transition_bundle_submission(initial.submission_id, phase, at=AS_OF)
    state.record_bundle_graded_result(
        initial.submission_id, result_id="published", score=10, max_score=10, at=AS_OF
    )
    state.publish_bundle_result(initial.submission_id, at=AS_OF)
    submit(state, second, "alpha", "second", second=1)
    submit(state, first, "beta", "new_assignment", second=1)
    assert overview(catalog)["progress"]["assignment_id"] == "beta"
    # A later row breaks a timestamp tie. A late import with earlier received_at
    # cannot supersede that choice, even though its SQLite rowid is higher.
    submit(state, first, "alpha", "resubmission", second=1)
    submit(state, first, "beta", "backdated", second=0)
    submit(state, former, "beta", "withdrawn", second=2)
    submit(state, blocked, "beta", "disabled", second=3)
    state.upsert_enrollment(student_id=withdrawn.id, course_key=COURSE, active=False)
    state.set_student_active(disabled.id, False)
    progress = overview(catalog)["progress"]
    expected = next(
        item for item in courses.management_overview() if item["course_key"] == COURSE
    )
    assert progress["received"] == expected["submitted"] == 3
    assert progress["assignment_id"] == "alpha"


def test_focus_uses_all_pages_and_matches_same_title_context(room):
    catalog, state, *_ = room
    deadline = AS_OF + timedelta(days=1)
    for index in range(22):
        due = deadline + timedelta(seconds=index) if index < 2 else None
        release(
            state,
            assignment_id=f"task_{index:02d}",
            due_at=due,
            at=NOW + timedelta(seconds=index),
        )
    assert overview(catalog)["progress"]["assignment_id"] == "task_00"
    _, token = enrolled(state, "001")
    submit(state, token, "task_21", "page_one")
    submit(state, token, "task_01", "page_two", second=5)
    first, second = overview(catalog), overview(catalog, page=2)
    assert (first["count"], first["pages"], len(first["items"])) == (22, 2, 20)
    assert "task_01" not in {item["assignment_id"] for item in first["items"]}
    target = next(o for o in second["items"] if o["assignment_id"] == "task_01")
    assert target["due_at"] == utc_iso(deadline + timedelta(seconds=1))
    assert target["title_context"].startswith("과제 02 · 마감 ")
    assert "task_01" not in target["title_context"]
    assert (
        first["progress"]
        == second["progress"]
        == {
            "received": 2,
            **{
                k: target[k]
                for k in ("assignment_id", "title", "title_context", "due_at")
            },
        }
    )


def test_two_bounded_reads_share_a_snapshot_and_never_read_scratch_or_source(
    room, monkeypatch
):
    catalog, state, *_ = room
    _, token = enrolled(state, "001")
    release(state, assignment_id="target")
    statements = []
    connect = state._connection
    progress = catalog._open_progress

    @contextmanager
    def observe():
        with connect() as db:
            db.set_trace_callback(statements.append)

            def authorize(action, table, column, *_):
                if action == sqlite3.SQLITE_READ and (
                    table == "python_practice_drafts"
                    or (
                        table == "bundle_submission_requests"
                        and column.startswith("source")
                    )
                ):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK

            db.set_authorizer(authorize)
            yield db

    def receive_between_reads(db, params):
        data = progress(db, params)
        # The writer commits while the first reader's WAL transaction remains open.
        with monkeypatch.context() as m:
            m.setattr(state, "_connection", connect)
            submit(state, token, "target", "arrived_during_read")
        return data

    with monkeypatch.context() as m:
        m.setattr(state, "_connection", observe)
        m.setattr(catalog, "_open_progress", receive_between_reads)
        page = overview(catalog)
    assert (
        len(
            [s for s in statements if s.lstrip().upper().startswith(("SELECT", "WITH"))]
        )
        == 2
    )
    assert page["progress"]["received"] == page["items"][0]["submission_count"] == 0
    after = overview(catalog)
    assert after["progress"]["received"] == after["items"][0]["submission_count"] == 1
