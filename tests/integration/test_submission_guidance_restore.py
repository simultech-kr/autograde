"""Offline restore must not re-publish a private comment after an edit."""
from datetime import datetime, timezone

import pytest

from autograde import platform_state
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot, rehearse_restore, restore_snapshot, verify_snapshot
from autograde.platform_auth import create_or_load_auth_secret, hash_student_password
from autograde.platform_bundle import BundleStore
from autograde.settings import AppPaths
from autograde.submission_guidance import acknowledge_guidance, instructor_guidance, save_guidance
from autograde.workspace import WorkspaceBuilder
from test_course_reset import _course_session


COURSE = "come2201"


def _rehearse(paths, snapshot, *, denied=False):
    before = paths.database.read_bytes()
    args = dict(sha256=snapshot["sha256"], compare_data_root=paths.root)
    if denied:
        with pytest.raises(SnapshotCheckError) as caught:
            rehearse_restore(snapshot["archive"], **args)
        assert caught.value.code == "student_publication_mismatch"
        assert "Synthetic secret" not in str(caught.value)
        assert "test-author" not in str(caught.value)
    else:
        result = rehearse_restore(snapshot["archive"], **args)
        assert result["offline_checks_passed"] and not result["restored"]
    assert paths.database.read_bytes() == before


def test_v27_backup_can_be_checked_against_original_and_migrated_installation(tmp_path, monkeypatch):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    with monkeypatch.context() as patch:
        patch.setattr(platform_state, "_LATEST_SCHEMA_VERSION", 27)
        state = platform_state.PlatformStateStore(paths.database)
        CourseAdminService(state)
        assert state.schema_version() == 27
        sid = _submission(paths, state)
        def evidence(store):
            with store._connection() as db:
                assert not db.execute("PRAGMA foreign_key_check").fetchall()
                return [tuple(db.execute(f"SELECT * FROM {table} WHERE submission_id=?", (sid,)).fetchone())
                        for table in ("bundle_submission_requests", "bundle_submission_receipts",
                                      "bundle_submission_results")]

        first = evidence(state)
        original = create_snapshot(paths, backups)
    _rehearse(paths, original)
    migrated = platform_state.PlatformStateStore(paths.database)
    assert migrated.schema_version() == platform_state._LATEST_SCHEMA_VERSION and first == evidence(migrated)
    _rehearse(paths, original)
    assert instructor_guidance(migrated, COURSE, sid)["revision"] == 0
    save_guidance(migrated, COURSE, sid, revision=0, message="Synthetic secret", actor="test-author")
    restarted = platform_state.PlatformStateStore(paths.database)
    assert instructor_guidance(restarted, COURSE, sid)["revision"] == 1
    assert evidence(restarted) == first
    _rehearse(paths, original, denied=True)  # A v27 snapshot would erase new feedback.


def _submission(paths, state):
    source = paths.root.parent / "source"
    source.mkdir()
    store = BundleStore(paths.bundles)
    (source / "main.py").write_text("pass")
    starter = store.create_from_directory(source, kind="starter")
    (source / "main.py").write_text("print(42)")
    submitted = store.create_from_directory(source, kind="submission")
    assessment = paths.instructor_inputs / "assessment" / "test"
    assessment.mkdir(parents=True)
    (assessment / "grade.py").write_text("pass")
    digest = WorkspaceBuilder(paths.workspaces).digest_instructor_tree(assessment).sha256
    state.register_bundle_assignment_release(
        assignment_id="lab", course_key=COURSE, assignment_key="lab", release_id="v1",
        title="Example", starter_path=str(starter.path), starter_digest=starter.digest,
        starter_size_bytes=starter.compressed_bytes, assessment_path=str(assessment),
        assessment_digest=digest, runner_image="pilot-local:v1", rubric_version="v1",
        max_score=10, result_policy="immediate", ready=True)
    token = _course_session(state, COURSE, 1, datetime.now(timezone.utc))
    sid = "sub_synthetic"
    state.create_accepted_bundle_submission(
        submission_id=sid, receipt_id="receipt", access_token_hash=token, course_key=COURSE,
        assignment_id="lab", idempotency_key="key", request_hash="f" * 64,
        source_path=str(submitted.path), source_digest=submitted.digest, source_size_bytes=submitted.compressed_bytes)
    state.transition_bundle_submission(sid, "queued")
    state.transition_bundle_submission(sid, "running")
    state.record_bundle_graded_result(sid, result_id="result", score=7, max_score=10)
    state.publish_bundle_result(sid)
    return sid


def test_rehearsal_blocks_revised_or_withdrawn_teacher_feedback(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = platform_state.PlatformStateStore(paths.database)
    CourseAdminService(state)
    sid = _submission(paths, state)
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)

    def publish(revision, message):
        save_guidance(state, COURSE, sid, revision=revision, message=message,
                      actor="test-author", withdraw=not message)
        snapshot = create_snapshot(paths, backups)
        _rehearse(paths, snapshot)
        return snapshot

    original = publish(0, "Synthetic secret")
    revised = publish(1, "Synthetic secret - corrected")
    _rehearse(paths, original, denied=True)
    withdrawn = publish(2, "")
    _rehearse(paths, revised, denied=True)
    final = publish(3, "Synthetic secret")
    _rehearse(paths, original, denied=True)  # Same text, different revision.
    _rehearse(paths, withdrawn, denied=True)  # Would drop the newer revision.

    reference = tmp_path / "preserved"
    before = paths.database.read_bytes()
    paths.root.rename(reference)
    with pytest.raises(SnapshotCheckError) as caught:
        restore_snapshot(revised["archive"], paths.root, sha256=revised["sha256"], compare_data_root=reference)
    assert caught.value.code == "student_publication_mismatch"
    assert not paths.root.exists()
    restore_snapshot(final["archive"], paths.root, sha256=final["sha256"], compare_data_root=reference)
    restored = platform_state.PlatformStateStore(paths.database)
    assert instructor_guidance(restored, COURSE, sid)["revision"] == 4
    assert AppPaths(reference).database.read_bytes() == before


@pytest.fixture
def graded(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = platform_state.PlatformStateStore(paths.database)
    CourseAdminService(state)
    sid = _submission(paths, state)
    student = state.get_student_by_key("SYN-" + COURSE)
    credential = state.set_student_password_hash(
        student_id=student.id, course_key=COURSE, password_hash=hash_student_password("123748"))
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    return paths, state, sid, credential, backups


def test_restore_requires_current_guidance_and_acknowledgement(graded):
    paths, state, sid, credential, backups = graded
    before = create_snapshot(paths, backups)
    save_guidance(state, COURSE, sid, revision=0, message="Synthetic secret", actor="test-author")
    published = create_snapshot(paths, backups)
    _rehearse(paths, before, denied=True)
    _rehearse(paths, published)
    ack = acknowledge_guidance(state, credential, sid, 1)["instructor_guidance"]["acknowledged_at"]
    assert ack
    _rehearse(paths, published, denied=True)
    latest = create_snapshot(paths, backups)
    _rehearse(paths, latest)
    reference = paths.root.rename(paths.root.with_name("reference"))
    with pytest.raises(SnapshotCheckError) as error:
        restore_snapshot(published["archive"], paths.root, sha256=published["sha256"], compare_data_root=reference)
    assert error.value.code == "student_publication_mismatch"
    assert not paths.root.exists()
    restore_snapshot(latest["archive"], paths.root, sha256=latest["sha256"], compare_data_root=reference)
    restored = platform_state.PlatformStateStore(paths.database)
    assert instructor_guidance(restored, COURSE, sid)["acknowledged_at"] == ack


def test_restore_checks_submission_result_even_with_same_comment(graded):
    paths, state, sid, _, backups = graded
    save_guidance(state, COURSE, sid, revision=0, message="Synthetic secret", actor="test-author")
    saved = create_snapshot(paths, backups)
    with state._write() as db:
        db.execute("UPDATE bundle_submission_results SET result_id='different-result' WHERE submission_id=?", (sid,))
    _rehearse(paths, saved, denied=True)


def test_restore_preserves_personal_feedback_receipt_scope_and_detects_wrong_course(graded):
    from autograde.batch_guidance import batch_proof
    paths, state, sid, _, backups = graded
    note = save_guidance(state, COURSE, sid, revision=0, message='Synthetic secret', actor='test-author')
    before = create_snapshot(paths, backups)
    with state._write() as db:
        db.execute("""INSERT INTO instructor_guidance_groups
                      (group_id,course_key,assignment_id,actor,case_filter,at,proof,count)
                      VALUES('group-one',?,'lab','test-author','failed:1',?,?,1)""",
                   (COURSE, note['updated_at'], batch_proof([sid])))
    _rehearse(paths, before, denied=True)
    saved = create_snapshot(paths, backups)
    _rehearse(paths, saved)
    with state._write() as db:
        db.execute("UPDATE instructor_guidance_groups SET case_filter='failed:2'")
    _rehearse(paths, saved, denied=True)
    with state._write() as db:
        db.execute("UPDATE instructor_guidance_groups SET course_key='come3105'")
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    with pytest.raises(SnapshotCheckError) as error:
        create_snapshot(paths, backups)
    assert error.value.code == 'guidance_history_invalid' and 'test-author' not in str(error.value)


@pytest.mark.parametrize("defect", ["other_student", "missing_table"])
def test_feedback_receipt_checked_in_both_backup_and_reference(graded, defect):
    paths, state, sid, _, backups = graded
    save_guidance(state, COURSE, sid, revision=0, message="Synthetic secret", actor="test-author")
    saved = create_snapshot(paths, backups)
    assert verify_snapshot(saved["archive"], sha256=saved["sha256"])["checks"]["submission_receipts"] == 1
    other = state.upsert_local_student(student_key="SYN-OTHER", auth_subject="local:SYN-OTHER")
    with state._write() as db:
        if defect == "missing_table":
            db.execute("DROP TABLE submission_guidance")
        else:
            # The foreign keys still resolve, but this is a different student's mark.
            db.execute("UPDATE bundle_submission_results SET student_id=? WHERE submission_id=?", (other.id, sid))
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    for action in (lambda: create_snapshot(paths, backups),
                   lambda: rehearse_restore(saved["archive"], sha256=saved["sha256"], compare_data_root=paths.root)):
        with pytest.raises(SnapshotCheckError) as error:
            action()
        assert error.value.code == "guidance_history_invalid"
        assert "Synthetic secret" not in str(error.value) and "SYN-OTHER" not in str(error.value)
    assert len(list(backups.glob("*.tar.gz"))) == 1


def test_manual_restore_requires_review_for_exact_snapshot_and_preserves_confirmation(graded):
    paths, state, sid, credential, backups = graded
    save_guidance(state, COURSE, sid, revision=0, message="Synthetic secret", actor="test-author")
    old = create_snapshot(paths, backups)
    ack = acknowledge_guidance(state, credential, sid, 1)["instructor_guidance"]["acknowledged_at"]
    saved = create_snapshot(paths, backups)
    trial = rehearse_restore(saved["archive"], sha256=saved["sha256"])
    assert trial["access_review_required"] and not trial["access_review_confirmed"]
    paths.root.rename(paths.root.with_name("preserved"))
    args = dict(sha256=saved["sha256"], confirm_external_closure_review=True)
    with pytest.raises(SnapshotCheckError) as error:
        restore_snapshot(saved["archive"], paths.root, **args)
    assert error.value.code == "access_review_required"
    with pytest.raises(SnapshotCheckError) as error:
        restore_snapshot(saved["archive"], paths.root, confirm_access_review=old["snapshot_id"], **args)
    assert error.value.code == "access_review_mismatch"
    assert not paths.root.exists()
    restored = restore_snapshot(saved["archive"], paths.root, confirm_access_review=trial["snapshot_id"], **args)
    assert restored["access_review_confirmed"] and "자동 대조하지 않았습니다" in restored["warning"]
    assert "Synthetic secret" not in str(restored)
    result = instructor_guidance(platform_state.PlatformStateStore(paths.database), COURSE, sid)
    assert result["acknowledged_at"] == ack and ack
