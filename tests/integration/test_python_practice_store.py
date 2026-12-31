"""Private scratch work cannot replace a submission or survive erasure."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from autograde import python_practice_store as drafts
from autograde import course_deletion, course_privacy_archive
from autograde.assignment_admin import AssignmentAdminService
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.course_reset import reset_course
from autograde.platform_state import PlatformConflict
from autograde.restore_students import check_students
from test_course_reset import records  # noqa: F401


COURSE, OTHER = 'come2201', 'come3105'
REVISION = 'a' * 64
SOURCE = 'print("synthetic private 연습")\r\n'.encode()


@pytest.fixture
def room(records):
    paths, state, _ = records
    courses = CourseAdminService(state)
    configure_course_deletion(paths, courses, SimpleNamespace(invalidate=lambda _: None))
    for course, assignment in ((COURSE, 'practice'), (COURSE, 'second'), (OTHER, 'different')):
        state.register_bundle_assignment_release(
            assignment_id=assignment, course_key=course, assignment_key=assignment, release_id='v1',
            title='Synthetic practice', starter_path=str(paths.bundles / 'public.tar.gz'),
            starter_digest='a' * 64, starter_size_bytes=1, assessment_path=str(paths.instructor_inputs / 'example'),
            assessment_digest='b' * 64, runner_image='pilot-local:v1', rubric_version='v1', max_score=100,
            result_policy='immediate', environment_package='python-3.12', ready=True)
    return paths, state, courses, state.get_student_by_key('001').id


def test_version_compare_and_swap_and_revision_binding(room):
    _, state, _, sid = room
    scope = (COURSE, sid, 'practice', REVISION)
    updated = (COURSE, sid, 'practice', 'b' * 64)
    with state._write() as db:
        initial = drafts.save(db, *scope, 'none', SOURCE)
        assert set(initial) == {'version', 'saved_at'}
        assert drafts.metadata(db, COURSE, sid, {'practice': REVISION}) == {'practice': initial}
        assert drafts.metadata(db, COURSE, sid, {'practice': 'b' * 64}) == {}
        assert drafts.metadata(db, COURSE, sid, {'second': REVISION}) == {}
        assert drafts.metadata(db, COURSE, sid + 1, {'practice': REVISION}) == {}
        assert drafts.restore(db, *scope, initial['version']) == (initial, SOURCE)
        for wrong in ((OTHER, sid, 'practice', REVISION), (COURSE, sid + 1, 'practice', REVISION),
                      (COURSE, sid, 'second', REVISION), updated):
            with pytest.raises(PlatformConflict):
                drafts.restore(db, *wrong, initial['version'])
            with pytest.raises(PlatformConflict):
                drafts.delete(db, *wrong, initial['version'])
            with pytest.raises(PlatformConflict):
                drafts.save(db, *wrong, initial['version'], SOURCE)
        with pytest.raises(PlatformConflict):
            drafts.save(db, OTHER, sid, 'practice', REVISION, 'none', SOURCE)
        edited = drafts.save(db, *scope, initial['version'], b'print(2)')
        assert edited['version'] != initial['version']
        with pytest.raises(PlatformConflict):
            drafts.save(db, *scope, initial['version'], SOURCE)
        with pytest.raises(PlatformConflict):
            drafts.delete(db, *scope, initial['version'])
        replacement = drafts.save(db, *updated, 'none', SOURCE)
        assert drafts.metadata(db, COURSE, sid, {'practice': REVISION}) == {}
        assert db.execute("SELECT COUNT(*) FROM python_practice_drafts").fetchone()[0] == 1
        drafts.delete(db, *updated, replacement['version'])
        with pytest.raises(PlatformConflict):
            drafts.save(db, *updated, replacement['version'], SOURCE)
        assert not db.execute("SELECT 1 FROM python_practice_drafts").fetchone()
        assert not db.execute("SELECT 1 FROM bundle_submission_requests").fetchone()


def test_only_one_simultaneous_first_save_wins(room):
    _, state, _, sid = room

    def write(source):
        with state._write() as db:
            try:
                return drafts.save(db, COURSE, sid, 'practice', REVISION, 'none', source), source
            except PlatformConflict:
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        (winner,) = filter(None, pool.map(write, (SOURCE, b'print("different")')))
    with state._connection() as db:
        assert drafts.restore(db, COURSE, sid, 'practice', REVISION, winner[0]['version']) == winner


def test_damaged_copy_cannot_be_read_but_can_be_removed(room):
    _, state, _, sid = room
    scope = (COURSE, sid, 'practice', REVISION)
    with state._write() as db:
        for invalid in (b'', b'\x00', b'\xff', b'\xef\xbb\xbf#bad', b'a' * 32769):
            with pytest.raises(ValueError):
                drafts.save(db, *scope, 'none', invalid)
        meta = drafts.save(db, *scope, 'none', b'a' * 32768)
        db.execute('UPDATE python_practice_drafts SET source=?', (SOURCE,))
        with pytest.raises(PlatformConflict):
            drafts.restore(db, *scope, meta['version'])
        drafts.delete(db, *scope, meta['version'])


@pytest.mark.parametrize('operation', ('archive', 'delete', 'reset'))
def test_course_cleanup_erases_only_this_courses_copy(room, operation):
    paths, state, courses, sid = room
    with state._write() as db:
        drafts.save(db, COURSE, sid, 'practice', REVISION, 'none', SOURCE)
        shared = drafts.save(db, OTHER, sid, 'different', REVISION, 'none', b'print("keep")')
    if operation == 'archive':
        plan = courses.privacy_archive_preview(COURSE)
        courses.set_status(COURSE, 'archived', expected_state=plan['expected_state'])
        result = courses.archive_status(COURSE)
        assert not result['aggregate']['assignments']
    elif operation == 'delete':
        plan = courses.deletion_preview(COURSE)
        result = courses.delete_course(COURSE, confirm_course=COURSE, expected_state=plan['expected_state'])
    else:
        plan = reset_course(paths, COURSE)
        result = reset_course(paths, COURSE, apply=True, confirm_course=COURSE, expected_state=plan['expected_state'])
    if operation != 'archive':
        assert plan['counts']['python_practice_drafts'] == 1
    assert 'synthetic private' not in json.dumps([plan, result])
    with state._connection() as db:
        assert [r[0] for r in db.execute("SELECT course_key FROM python_practice_drafts")] == [OTHER]
        assert drafts.restore(db, OTHER, sid, 'different', REVISION, shared['version']) == (shared, b'print("keep")')
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_assignment_delete_is_transactional_and_restore_does_not_revive_private_code(room, monkeypatch):
    paths, state, _, sid = room
    admin = AssignmentAdminService(state, paths)
    ids = ['practice', 'second']
    for assignment in ids:
        with state._write() as db:
            drafts.save(db, COURSE, sid, assignment, REVISION, 'none', SOURCE)
        admin.archive_release(COURSE, assignment)
    plan = admin.preview_release_batch(COURSE, 'delete', ids)
    assert 'synthetic private' not in json.dumps(plan)
    original = admin._event

    def fail(db, course, draft_id, action, assignment_id):
        if assignment_id == 'second':
            raise RuntimeError('simulated audit failure')
        return original(db, course, draft_id, action, assignment_id)

    with monkeypatch.context() as patch:
        patch.setattr(admin, '_event', fail)
        with pytest.raises(RuntimeError, match='simulated audit'):
            admin.apply_release_batch(COURSE, 'delete', ids, plan['fingerprint'])
    with state._connection() as db:
        assert len(drafts.metadata(db, COURSE, sid, dict.fromkeys(ids, REVISION))) == 2
    admin.apply_release_batch(COURSE, 'delete', ids, plan['fingerprint'])
    admin.restore_release(COURSE, 'practice')
    with state._connection() as db:
        assert not db.execute("SELECT 1 FROM python_practice_drafts").fetchone()


def test_upgrade_installs_missing_schema_and_erasure_guards(room):
    _, state, _, _ = room
    with state._write() as db:
        db.execute("DROP TRIGGER erase_deleted_python_practice")
        db.execute("DROP TABLE python_practice_drafts")
    CourseAdminService(state)
    with state._connection() as db:
        guards = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
        assert {'privacy_closed_insert_python_practice_drafts', 'course_deleted_insert_python_practice_drafts',
                'erase_deleted_python_practice'} <= guards


def test_old_backup_cannot_undo_a_save_or_resurrect_a_deleted_copy(room):
    _, state, _, sid = room
    scope = COURSE, sid, 'practice', REVISION
    with state._connection() as live, closing(sqlite3.connect(':memory:')) as saved:
        saved.row_factory = sqlite3.Row
        live.backup(saved)
        saved.executescript("DROP TRIGGER erase_deleted_python_practice; DROP TABLE python_practice_drafts")
        check_students(saved, live)
        with state._write() as db:
            initial = drafts.save(db, *scope, 'none', SOURCE)
        with pytest.raises(SnapshotCheckError) as stale:
            check_students(saved, live)
        assert stale.value.code == 'practice_draft_mismatch'
        live.backup(saved)
        check_students(saved, live)
        with state._write() as db:
            drafts.delete(db, *scope, initial['version'])
        with pytest.raises(SnapshotCheckError) as deleted:
            check_students(saved, live)
        assert deleted.value.code == 'practice_draft_mismatch'
        assert 'synthetic private' not in str(deleted.value)


@pytest.mark.parametrize('cleanup', [course_deletion, course_privacy_archive])
def test_erase_preview_tracks_updates_without_reading_python_code(room, cleanup):
    _, state, courses, sid = room
    scope = COURSE, sid, 'practice', REVISION
    with state._write() as db:
        first = drafts.save(db, *scope, 'none', SOURCE)
    with state._connection() as db:
        db.set_authorizer(lambda op, table, name, *_:
                          sqlite3.SQLITE_DENY if op == sqlite3.SQLITE_READ and
                          (table, name) == ('python_practice_drafts', 'source') else sqlite3.SQLITE_OK)
        rows = cleanup._targets(db, COURSE)['python_practice_drafts']
        assert len(rows) == 1 and 'source' not in rows[0]
    old = cleanup.preview(courses, COURSE)['expected_state']
    with state._write() as db:
        drafts.save(db, *scope, first['version'], b'print(2)')
    assert cleanup.preview(courses, COURSE)['expected_state'] != old
