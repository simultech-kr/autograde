"""The semester planner follows a lesson's replacement versions, not independent copies."""
import pytest

from autograde import python_semester as semester
from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
from autograde.platform_state import PlatformConflict
from autograde.semester_results import semester_report
from test_python_semester_admin import COURSE, IMAGE, KEY, OTHER, admin, used  # noqa: F401


LESSON = "02-signal"


def publish_fixture(admin, draft_id, assignment_id):
    """Model a published release without starting a validation worker or reading files."""
    draft = admin.get_draft(COURSE, draft_id)
    with admin.state._connection() as db:
        origin = db.execute("SELECT assignment_key FROM instructor_assignment_origins WHERE draft_id=?",
                            (draft_id,)).fetchone()
    release = admin.state.register_bundle_assignment_release(
        assignment_id=assignment_id, course_key=COURSE, assignment_key=origin[0] if origin else draft_id,
        release_id=assignment_id, title=draft["title"], runner_image=IMAGE, rubric_version="v1",
        max_score=100, result_policy="immediate", opens_at=draft["opens_at"], due_at=draft["due_at"],
        ready=True, starter_path="/not-read", starter_digest="a" * 64, starter_size_bytes=10,
        assessment_path="/not-read", assessment_digest="b" * 64)
    with admin.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET published_assignment_id=? WHERE draft_id=?",
                   (assignment_id, draft_id))
        admin._event(db, COURSE, draft_id, "published", assignment_id)
    return release


@pytest.fixture
def original(admin):
    token = semester.create(admin, COURSE, KEY, [LESSON])
    row, = semester.receipt(admin, COURSE, token)
    return token, row["draft_id"], publish_fixture(admin, row["draft_id"], "basn_first")


def catalog(admin, course=COURSE):
    _, rows = InstructorAssignmentCatalog(admin.state).semester(course, admin)
    assert all(r["lesson"] == LESSON for r in rows)
    assert len(rows) == len({r["draft_id"] for r in rows})
    return {r["draft_id"]: r["visibility"] for r in rows}


def current(admin, token):
    row, = semester.receipt(admin, COURSE, token, with_dates=True)
    assert row["number"] == "02"
    return row


def test_planner_keeps_the_active_release_and_each_replacement_without_crossing_courses(admin, original):
    token, root, first = original
    # Same creation key and lesson, but an unrelated class and draft.
    assert semester.create(admin, OTHER, KEY, [LESSON]) == token
    other, = semester.receipt(admin, OTHER, token)
    independent = admin.reuse_release(COURSE, first.assignment_id, creation_key="independent-copy")
    older = admin.copy_release(COURSE, first.assignment_id)
    newer = admin.copy_release(COURSE, first.assignment_id)
    old_id, new_id = older["draft_id"], newer["draft_id"]
    admin.update_draft(COURSE, new_id, newer["revision"], title="수정한 실습")
    assert catalog(admin) == {root: "open", old_id: "draft", new_id: "draft"}
    assert current(admin, token)["draft_id"] == root
    assert catalog(admin, OTHER) == {other["draft_id"]: "draft"}
    assert admin.get_draft(COURSE, independent["draft_id"])["visibility"] == "draft"
    admin.hide_release(COURSE, first.assignment_id)
    assert current(admin, token)["draft_id"] == new_id
    admin.delete_draft(COURSE, new_id, newer["revision"] + 1)
    assert current(admin, token)["draft_id"] == old_id
    admin.delete_draft(COURSE, old_id, older["revision"])
    assert catalog(admin) == {root: "hidden"}
    assert current(admin, token)["published"] == first.assignment_id


def test_replacement_keeps_its_own_dates_after_parent_deletion_and_blocks_duplicate_material(admin, original):
    token, _, first = original
    copied = admin.copy_release(COURSE, first.assignment_id)
    changed = admin.update_draft(COURSE, copied["draft_id"], copied["revision"], title="다음 주 실습",
                                 opens_at="2099-02-11T00:00:00Z", due_at="2099-02-18T00:00:00Z")
    admin.hide_release(COURSE, first.assignment_id)
    second = publish_fixture(admin, changed["draft_id"], "basn_second")
    admin.extend_deadline(COURSE, second.assignment_id, "2099-02-19T00:00:00Z", "휴강")
    expected = dict(number="02", draft_id=changed["draft_id"], title="다음 주 실습",
                    published=second.assignment_id, opens_at="2099-02-11T00:00:00.000000Z",
                    due_at="2099-02-19T00:00:00.000000Z")
    assert catalog(admin) == {changed["draft_id"]: "scheduled"}
    assert current(admin, token) == expected
    admin.archive_release(COURSE, first.assignment_id)
    admin.delete_release(COURSE, first.assignment_id)
    assert catalog(admin) == {changed["draft_id"]: "scheduled"}
    assert current(admin, token) == expected
    assert used(admin) == [LESSON]
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY + "-duplicate", [LESSON])


def test_private_revision_retains_slot_after_root_removed_and_independent_copy_does_not(admin, original):
    token, _, first = original
    alt = admin.reuse_release(COURSE, first.assignment_id, creation_key="independent-copy")
    replacement = admin.copy_release(COURSE, first.assignment_id)
    admin.archive_release(COURSE, first.assignment_id)
    admin.delete_release(COURSE, first.assignment_id)
    assert catalog(admin) == {replacement["draft_id"]: "draft"}
    assert current(admin, token)["published"] is None
    assert used(admin) == [LESSON]
    with pytest.raises(PlatformConflict):
        semester.create(admin, COURSE, KEY + "-duplicate", [LESSON])
    admin.delete_draft(COURSE, replacement["draft_id"], replacement["revision"])
    assert not catalog(admin) and not semester.receipt(admin, COURSE, token) and not used(admin)
    assert admin.get_draft(COURSE, alt["draft_id"])["visibility"] == "draft"
    fresh = semester.create(admin, COURSE, KEY + "-new", [LESSON])
    assert current(admin, fresh)["draft_id"] != replacement["draft_id"]
    assert not semester.receipt(admin, COURSE, token)


def test_three_generations_follow_current_assignment_then_fall_back_to_latest_non_deleted_release(admin, original):
    token, root, first = original
    second = admin.copy_release(COURSE, first.assignment_id)
    admin.hide_release(COURSE, first.assignment_id)
    middle = publish_fixture(admin, second["draft_id"], "basn_second")
    third = admin.copy_release(COURSE, middle.assignment_id)
    admin.hide_release(COURSE, middle.assignment_id)
    newest = publish_fixture(admin, third["draft_id"], "basn_third")
    assert catalog(admin) == {third["draft_id"]: "open"}
    assert current(admin, token)["published"] == newest.assignment_id
    report, = semester_report(admin.state, COURSE)["assignments"]
    assert (report["assignment_key"], report["assignment_id"]) == (root, newest.assignment_id)
    admin.hide_release(COURSE, newest.assignment_id)
    assert catalog(admin) == {third["draft_id"]: "hidden"}
    assert current(admin, token)["published"] == newest.assignment_id
    admin.archive_release(COURSE, newest.assignment_id)
    admin.delete_release(COURSE, newest.assignment_id)
    assert catalog(admin) == {second["draft_id"]: "hidden"}
    assert current(admin, token)["published"] == middle.assignment_id


def test_retry_two_lessons_with_a_renamed_pending_replacement_keeps_both_slots_and_job(admin):
    token = semester.create(admin, COURSE, KEY, ["09-undo", LESSON])
    one, two = semester.receipt(admin, COURSE, token)
    first = publish_fixture(admin, one["draft_id"], "basn_first")
    copy = admin.copy_release(COURSE, first.assignment_id)
    # Even identical titles should not reassign the replacement to lesson 09.
    edited = admin.update_draft(COURSE, copy["draft_id"], copy["revision"], title=two["title"])
    job = admin.queue_check(COURSE, edited["draft_id"], edited["revision"], trusted_code_confirmed=True)
    assert semester.create(admin, COURSE, KEY, [LESSON, "09-undo"]) == token
    assert semester.receipt(admin, COURSE, token) == [one | {"published": first.assignment_id}, two]
    _, rows = InstructorAssignmentCatalog(admin.state).semester(COURSE, admin)
    assert {r["draft_id"]: (r["lesson"], r["replacement"], r["check_status"]) for r in rows} == {
        one["draft_id"]: (LESSON, False, None),
        two["draft_id"]: ("09-undo", False, None),
        edited["draft_id"]: (LESSON, True, "queued"),
    }
    assert admin.get_check(COURSE, job["job_id"])["status"] == "queued"
