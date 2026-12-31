"""Cross-course reuse never transfers a student's work or a release identity."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import re
import sqlite3

import pytest

from autograde import assignment_admin as service, assignment_documents, assignment_transfer as transfer
from autograde.course_admin import CourseAdminService
from autograde.platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from autograde.python_workshop import DRAFT_PRESETS
from test_assignment_reuse import FUTURE, KEY, SOURCE, TARGET, admin, authored, publish_fixture  # noqa: F401


def review(admin, draft):
    return transfer.preview(admin, SOURCE, TARGET, draft["draft_id"])


def copy(admin, draft, digest, **options):
    return transfer.copy_draft(admin, SOURCE, TARGET, draft["draft_id"], creation_key=KEY,
                               review_sha256=digest, **options)


@pytest.mark.parametrize("language", ["c", "cpp", "python"])
def test_unpublished_read_only_review_and_transfer_without_cache(admin, language, monkeypatch):
    original = authored(admin, language, "score_only")
    if language == "python":
        original["tests"][0]["practice"] = True
        original = admin.update_draft(SOURCE, original["draft_id"], original["revision"], tests=original["tests"])
    monkeypatch.setattr(service, "_archive_files", lambda *_: pytest.fail("no repack"))
    with monkeypatch.context() as guard:
        guard.setattr(admin.state, "_write", lambda: pytest.fail("review must not write"))
        summary = review(admin, original)
    digest = summary.pop("sha256")
    assert re.fullmatch("[0-9a-f]{64}", digest)
    assert summary == dict(
        title=original["title"], description=original["description"], language=language,
        platform=original["platform"], test_count=2,
        public_count=1, practice_count=int(language == "python"), max_score=10, negative_score=6,
        result_policy="score_only", requires_deadline=False)
    draft = copy(admin, original, digest)
    assert draft["draft_id"] != original["draft_id"] and draft["course_key"] == TARGET
    assert draft["revision"] == 1 and draft["visibility"] == "draft" and not draft["can_publish"]
    assert draft["latest_check"] is draft["published_assignment_id"] is None
    assert draft["opens_at"] is draft["due_at"] is None
    assert draft["accepted_count"] == draft["submission_count"] == 0
    for field in service.DOCUMENT_FIELDS - {"opens_at", "due_at"}:
        assert draft[field] == original[field]
    assert draft["uploads"] == original["uploads"]
    if language == "python":
        examples = assignment_documents.student_readme(draft["description"], service.practice_examples(draft))
        assert "일반" in examples and "비공개" not in examples and "-1" not in examples
    assert admin.get_draft(SOURCE, original["draft_id"]) == original


def test_shipped_python_workshops_preserve_local_examples_and_private_evaluation(admin):
    for preset in DRAFT_PRESETS:
        draft = admin.create_python_workshop(SOURCE, preset=preset, creation_key="workshop-" + preset)
        checked = review(admin, draft)
        assert "review_blocker" not in checked
        assert checked["practice_count"] == len(service.practice_examples(draft)) > 0
        assert checked["test_count"] > checked["public_count"]
        result = transfer.copy_draft(admin, SOURCE, TARGET, draft["draft_id"], creation_key="transfer-" + preset,
                                     review_sha256=checked["sha256"])
        assert result["tests"] == draft["tests"] and result["uploads"] == draft["uploads"]


def test_review_flags_contradictory_cases_without_disclosing_private_values(admin):
    draft = authored(admin)
    tests = [draft["tests"][0], dict(draft["tests"][1], input="1\n", output="SECRET-EXPECTED\n")]
    draft = admin.update_draft(SOURCE, draft["draft_id"], draft["revision"], tests=tests)
    checked = review(admin, draft)
    assert "예상 출력" in checked["review_blocker"] and "SECRET" not in str(checked)
    result = copy(admin, draft, checked["sha256"])
    assert result["visibility"] == "draft" and not result["can_publish"]
    with pytest.raises(ValueError, match="예상 출력"):
        admin.queue_check(TARGET, result["draft_id"], 1, trusted_code_confirmed=True)


def test_corrected_published_material_and_archived_source_new_deadline_no_origin(admin):
    original = authored(admin, policy="after_deadline")
    published = publish_fixture(admin, original)
    before = review(admin, original)["sha256"]
    admin.update_assignment_document(SOURCE, published.assignment_id, 1, "이번 학기 최종 안내", "변경")
    with pytest.raises(ValueError, match="확인"):
        copy(admin, original, before, due_at=FUTURE)
    latest = review(admin, original)["sha256"]
    CourseAdminService(admin.state).set_status(SOURCE, "archived")
    summary = review(admin, original)
    assert summary["description"] == "이번 학기 최종 안내"
    assert summary["requires_deadline"] and summary["sha256"] != latest
    for due in (None, "2020-01-01T00:00:00Z", "bad", "2099-01-01"):
        with pytest.raises(ValueError, match="마감"):
            copy(admin, original, summary["sha256"], due_at=due)
    draft = copy(admin, original, summary["sha256"], due_at=FUTURE)
    assert draft["description"] == "이번 학기 최종 안내"
    assert draft["opens_at"] is None and draft["due_at"] == "2099-09-21T09:00:00.000000Z"
    assert draft["result_policy"] == "after_deadline" and draft["latest_check"] is None
    assert draft["published_assignment_id"] is None
    with admin.state._connection() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_origins WHERE draft_id=?", (draft["draft_id"],)).fetchone()
        assert not db.execute("SELECT 1 FROM instructor_assignment_events WHERE course_key=? AND assignment_id IS NOT NULL",
                              (TARGET,)).fetchone()
        assert not db.execute("SELECT 1 FROM bundle_assignment_releases WHERE course_key=?", (TARGET,)).fetchone()


def test_review_binds_both_courses_draft_and_runtime(admin):
    original, other = authored(admin), authored(admin)
    digest = review(admin, original)["sha256"]
    for invalid in ("", "abc", digest.encode(), None, "f" * 64):
        with pytest.raises(ValueError, match="확인"):
            copy(admin, original, invalid)
    with pytest.raises(ValueError, match="확인"):
        copy(admin, other, digest)
    course = CourseAdminService(admin.state).create_course(code="py101", name="Python", year=2027, semester=1)
    with pytest.raises(ValueError, match="확인"):
        transfer.copy_draft(admin, SOURCE, course["course_key"], original["draft_id"],
                            creation_key=KEY, review_sha256=digest)
    with pytest.raises(PlatformNotFound):
        transfer.preview(admin, course["course_key"], TARGET, original["draft_id"])
    with pytest.raises(ValueError):
        transfer.preview(admin, SOURCE, SOURCE, original["draft_id"])
    local = service.AssignmentAdminService(admin.state, admin.paths)
    with pytest.raises(service.AssignmentLanguageUnavailable):
        copy(local, original, digest)
    CourseAdminService(admin.state).set_status(TARGET, "archived")
    with pytest.raises(PlatformConflict):
        copy(admin, original, digest)
    assert not admin.list_drafts(TARGET) and not admin.list_drafts(course["course_key"])


@pytest.mark.parametrize("published", [True, False])
def test_archived_release_requires_fresh_review_and_deleted_source_never_allowed(admin, published):
    draft = authored(admin)
    if published:
        release = publish_fixture(admin, draft)
        initial = review(admin, draft)["sha256"]
        admin.archive_release(SOURCE, release.assignment_id)
        with pytest.raises(ValueError, match="확인"):
            copy(admin, draft, initial)
        digest = review(admin, draft)["sha256"]
        admin.delete_release(SOURCE, release.assignment_id)
    else:
        digest = review(admin, draft)["sha256"]
        admin.delete_draft(SOURCE, draft["draft_id"], draft["revision"])
    with pytest.raises((PlatformConflict, PlatformNotFound)):
        copy(admin, draft, digest)
    with pytest.raises((PlatformConflict, PlatformNotFound)):
        review(admin, draft)
    assert not admin.list_drafts(TARGET)


def test_concurrent_copy_and_lost_response_return_only_original_receipt(admin):
    original = authored(admin)
    digest = review(admin, original)["sha256"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: copy(admin, original, digest), range(4)))
    assert len({draft["draft_id"] for draft in results}) == 1
    draft, = admin.list_drafts(TARGET)
    admin.update_draft(SOURCE, original["draft_id"], original["revision"], tests=[])
    changed = admin.update_draft(TARGET, draft["draft_id"], 1, title="수정한 제목")
    assert copy(admin, original, digest) == changed
    with pytest.raises(PlatformConflict):
        copy(admin, original, digest, due_at=FUTURE)
    with pytest.raises(PlatformAccessDenied):
        copy(admin, original, digest, reauthorize=lambda: False)
    assert len(admin.list_drafts(TARGET)) == 1


def test_access_and_fingerprint_rechecked_inside_write_lock_after_zip_validation(admin, monkeypatch):
    draft = authored(admin)
    digest = review(admin, draft)["sha256"]
    writing = False
    write, validate = admin.state._write, service._draft_uploads

    @contextmanager
    def tracked_write():
        nonlocal writing
        with write() as db:
            writing = db.in_transaction
            try:
                yield db
            finally:
                writing = False

    def authorize():
        assert writing
        if not {SOURCE, TARGET}.issubset(rights):
            raise PermissionError()

    def validate_then_change(*args):
        assert not writing
        result = validate(*args)
        with write() as db:
            # Even a replaced file with unchanged draft revision and metadata invalidates the review.
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role='starter' AND draft_id=?",
                       (service._archive_files({"main.py": b"# different\n"}), draft["draft_id"]))
        return result

    monkeypatch.setattr(admin.state, "_write", tracked_write)
    for rights in ({SOURCE}, {TARGET}):
        with pytest.raises(PermissionError):
            copy(admin, draft, digest, reauthorize=authorize)
    rights = {SOURCE, TARGET}
    monkeypatch.setattr(service, "_draft_uploads", validate_then_change)
    with pytest.raises(ValueError, match="확인"):
        copy(admin, draft, digest, reauthorize=authorize)
    assert not admin.list_drafts(TARGET) and admin.created_draft_id(TARGET, KEY) is None


def test_partial_write_failure_leaves_no_materials_receipt_or_audit_log(admin):
    original = authored(admin)
    digest = review(admin, original)["sha256"]
    with admin.state._write() as db:
        db.execute("""CREATE TRIGGER fail_transfer AFTER INSERT ON instructor_assignment_uploads
                      WHEN NEW.role='negative' BEGIN SELECT RAISE(ABORT,'rollback'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        copy(admin, original, digest)
    with admin.state._write() as db:
        assert not db.execute("SELECT 1 FROM instructor_assignment_events WHERE course_key=?", (TARGET,)).fetchone()
        assert db.execute("SELECT count(*) FROM instructor_assignment_uploads").fetchone()[0] == 3
        db.execute("DROP TRIGGER fail_transfer")
    assert not admin.list_drafts(TARGET) and admin.created_draft_id(TARGET, KEY) is None
    assert copy(admin, original, digest)["visibility"] == "draft"


@pytest.mark.parametrize("bad", ["incomplete", "duplicate", "private_example", "metadata", "unsafe_zip"])
def test_unsafe_or_incomplete_materials_rejected_without_leaking_data(admin, bad):
    draft = authored(admin)
    with admin.state._write() as db:
        if bad == "incomplete":
            db.execute("DELETE FROM instructor_assignment_uploads WHERE role='negative'")
        elif bad == "metadata":
            db.execute("UPDATE instructor_assignment_uploads SET metadata_json='PRIVATE' WHERE role='negative'")
        elif bad == "private_example":
            document = {key: draft[key] for key in service.DOCUMENT_FIELDS}
            document["tests"][1].update(practice=True, input="PRIVATE")
            db.execute("UPDATE instructor_assignment_drafts SET document_json=?", (json.dumps(document),))
        elif bad == "duplicate":
            data = service._archive_files({"main.py": b"# PRIVATE\nprint(int(input()))\n"})
            metadata = service._upload_metadata("starter", data, "python")
            db.execute("UPDATE instructor_assignment_uploads SET archive=?,metadata_json=? WHERE role='starter'",
                       (data, json.dumps(metadata)))
        else:
            data = service._archive_files({"main.py": b"pass\n", "../PRIVATE.txt": b"PRIVATE"})
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role='starter'", (data,))
    with pytest.raises(ValueError) as caught:
        review(admin, draft)
    assert "PRIVATE" not in str(caught.value)
    assert not admin.list_drafts(TARGET)


@pytest.mark.parametrize("changed", ["source", "target"])
def test_displayed_course_must_match_the_two_course_revisions(admin, changed):
    service = CourseAdminService(admin.state)
    original = authored(admin)
    start = service.get_course(SOURCE)
    target = service.create_course(code="cs111", year=2027, semester="1", name="기초 Python", section="02")
    key = target["course_key"]

    def preview():
        return transfer.preview(admin, SOURCE, key, original["draft_id"])

    old = preview()["sha256"]
    if changed == "source":
        service.update_course(SOURCE, name="다른 수업 이름")
    else:
        service.update_course(key, section="03")

    def send(reviewed):
        return transfer.copy_draft(admin, SOURCE, key, original["draft_id"], creation_key=KEY, review_sha256=reviewed)

    with pytest.raises(ValueError, match="변경"):
        send(old)
    assert not admin.list_drafts(key)
    # A stale course heading cannot be paired with a newly minted digest.
    with pytest.raises(ValueError, match="변경"):
        transfer.preview(admin, SOURCE, key, original["draft_id"], shown_courses=(start, target))
    assert send(preview()["sha256"])["visibility"] == "draft"
