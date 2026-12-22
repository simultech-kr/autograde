import hashlib
import json
import sqlite3
from types import SimpleNamespace

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.course_deletion_files import CourseFilePlan
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore
from autograde.rubric_engine import RubricConflict
from autograde.rubric_store import RubricStore
from autograde.settings import AppPaths


@pytest.mark.parametrize('change', ['none', 'worker', 'socket', 'missing', 'unknown'])
def test_pending_cleanup_only_completes_for_the_original_worker(tmp_path, monkeypatch, change):
    paths = AppPaths.from_value(tmp_path / 'data').ensure()
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    old_socket = '/private/tmp/worker.sock'
    context = {'required': True, 'socket_digest': hashlib.sha256(old_socket.encode()).hexdigest(),
               'worker_instance': 'a' * 24 if change != 'unknown' else None}
    with state._write() as db:
        db.execute('INSERT INTO admin_course_deletions VALUES(?,?,?,?,?)',
            ('job1', 'removed', '2026-10-28', json.dumps({'remote_cleanup_required': True,
              'remote_cleanup_context': context}), 'pending'))
    calls = []
    from autograde import learning_runtime
    monkeypatch.setattr(learning_runtime, 'runtime_identity', lambda _: ('b' if change == 'worker' else 'a') * 24)
    monkeypatch.setattr(learning_runtime, 'cancel_course', lambda socket, key, **kw:
        calls.append((socket, key)) or {'cleanup_verified': True})
    class Registry:
        def invalidate(self, key):
            pass
    socket = None if change == 'missing' else '/private/tmp/new.sock' if change == 'socket' else old_socket
    configure_course_deletion(paths, courses, Registry(), socket)
    with state._connection() as db:
        status = db.execute('SELECT cleanup_status FROM admin_course_deletions').fetchone()[0]
    assert status == ('complete' if change == 'none' else 'pending')
    assert bool(calls) == (change == 'none')


def test_file_only_pending_cleanup_does_not_need_a_linux_worker(tmp_path):
    paths = AppPaths.from_value(tmp_path / 'data').ensure()
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    with state._write() as db:
        db.execute('INSERT INTO admin_course_deletions VALUES(?,?,?,?,?)',
            ('job1', 'removed', '2026-10-28', json.dumps({'remote_cleanup_required': False}), 'pending'))
    class Registry:
        def invalidate(self, key):
            assert key == 'removed'
    configure_course_deletion(paths, courses, Registry())
    with state._connection() as db:
        assert db.execute('SELECT cleanup_status FROM admin_course_deletions').fetchone()[0] == 'complete'


def configured(paths):
    courses = CourseAdminService(PlatformStateStore(paths.database))
    configure_course_deletion(paths, courses, SimpleNamespace(invalidate=lambda key: None))
    return courses


def delete(courses):
    plan = courses.deletion_preview('come2201')
    return courses.delete_course('come2201', confirm_course='come2201', expected_state=plan['expected_state'])


@pytest.mark.parametrize('interrupted', ['files', 'rubric', 'checkpoint'])
def test_direct_delete_retries_erasure_after_commit_and_preserves_other_course(tmp_path, monkeypatch, interrupted):
    from autograde import course_privacy_archive, course_privacy_files

    paths = AppPaths(tmp_path / 'school').ensure()
    courses = configured(paths)
    EnrollmentAdminService(courses.state, b's' * 32).add_student(
        'come2201', student_key='only-here', name='Synthetic', password='123456')
    exports = paths.cache / 'instructor-submission-downloads'
    exports.mkdir()
    cache = exports / ('d' * 64 + '.zip')
    cache.write_bytes(b'synthetic cached submission')
    rubric = RubricStore(paths.root / 'rubric-catalog.sqlite3')
    rubric.initialize()
    with rubric._connect() as db:
        for key in ('come2201', 'come3105'):
            db.execute("INSERT INTO source_receipts VALUES(?,'sub','assignment','digest','files')", (key,))

    def unavailable(*args):
        if interrupted == 'files':
            args[0]._unlock()  # simulate exit after commit, before physical cleanup
        raise OSError('synthetic interruption')

    with monkeypatch.context() as patch:
        if interrupted == 'files':
            patch.setattr(CourseFilePlan, 'purge', unavailable)
        elif interrupted == 'rubric':
            patch.setattr(course_privacy_files, '_cleanup_rubric', unavailable)
        else:
            patch.setattr(course_privacy_archive, 'checkpoint_erasure', unavailable)
        result = delete(courses)
        assert result['cleanup_status'] == 'pending'
        assert not cache.exists()
        with pytest.raises(PlatformNotFound):
            courses.state.get_student_by_key('only-here')
        with pytest.raises(RubricConflict, match='파기'):
            with rubric.privacy_guard('come2201'):
                pytest.fail('pending deletion must already block new evidence')
        if interrupted != 'files':
            # Starting the service without fixing the cause must keep the job open.
            assert configured(paths).deletion_history()[0]['cleanup_status'] == 'pending'

    restarted = configured(paths)
    assert restarted.deletion_history()[0]['cleanup_status'] == 'complete'
    assert not list((paths.root / '.course-deletions').iterdir())
    assert not cache.exists()
    with rubric._connect() as db:
        assert [row[0] for row in db.execute('SELECT course_key FROM source_receipts')] == ['come3105']
        with pytest.raises(sqlite3.IntegrityError, match='course_privacy_closed'):
            db.execute("INSERT INTO source_receipts VALUES('come2201','late','assignment','digest','files')")
    with rubric.privacy_guard('come3105'):
        pass
    assert configured(paths).deletion_history() == restarted.deletion_history()


def test_first_rubric_catalog_created_after_deletion_still_checks_platform_tombstone(tmp_path):
    paths = AppPaths(tmp_path / 'school').ensure()
    assert delete(configured(paths))['cleanup_status'] == 'complete'
    store = RubricStore(paths.root / 'rubric-catalog.sqlite3')
    store.initialize()
    with pytest.raises(RubricConflict, match='파기'):
        with store.privacy_guard('come2201'):
            pytest.fail('a newly created catalog must not revive a deleted course')


def test_direct_delete_rolls_back_identity_and_export_cache_together(tmp_path):
    paths = AppPaths(tmp_path / 'school').ensure()
    courses = configured(paths)
    EnrollmentAdminService(courses.state, b's' * 32).add_student(
        'come2201', student_key='only-here', name='Synthetic', password='123456')
    cache = paths.cache / 'instructor-submission-downloads' / ('e' * 64 + '.zip')
    cache.parent.mkdir()
    cache.write_bytes(b'synthetic cache')
    with pytest.raises(PlatformConflict, match='자료 정리'):
        delete(CourseAdminService(courses.state))
    with courses.state._write() as db:
        db.execute("CREATE TRIGGER reject_deletion BEFORE INSERT ON admin_course_deletions "
                   "BEGIN SELECT RAISE(ABORT,'synthetic rollback'); END")
    with pytest.raises(sqlite3.IntegrityError, match='synthetic rollback'):
        delete(courses)
    assert cache.read_bytes() == b'synthetic cache'
    assert courses.state.get_student_by_key('only-here')
    assert courses.is_active('come2201')
    assert courses.deletion_history() == []
