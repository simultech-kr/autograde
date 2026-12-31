"""Student deadline records must survive a restore, but never a course purge."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from autograde import backup_health, deployment_backup, platform_state
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_reset import reset_course
from autograde.domain import utc_iso
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_bundle import BundleStore
from autograde.settings import AppPaths
from autograde.student_deadlines import effective_due, extend, history
from autograde.workspace import WorkspaceBuilder

FIRST, SECOND = 'come2201', 'come3105'
SHARED, SINGLE = 'synthetic-shared', 'synthetic-single'
AT = datetime(2032, 9, 1, 3, tzinfo=timezone.utc)
DUE = AT + timedelta(days=1)
ACTOR, REASON = 'synthetic-teacher', 'private-grant'
TABLE = 'bundle_student_deadline_changes'


def prepare(tmp_path):
    paths = AppPaths(tmp_path.resolve() / 'data').ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = platform_state.PlatformStateStore(paths.database)
    courses = CourseAdminService(state)

    class Registry:
        def invalidate(self, key):
            pass

    configure_course_deletion(paths, courses, Registry())
    for key, memberships in ((SHARED, (FIRST, SECOND)), (SINGLE, (FIRST,))):
        student = state.upsert_local_student(student_key=key, auth_subject='local:' + key)
        for course in memberships:
            state.upsert_enrollment(student_id=student.id, course_key=course)
    with state._write() as db:
        db.execute("INSERT INTO platform_roster_bootstrap VALUES (1,3,'synthetic')")
    source = paths.root.parent / 'source'
    source.mkdir()
    (source / 'main.py').write_text('pass')
    starter = BundleStore(paths.bundles).create_from_directory(source, kind='starter')
    assessment = paths.instructor_inputs / 'assessment' / ('a' * 64)
    assessment.mkdir(parents=True)
    (assessment / 'grade.py').write_text('pass')
    digest = WorkspaceBuilder(paths.workspaces).digest_instructor_tree(assessment).sha256
    for course in (FIRST, SECOND):
        state.register_bundle_assignment_release(
            assignment_id='lab-' + course, course_key=course, assignment_key='lab', release_id='v1',
            title='Example', starter_path=str(starter.path), starter_digest=starter.digest,
            starter_size_bytes=starter.compressed_bytes, assessment_path=str(assessment),
            assessment_digest=digest, runner_image='pilot-local:v1', rubric_version='v1',
            max_score=10, result_policy='after_deadline', due_at=DUE, ready=True)
    backups = tmp_path / 'backups'
    backups.mkdir(mode=0o700)
    return paths, state, courses, backups


@pytest.fixture
def school(tmp_path):
    return prepare(tmp_path)


def grant(state, course=FIRST, key=SHARED, days=1):
    return extend(state, course_key=course, assignment_id='lab-' + course, student_key=key,
                  actor=ACTOR, reason=REASON + course, due_at=DUE + timedelta(days=days), at=AT)


def records(state, course=FIRST):
    return history(state, course_key=course, assignment_id='lab-' + course)


def private(value):
    text = json.dumps(value, ensure_ascii=False)
    assert all(token not in text for token in (SINGLE, SHARED, ACTOR, REASON))


@pytest.mark.parametrize('action', ['archive', 'delete'])
def test_closure_erases_only_that_courses_grants_and_rechecks_preview(school, action):
    paths, state, courses, _ = school
    grant(state, key=SINGLE)
    grant(state, SECOND)
    other = records(state, SECOND)
    review = courses.privacy_archive_preview if action == 'archive' else courses.deletion_preview

    def close(expected):
        if action == 'archive':
            courses.set_status(FIRST, 'archived', expected_state=expected)
            return courses.archive_status(FIRST)
        return courses.delete_course(FIRST, confirm_course=FIRST, expected_state=expected)

    previous = review(FIRST)
    grant(state)
    with pytest.raises(platform_state.PlatformConflict):
        close(previous['expected_state'])
    assert len(records(state)) == 2
    current = review(FIRST)
    output = close(current['expected_state'])
    private([previous, current, output])
    assert output['cleanup_status'] == 'complete'
    assert not records(state) and records(state, SECOND) == other
    with state._connection() as db:
        assert db.execute('SELECT count(*) FROM ' + TABLE).fetchone()[0] == 1
        assert [r[0] for r in db.execute('SELECT student_key FROM platform_students')] == [SHARED]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    assert (REASON + FIRST).encode() not in paths.database.read_bytes()


def test_reset_keeps_class_extension_and_does_not_regrant_on_re_enrollment(school):
    paths, state, _, _ = school
    grant(state, SECOND)
    before = reset_course(paths, FIRST)
    grant(state)
    state.extend_bundle_deadline('lab-' + FIRST, course_key=FIRST, due_at=DUE + timedelta(hours=1),
                                 reason='Class change', actor=ACTOR, at=AT)
    with pytest.raises(ValueError, match='changed'):
        reset_course(paths, FIRST, apply=True, confirm_course=FIRST, expected_state=before['expected_state'])
    plan = reset_course(paths, FIRST)
    assert plan['counts'][TABLE] == 1
    completed = reset_course(paths, FIRST, apply=True, confirm_course=FIRST, expected_state=plan['expected_state'])
    private([plan, completed])
    assert completed['mode'] == 'reset_complete'
    with closing(sqlite3.connect(Path(completed['backup_directory']) / 'state.sqlite3')) as db:
        assert db.execute('SELECT COUNT(*) FROM ' + TABLE).fetchone()[0] == 2
    assert not records(state) and len(records(state, SECOND)) == 1
    sid = state.get_student_by_key(SHARED).id
    state.upsert_enrollment(student_id=sid, course_key=FIRST)
    with state._connection() as db:
        aid = 'lab-' + FIRST
        now = db.execute('SELECT due_at FROM bundle_assignment_releases WHERE assignment_id=?', (aid,)).fetchone()[0]
        assert effective_due(db, aid, sid, now) == utc_iso(DUE + timedelta(hours=1))
        assert db.execute('SELECT COUNT(*) FROM bundle_deadline_changes').fetchone()[0] == 1
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def health(paths, state, expected):
    with state._connection() as db:
        report = backup_health.observe(paths.root, db, datetime.now(timezone.utc))
    assert report['coverage'] == expected
    private([report, backup_health.read_marker(paths.root)])


def test_binding_to_current_backup_and_restore_without_disclosing_reasons(school):
    paths, state, _, backups = school
    prior = deployment_backup.create_snapshot(paths, backups)
    health(paths, state, 'current')
    grant(state)
    health(paths, state, 'publication_changed')
    saved = deployment_backup.create_snapshot(paths, backups)
    health(paths, state, 'current')
    state.extend_bundle_deadline('lab-' + FIRST, course_key=FIRST, due_at=DUE + timedelta(days=2),
                                 reason='Class change', actor=ACTOR, at=AT)
    health(paths, state, 'publication_changed')
    grant(state, days=3)
    grant(state, days=4)
    expected = records(state)
    latest = deployment_backup.create_snapshot(paths, backups)
    health(paths, state, 'current')
    reference = paths.root.rename(paths.root.with_name('reference'))
    for stale in (prior, saved):
        with pytest.raises(SnapshotCheckError) as err:
            deployment_backup.restore_snapshot(stale['archive'], paths.root, sha256=stale['sha256'],
                                               compare_data_root=reference)
        assert err.value.code == 'student_publication_mismatch'
        private(str(err.value))
        assert not paths.root.exists()
    deployment_backup.restore_snapshot(latest['archive'], paths.root, sha256=latest['sha256'],
                                       compare_data_root=reference)
    assert records(platform_state.PlatformStateStore(paths.database)) == expected


def test_old_backup_without_individual_table_is_valid_only_until_first_grant(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 28)
        paths, _, _, backups = prepare(tmp_path)
        prior = deployment_backup.create_snapshot(paths, backups)
    state = platform_state.PlatformStateStore(paths.database)
    args = dict(sha256=prior['sha256'], compare_data_root=paths.root)
    assert deployment_backup.rehearse_restore(prior['archive'], **args)['offline_checks_passed']
    grant(state)
    with pytest.raises(SnapshotCheckError) as err:
        deployment_backup.rehearse_restore(prior['archive'], **args)
    assert err.value.code == 'assignment_history_mismatch'
    private(str(err.value))


def test_restore_compares_exact_grants_even_when_class_deadline_is_the_same(school):
    paths, state, _, backups = school
    grant(state)
    saved = deployment_backup.create_snapshot(paths, backups)
    grant(state, days=2)
    reference = paths.root.rename(paths.root.with_name('reference'))
    with pytest.raises(SnapshotCheckError) as err:
        deployment_backup.restore_snapshot(saved['archive'], paths.root, sha256=saved['sha256'],
                                           compare_data_root=reference)
    assert err.value.code == 'assignment_history_mismatch'
    assert not paths.root.exists()
    private(str(err.value))


def test_missing_final_grant_cannot_invalidate_a_submission_receipt_silently(school):
    paths, state, _, backups = school
    changed = grant(state)
    at = DUE + timedelta(hours=1)
    state.create_device_authorization(authorization_id='device', device_code_hash='1' * 64,
                                      user_code_hmac='2' * 64, course_key=FIRST, device_label='Synthetic',
                                      expires_at=at + timedelta(minutes=5), at=at)
    state.approve_device_authorization(user_code_hmac='2' * 64, auth_subject='local:' + SHARED,
                                       course_key=FIRST, at=at)
    state.consume_device_authorization(device_code_hash='1' * 64, course_key=FIRST, session_id='test',
                                       token_family_id='family', access_token_hash='3' * 64,
                                       access_token_expires_at=at + timedelta(hours=1),
                                       refresh_token_hash='4' * 64, refresh_token_expires_at=at + timedelta(days=1), at=at)
    source = BundleStore(paths.bundles).create_from_directory(paths.root.parent / 'source', kind='submission')
    state.create_accepted_bundle_submission(
        submission_id='late-allowed', receipt_id='receipt', access_token_hash='3' * 64, course_key=FIRST,
        assignment_id='lab-' + FIRST, idempotency_key='test', request_hash='a' * 64, source_path=str(source.path),
        source_digest=source.digest, source_size_bytes=source.compressed_bytes, at=at)
    state.transition_bundle_submission('late-allowed', 'queued', at=at)
    state.transition_bundle_submission('late-allowed', 'running', at=at)
    state.record_bundle_graded_result('late-allowed', result_id='result', score=8, max_score=10, at=at)
    deployment_backup.create_snapshot(paths, backups)
    with state._write() as db:
        assert db.execute('SELECT due_at FROM bundle_submission_receipts').fetchone()[0] == changed['new_due_at']
        db.execute('DELETE FROM bundle_student_deadline_changes')
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    with pytest.raises(SnapshotCheckError) as err:
        deployment_backup.create_snapshot(paths, backups)
    assert err.value.code == 'student_deadline_history_invalid'
    private(str(err.value))


@pytest.mark.parametrize('defect', ['missing_table', 'other_course', 'broken_chain'])
def test_unusable_history_blocks_new_backups_and_reference_approval(school, defect):
    paths, state, _, backups = school
    grant(state, key=SINGLE)
    grant(state, key=SINGLE, days=2)
    prior = deployment_backup.create_snapshot(paths, backups)
    with state._write() as db:
        if defect == 'missing_table':
            db.execute('DROP TABLE ' + TABLE)
        elif defect == 'other_course':
            db.execute('DELETE FROM platform_enrollments WHERE course_key=? AND student_id='
                       '(SELECT id FROM platform_students WHERE student_key=?)', (FIRST, SINGLE))
        else:
            db.execute('DELETE FROM bundle_student_deadline_changes WHERE id=1')
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    for operation in (lambda: deployment_backup.create_snapshot(paths, backups),
                      lambda: deployment_backup.rehearse_restore(prior['archive'], sha256=prior['sha256'],
                                                                compare_data_root=paths.root)):
        with pytest.raises(SnapshotCheckError) as err:
            operation()
        assert err.value.code == 'student_deadline_history_invalid'
        private(str(err.value))
