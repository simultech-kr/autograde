"""Exercise the instructor's bulk check gate with real SQLite transactions and no runner."""
from concurrent.futures import ThreadPoolExecutor
import json
import re
import sqlite3
from threading import Barrier

import pytest

from autograde import assignment_admin as service, python_semester as semester
from autograde.course_admin import CourseAdminService
from autograde.platform_state import PlatformConflict
from test_python_semester_admin import COURSE, IMAGE, KEY, OTHER, PAIR, WEEK, admin, counts  # noqa: F401


def stage(admin, names=PAIR, *, course=COURSE, key=KEY, scheduled=False):
    dates = semester.weekly_plan(names, *WEEK) if scheduled else None
    token = semester.create(admin, course, key, names, schedule=dates)
    records = semester.receipt(admin, course, token)
    return {name: row["draft_id"] for name, row in zip(sorted(names), records, strict=True)}


def review(admin, course=COURSE):
    options = semester.validation_options(admin, course)
    assert len({o["name"] for o in options}) == len({o["draft_id"] for o in options}) == len(options)
    assert all(re.fullmatch("[a-f0-9]{64}", o["token"]) for o in options)
    return {o["name"]: o["token"] for o in options}


def enqueue(admin, selection, course=COURSE):
    return semester.queue_validations(admin, course, selection, confirmed=True)


def jobs(admin):
    with admin.state._connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM instructor_assignment_jobs ORDER BY rowid")]


def test_review_and_queue_all_ten_private_lessons_never_publish_or_touch_other_sections(admin):
    pair = stage(admin, scheduled=True)
    others = stage(admin, [k for k in semester.STEPS if k not in PAIR], key=KEY + "-rest")
    stage(admin, course=OTHER)
    before = counts(admin)
    options = semester.validation_options(admin, COURSE)
    assert {row["name"]: row["draft_id"] for row in options} == pair | others
    selected = review(admin)
    assert counts(admin) == before and len(set(selected.values())) == 10
    assert enqueue(admin, selected) == 10
    actual = jobs(admin)
    assert len(actual) == 10 and {j["draft_id"] for j in actual} == set((pair | others).values())
    assert all((j["course_key"], j["revision"], j["status"]) == (COURSE, 1, "queued") for j in actual)
    assert not review(admin) and set(review(admin, OTHER)) == set(PAIR)
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases").fetchone()
        assert not db.execute("SELECT 1 FROM instructor_assignment_drafts WHERE published_assignment_id IS NOT NULL").fetchone()
        audit = list(db.execute("SELECT draft_id FROM instructor_assignment_events WHERE action='check_queued'"))
        assert sorted(r[0] for r in audit) == sorted(j["draft_id"] for j in actual)
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert jobs(admin) == actual


def test_explicit_approval_and_strict_selection_before_any_queue_mutation(admin):
    stage(admin)
    valid = review(admin)
    before = counts(admin)
    with pytest.raises(ValueError):
        semester.queue_validations(admin, COURSE, valid)
    for flag in (1, "yes", None, False):
        with pytest.raises(ValueError):
            semester.queue_validations(admin, COURSE, valid, confirmed=flag)
    for selection in (None, [], {}, list(valid.items()), {"unknown": "a" * 64},
                      {PAIR[0]: ""}, {PAIR[0]: "x" * 64}, {PAIR[0]: None}, {PAIR[0]: "a" * 63}):
        with pytest.raises(ValueError):
            enqueue(admin, selection)
    assert counts(admin) == before


def test_selection_is_bound_to_its_course_lesson_and_exact_instance(admin):
    initial = stage(admin)
    stage(admin, course=OTHER)
    selected = review(admin)
    swapped = dict(zip(PAIR, [selected[PAIR[1]], selected[PAIR[0]]], strict=True))
    for course, attempt in ((OTHER, selected), (COURSE, swapped), (COURSE, selected | {PAIR[1]: "f" * 64})):
        with pytest.raises(PlatformConflict):
            enqueue(admin, attempt, course)
    admin.delete_draft(COURSE, initial[PAIR[1]], 1)
    replacement = stage(admin, [PAIR[1]], key=KEY + "-new")
    assert replacement[PAIR[1]] != initial[PAIR[1]]
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert not jobs(admin)
    assert enqueue(admin, review(admin)) == 2


@pytest.mark.parametrize("change", [
    "saved-and-reverted", "upload-identical", "starter", "solution", "negative", "metadata", "missing",
    "test-hint", "document", "damaged-json",
])
def test_changed_or_tampered_lesson_is_never_bulk_approved_even_if_the_other_is_valid(admin, change):
    drafts = stage(admin)
    selected = review(admin)
    altered = drafts[PAIR[1]]
    if change == "saved-and-reverted":
        original = admin.get_draft(COURSE, altered)
        admin.update_draft(COURSE, altered, 1, title="다른 제목")
        admin.update_draft(COURSE, altered, 2, title=original["title"])
    elif change == "upload-identical":
        with admin.state._connection() as db:
            content = db.execute("SELECT archive FROM instructor_assignment_uploads "
                                 "WHERE draft_id=? AND role='negative'", (altered,)).fetchone()[0]
        admin.upload_zip(COURSE, altered, 1, "negative", content)
    else:
        # Simulate damaged storage or migration, including a valid new checksum for a different file.
        with admin.state._write() as db:
            if change == "missing":
                db.execute("DELETE FROM instructor_assignment_uploads WHERE draft_id=? AND role='starter'", (altered,))
            elif change in ("metadata", "damaged-json"):
                db.execute("UPDATE instructor_assignment_uploads SET metadata_json=? "
                           "WHERE draft_id=? AND role='solution'", ("{" if change == "damaged-json" else "{}", altered))
            elif change in ("test-hint", "document"):
                path = "$.tests[3].hint" if change == "test-hint" else "$.description"
                db.execute("UPDATE instructor_assignment_drafts SET document_json=json_set(document_json,?,?) "
                           "WHERE draft_id=?", (path, "강의 중 수정한 내용", altered))
            else:
                data = service._archive_files({"main.py": b"print('changed')\n"})
                meta = service._upload_metadata(change, data, "python")
                db.execute("UPDATE instructor_assignment_uploads SET archive=?,metadata_json=? "
                           "WHERE draft_id=? AND role=?", (data, json.dumps(meta), altered, change))
    assert set(review(admin)) == {PAIR[0]}
    before = counts(admin)
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert counts(admin) == before and not jobs(admin)
    assert enqueue(admin, {PAIR[0]: selected[PAIR[0]]}) == 1


def test_expiry_is_rechecked_when_the_instructor_submits_a_previous_review(admin, monkeypatch):
    stage(admin, scheduled=True)
    selected = review(admin)
    clock = semester.utc_iso
    monkeypatch.setattr(semester, "utc_iso", lambda value=None: clock(value or "2032-02-27T14:59:00Z"))
    assert set(review(admin)) == {PAIR[1]}
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert not jobs(admin)


def test_failed_review_never_requeues_edited_or_stale_rows_on_retry(admin):
    names = ("01-studio", "02-signal", "03-route")
    ids = stage(admin, names)
    old = review(admin)
    # Another instructor edits one entry and starts a single check on the other.
    admin.update_draft(COURSE, ids[names[1]], 1, title="수정한 반복문 실습")
    check = admin.queue_check(COURSE, ids[names[2]], 1, trusted_code_confirmed=True)
    assert set(review(admin)) == {names[0]}
    before = counts(admin)
    with pytest.raises(PlatformConflict):
        enqueue(admin, old)
    assert counts(admin) == before and [j["job_id"] for j in jobs(admin)] == [check["job_id"]]
    # Even when that individual job fails, its original checkbox no longer authorizes a retry.
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET status='failed' WHERE job_id=?", (check["job_id"],))
    with pytest.raises(PlatformConflict):
        enqueue(admin, {key: old[key] for key in (names[0], names[2])})
    assert counts(admin) == before and set(review(admin)) == {names[0], names[2]}
    assert enqueue(admin, {names[0]: old[names[0]]}) == 1
    assert [(j["draft_id"], j["status"]) for j in jobs(admin)] == [
        (ids[names[2]], "failed"), (ids[names[0]], "queued")]


def test_manual_and_published_materials_do_not_enter_the_private_batch(admin):
    first = admin.create_python_workshop(COURSE, creation_key=KEY + "-manual", preset="python-02-signal")
    assert first["revision"] == 1 and not review(admin)
    drafts = stage(admin, ["09-undo", "10-summary"])
    candidate = review(admin)
    draft_id = drafts["09-undo"]
    released = synthetic_release(admin, draft_id, ready=True)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (released.assignment_id, draft_id))
    admin.copy_release(COURSE, released.assignment_id)
    assert set(review(admin)) == {"10-summary"}
    with pytest.raises(PlatformConflict):
        enqueue(admin, candidate)
    assert not jobs(admin)


def synthetic_release(admin, draft_id, *, ready=False):
    draft = admin.get_draft(COURSE, draft_id)
    return admin.state.register_bundle_assignment_release(
        assignment_id="basn_instructor_fixture", course_key=COURSE, assignment_key=draft_id, release_id="v1",
        title=draft["title"], runner_image=IMAGE, rubric_version="v1", max_score=100,
        result_policy="immediate", ready=ready, starter_path="/not-read", starter_digest="a" * 64,
        starter_size_bytes=10, assessment_path="/not-read", assessment_digest="b" * 64)


@pytest.mark.parametrize("retry_state", ["failed", "interrupted"])
def test_running_success_and_failure_require_different_follow_up_actions(admin, retry_state):
    ids = stage(admin)
    reviewed = review(admin)
    assert enqueue(admin, reviewed) == 2
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET status='running'")
    assert not review(admin)
    validated = synthetic_release(admin, ids[PAIR[0]])
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET status='succeeded',assignment_id=? WHERE draft_id=?",
                   (validated.assignment_id, ids[PAIR[0]]))
        db.execute("UPDATE instructor_assignment_jobs SET status=? WHERE draft_id=?", (retry_state, ids[PAIR[1]]))
    retry = review(admin)
    assert set(retry) == {PAIR[1]} and retry[PAIR[1]] != reviewed[PAIR[1]]
    with pytest.raises(PlatformConflict):
        enqueue(admin, {PAIR[1]: reviewed[PAIR[1]]})
    assert enqueue(admin, retry) == 1
    assert [j["status"] for j in jobs(admin)].count("queued") == 1
    assert not admin.state.get_bundle_assignment(validated.assignment_id).ready


def test_changed_runner_image_reopens_old_success_but_invalidates_previous_confirmation(admin, monkeypatch):
    ids = stage(admin)
    old_review = review(admin)
    assert enqueue(admin, {PAIR[0]: old_review[PAIR[0]]}) == 1
    validated = synthetic_release(admin, ids[PAIR[0]])
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_jobs SET status='succeeded',assignment_id=? WHERE draft_id=?",
                   (validated.assignment_id, ids[PAIR[0]]))
    assert set(review(admin)) == {PAIR[1]}
    monkeypatch.setattr(admin, "runner_image", "registry.example.edu/grading@sha256:" + "c" * 64)
    fresh = review(admin)
    assert set(fresh) == set(PAIR) and all(fresh[name] != old_review[name] for name in PAIR)
    with pytest.raises(PlatformConflict):
        enqueue(admin, {PAIR[1]: old_review[PAIR[1]]})
    assert enqueue(admin, fresh) == 2
    assert [j["status"] for j in jobs(admin)] == ["succeeded", "queued", "queued"]


def test_global_queue_limit_does_not_partially_approve_a_section(admin):
    stage(admin)
    stage(admin, list(semester.STEPS)[:service.MAX_QUEUED - 1], course=OTHER)
    assert enqueue(admin, review(admin, OTHER), OTHER) == service.MAX_QUEUED - 1
    selected = review(admin)
    before = counts(admin)
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert counts(admin) == before
    assert enqueue(admin, {PAIR[0]: selected[PAIR[0]]}) == 1
    assert len(jobs(admin)) == service.MAX_QUEUED


def test_failure_on_second_insert_rolls_back_both_jobs_and_audit_records(admin):
    stage(admin)
    selected = review(admin)
    before = counts(admin)
    with admin.state._write() as db:
        db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON instructor_assignment_jobs
                      WHEN EXISTS (SELECT 1 FROM instructor_assignment_jobs)
                      BEGIN SELECT RAISE(ABORT,'simulated queue write error'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="simulated queue write error"):
        enqueue(admin, selected)
    assert counts(admin) == before and not jobs(admin)


def test_two_professors_approving_the_same_review_create_one_batch(admin):
    stage(admin)
    selected = review(admin)
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=10)
        try:
            return enqueue(admin, selected)
        except PlatformConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [future.result() for future in (pool.submit(submit), pool.submit(submit))]
    assert set(outcomes) == {None, 2}
    assert len(jobs(admin)) == 2


def test_archival_and_disabled_python_are_rechecked_before_queueing(admin, monkeypatch):
    stage(admin)
    selected = review(admin)
    disabled = service.AssignmentAdminService(admin.state, admin.paths)
    with pytest.raises(service.AssignmentLanguageUnavailable):
        enqueue(disabled, selected)
    cached = admin.course_status(COURSE)
    CourseAdminService(admin.state).set_status(COURSE, "archived")
    monkeypatch.setattr(admin, "course_status", lambda _: cached)
    with pytest.raises(PlatformConflict):
        enqueue(admin, selected)
    assert not jobs(admin)
