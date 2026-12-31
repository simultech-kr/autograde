"""Rehearsal and actual recovery must agree for the Python quiz creation transaction."""
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autograde import assignment_admin_operations as operations
from autograde import deployment_backup as backup
from autograde import python_lab_sharing, python_term_import as transfer, python_web_policy as policy
from autograde.assignment_admin import AssignmentAdminService, _archive_files, _upload_metadata
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.fixed_stdio_grader import FixedStdioContainerGrader
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_bundle import BundleStore
from autograde.platform_grader import PublicGradeResult
from autograde.platform_portal import CoursePortal
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.python_score_catalog import catalog
from autograde.settings import AppPaths
from test_python_web_submission import API, COURSE, COURSE_PATH, WEB, encode, login, read, submit


@pytest.fixture
def school(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "quiz").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    monkeypatch.setattr(operations.RunnerImageAvailabilityChecker, "check", lambda *_: None)
    admin = AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course, languages=("python",),
        grading_runtime="docker", runner_image="registry.example.edu/grading@sha256:" + "a" * 64)
    (tmp_path / "offline").mkdir(mode=0o700)
    return admin


def save(admin):
    return backup.create_snapshot(admin.paths, admin.paths.root.parent / "offline")


def import_quiz(admin):
    data = catalog("streak-70")
    token = transfer.create(admin, COURSE, data, creation_key="synthetic-quiz-restore-01",
                            selection="0", review_sha256=sha256(data).hexdigest(), confirmed=True)
    (row,) = transfer.receipt(admin, COURSE, token)
    return token, row["draft_id"]


def reject(admin, snapshot, code="assignment_history_mismatch"):
    original = admin.paths.root
    reference = original.rename(original.with_name("preserved"))
    checksum = sha256((reference / "state.sqlite3").read_bytes()).digest()
    options = dict(sha256=snapshot["sha256"], compare_data_root=reference)
    for operation, args in ((backup.rehearse_restore, ()), (backup.restore_snapshot, (original,))):
        with pytest.raises(SnapshotCheckError) as error:
            operation(snapshot["archive"], *args, **options)
        assert error.value.code == code
        assert not any(value in str(error.value) for value in (COURSE, "private marker", str(original), "draft_"))
        assert not original.exists()
        assert sha256((reference / "state.sqlite3").read_bytes()).digest() == checksum


@pytest.mark.parametrize("change", [
    "new", "delete", "edit", "hidden_case", "receipt", "marker", "archive", "replacement", "missing",
])
def test_earlier_backup_cannot_erase_or_resurrect_quiz_transaction(school, change):
    before = save(school)
    _, draft_id = import_quiz(school)
    snapshot = save(school)
    if change == "new":
        return reject(school, before)
    if change == "delete":
        school.delete_draft(COURSE, draft_id, 1)
    elif change == "edit":
        school.update_draft(COURSE, draft_id, 1, title="private marker")
    else:
        # Damage one field without changing the draft revision or timestamp.
        with school.state._write() as db:
            if change == "hidden_case":
                doc = json.loads(db.execute("SELECT document_json FROM instructor_assignment_drafts").fetchone()[0])
                hidden = next(test for test in doc["tests"] if not test["public"])
                hidden["output"] = "private marker"
                db.execute("UPDATE instructor_assignment_drafts SET document_json=?", (json.dumps(doc),))
            elif change == "receipt":
                assert db.execute("UPDATE instructor_assignment_create_requests SET document_digest=? "
                                  "WHERE request_key GLOB 'transfer:*'", ("0" * 64,)).rowcount == 1
            elif change == "marker":
                assert db.execute("DELETE FROM instructor_assignment_create_requests "
                                  "WHERE request_key GLOB 'workbook:*'").rowcount == 1
            elif change == "archive":
                data = db.execute("SELECT archive FROM instructor_assignment_uploads WHERE role='solution'").fetchone()[0]
                db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role='solution'",
                           (data[:-1] + bytes([data[-1] ^ 1]),))
            elif change == "replacement":
                data = _archive_files({"main.py": b"print('private marker')\n"})
                metadata = _upload_metadata("solution", data, "python")
                db.execute("UPDATE instructor_assignment_uploads SET archive=?,metadata_json=? WHERE role='solution'",
                           (data, json.dumps(metadata)))
            elif change == "missing":
                assert db.execute("DELETE FROM instructor_assignment_uploads WHERE role='negative'").rowcount == 1
    reject(school, snapshot)


@pytest.fixture
def published(school, monkeypatch):
    # Keep the real release checks, artifacts, grants and SQLite transactions.
    # Only the two calls to the external reference grader are simulated here.
    monkeypatch.setattr(operations, "_check_runner_images", lambda *_: None)
    monkeypatch.setattr(FixedStdioContainerGrader, "reconcile_orphans", lambda *_: 0)
    scores = iter((100, 60))

    def check_example(self, *, workspace, max_score, runner_image):
        score = next(scores)
        rubric = {"compile": {"status": "passed"}}
        for i in range(1, 6):
            failed = score == 60 and i in (3, 5)
            rubric[f"case_{i}"] = {"status": "failed" if failed else "passed"}
        return PublicGradeResult(score, max_score, rubric, ()), {}

    monkeypatch.setattr(FixedStdioContainerGrader, "check_python_example", check_example)
    token, draft = import_quiz(school)
    job = school.queue_check(COURSE, draft, 1, True)
    assert school.run_one()
    result = school.get_check(COURSE, job["job_id"])
    assert result["status"] == "succeeded", result["details"]
    release = school.state.get_bundle_assignment(result["assignment_id"])
    choice = policy.BrowserPublication(job["job_id"], release.assignment_id, release.starter_digest,
                                       release.opens_at, release.due_at, False)
    school.publish(COURSE, draft, 1, browser=choice)
    return school, token, release.assignment_id


def test_matching_snapshot_keeps_publication_receipt_grants_and_duplicate_protection(published):
    admin, token, assignment = published
    before = transfer.receipt(admin, COURSE, token)
    assert before[0]["published"] == assignment
    snapshot = save(admin)
    root = admin.paths.root
    reference = root.rename(root.with_name("preserved"))
    options = dict(sha256=snapshot["sha256"], compare_data_root=reference)
    checked = backup.verify_snapshot(snapshot["archive"], sha256=snapshot["sha256"])
    assert checked["checks"]["assignment_history_compared"] is False
    independent = backup.rehearse_restore(snapshot["archive"], sha256=snapshot["sha256"])
    assert independent["checks"]["assignment_history_compared"] is False
    result = backup.rehearse_restore(snapshot["archive"], **options)
    assert result["checks"]["assignment_history_compared"] is True
    assert result["offline_checks_passed"] and result["checks"]["assignments"] == 1
    backup.restore_snapshot(snapshot["archive"], root, **options)
    assert transfer.receipt(admin, COURSE, token) == before
    assert import_quiz(admin) == (token, before[0]["draft_id"])
    assert transfer.preview(admin, COURSE, catalog("streak-70"))["items"][0]["blocked"]
    assert policy.status(admin, COURSE, assignment)[1:] == (True, True)
    assert python_lab_sharing.status(admin, COURSE, assignment)[1]


@pytest.mark.parametrize("action", ["submit", "practice", "document", "job"])
def test_restore_cannot_reopen_revoked_quiz_access_or_lose_revised_instructions(published, action):
    admin, _, assignment = published
    snapshot = save(admin)
    if action == "submit":
        revision, granted, _ = policy.status(admin, COURSE, assignment)
        assert granted
        policy.change(admin, COURSE, assignment, {"revision": revision, "state": "off"})
        assert not policy.status(admin, COURSE, assignment)[1]
    elif action == "practice":
        revision, granted = python_lab_sharing.status(admin, COURSE, assignment)
        assert granted
        python_lab_sharing.change(admin, BundleStore(admin.paths.bundles), COURSE, assignment,
                                   {"revision": revision, "state": "off"})
        assert not python_lab_sharing.status(admin, COURSE, assignment)[1]
    elif action == "job":
        with admin.state._write() as db:
            assert db.execute("UPDATE instructor_assignment_jobs SET details_json='{}'").rowcount == 1
    else:
        admin.update_assignment_document(COURSE, assignment, 0, "Updated instructions", "private marker")
    reject(admin, snapshot)


def test_older_quiz_snapshot_cannot_drop_a_real_student_receipt(published):
    admin, _, assignment = published
    store = BundleStore(admin.paths.bundles)
    service = StudentPlatformService(state=admin.state, course_key=COURSE, server_secret=b"t" * 32,
                                     public_base_url=API, bundle_store=store, notify_bundle_submission=lambda *_: None)
    instructor = SimpleNamespace(assignments=admin, bundle_store=store, request=lambda *_: None, matches=lambda _: False)
    portal = CoursePortal({COURSE: service}, b"t" * 32, WEB, API, courses=CourseAdminService(admin.state),
                          instructor=instructor)
    room = SimpleNamespace(portal=portal, cookies=login(portal))
    detail = COURSE_PATH + "/assignments/" + assignment
    data = read(room, detail)
    snapshot = save(admin)
    fields = {"csrf": data["csrf"], "request_id": "a" * 32, "source": encode(b"print(0)\n"),
              "revision": data["overview"]["assignments"][0]["web_submission_revision"]}
    response = submit(room, fields, path=detail + "/submissions")
    assert response.status == 202 and response.body["result"]["submission_id"]
    reject(admin, snapshot, "submission_history_mismatch")


@pytest.mark.parametrize("damage", ["bit_flip", "metadata_sha", "metadata_role", "invalid_json", "orphan"])
def test_damaged_quiz_upload_is_rejected_even_when_archive_manifest_is_valid(school, damage, monkeypatch):
    import_quiz(school)
    with school.state._write() as db:
        data, metadata = db.execute(
            "SELECT archive,metadata_json FROM instructor_assignment_uploads WHERE role='solution'").fetchone()
        if damage == "bit_flip":
            db.execute("UPDATE instructor_assignment_uploads SET archive=? WHERE role='solution'",
                       (data[:-1] + bytes([data[-1] ^ 1]),))
        elif damage == "orphan":
            # A legacy copy made without a foreign key passes SQLite foreign_key_check.
            db.execute("CREATE TABLE detached AS SELECT * FROM instructor_assignment_uploads")
            db.execute("DROP TABLE instructor_assignment_uploads")
            db.execute("ALTER TABLE detached RENAME TO instructor_assignment_uploads")
            db.execute("UPDATE instructor_assignment_uploads SET draft_id='private marker' WHERE role='solution'")
            assert not db.execute("PRAGMA foreign_key_check").fetchone()
        else:
            obj = json.loads(metadata)
            if damage == "metadata_sha":
                obj["sha256"] = "0" * 64
            elif damage == "metadata_role":
                obj["role"] = "starter"
            metadata = "private marker" if damage == "invalid_json" else json.dumps(obj)
            db.execute("UPDATE instructor_assignment_uploads SET metadata_json=? WHERE role='solution'", (metadata,))

    with pytest.raises(SnapshotCheckError) as error:
        save(school)
    assert error.value.code == "assignment_upload_invalid"
    assert "private marker" not in str(error.value)
    assert not list((school.paths.root.parent / "offline").iterdir())

    # Simulate an earlier release that signed off the container checksums but
    # did not yet validate the internal upload. Exercise the new verifier alone.
    with monkeypatch.context() as previous:
        previous.setattr(backup, "verify_snapshot", lambda *_: None)
        old = save(school)
    with pytest.raises(SnapshotCheckError) as error:
        backup.verify_snapshot(old["archive"], sha256=old["sha256"])
    assert error.value.code == "assignment_upload_invalid"
    assert "private marker" not in str(error.value)


@pytest.mark.parametrize(("root", "filename"), [("data_path", "tests.json"), ("assessment_path", "grade.py")])
def test_missing_private_grading_file_fails_before_backup_is_marked_verified(published, root, filename):
    admin, _, assignment = published
    release = admin.state.get_bundle_assignment(assignment)
    private = Path(getattr(release, root)) / filename
    assert private.resolve().is_relative_to(admin.paths.root)
    private.parent.chmod(0o700)  # disposable fixture simulating loss of a normally read-only file
    private.unlink()
    with pytest.raises(SnapshotCheckError) as error:
        save(admin)
    assert error.value.code == "class_artifact_mismatch"
    assert not list((admin.paths.root.parent / "offline").iterdir())
