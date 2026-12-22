"""A closed course must leave neither report content nor replayable export handles."""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from autograde import lab_reports, report_git
from autograde.course_deletion_runtime import configure_course_deletion
from autograde.platform_service import StudentPlatformService
from autograde.platform_state import PlatformConflict, PlatformNotFound
from autograde.student_privacy import POLICY_VERSION
from test_python_web_submission import (
    API, COURSE, DETAIL, KEY, RELEASE, ROSTER_PASSWORD, SOURCE, classroom, encode,
    form, grant, login, open_session, publish as raw_publish, read, submit,
)


@pytest.fixture
def publish(raw_publish, tmp_path):
    # The web-submission fixture normally points outside managed storage.
    # Exercise the actual deletion planner, which rejects external paths.
    assessment = tmp_path / 'data' / 'instructor-inputs' / 'test' / 'assessment'
    return lambda **kw: raw_publish(assessment_path=str(assessment), **kw)


def _enable(state, course, assignment):
    fields = lab_reports.setting(state, course, assignment)['blocks']
    lab_reports.configure(state, course, assignment, enabled=True, version=0,
                          blocks=fields, actor='teacher')


@pytest.fixture
def room(classroom):
    configure_course_deletion(classroom.admin.paths, classroom.portal.courses,
                              SimpleNamespace(invalidate=lambda _: None))
    _enable(classroom.admin.state, COURSE, RELEASE)
    classroom.cookies = login(classroom.portal)
    return classroom


def _save(room, text, path=DETAIL, *, submission_id=None):
    csrf = read(room, path)['csrf']
    result = submit(room, dict(csrf=csrf, action='load'), path=path + '/report')
    assert result.status == 200, result.body
    current = result.body['result']
    blocks = current['blocks']
    blocks[0].update(markdown=text, evidence=dict(
        kind='browser', source='print(input())', stdin='private run', stdout='private run'))
    if submission_id:
        blocks[1]['evidence'] = dict(kind='submission', submission_id=submission_id)
    response = submit(room, dict(csrf=csrf, action='save', base=current['head'],
                                template_version='1', blocks=encode(json.dumps(blocks).encode())),
                      path=path + '/report')
    assert response.status == 200, response.body
    return dict(csrf=csrf, action='export', commit=response.body['result']['commit'])


def _second_course(room):
    """The same student and even identical Git blobs can belong to another class."""
    state, course, assignment = room.admin.state, 'come3105', 'exercise-two'
    original = state.get_bundle_assignment(RELEASE)
    state.register_bundle_assignment_release(
        course_key=course, assignment_id=assignment, assignment_key='exercise', release_id='v1',
        title='Other lab', starter_path=original.starter_path, starter_digest=original.starter_digest,
        starter_size_bytes=original.starter_size_bytes, assessment_path=original.assessment_path,
        assessment_digest=original.assessment_digest, runner_image=original.runner_image,
        rubric_version=original.rubric_version, environment_package='python-3.12', ready=True,
        max_score=4, result_policy='immediate')
    service = StudentPlatformService(state=state, course_key=course, server_secret=b't' * 32,
                                     public_base_url=API, bundle_store=room.service.bundle_store)
    room.portal.services[course] = service
    state.upsert_enrollment(student_id=state.get_student_by_key(KEY).id, course_key=course)
    service.set_student_password(student_key=KEY, password=ROSTER_PASSWORD)
    room.cookies = open_session(room.portal, KEY, False)
    _enable(state, course, assignment)
    path = f'/student/api/course/{course}/assignments/{assignment}'
    return _save(room, 'Other course only', path)


def _preview(courses, operation):
    review = courses.deletion_preview if operation == 'delete' else courses.privacy_archive_preview
    return review(COURSE)['expected_state']


def _close(courses, operation, expected):
    if operation == 'delete':
        return courses.delete_course(COURSE, confirm_course=COURSE, expected_state=expected)
    courses.set_status(COURSE, 'archived', expected_state=expected)
    return courses.archive_status(COURSE)


@pytest.mark.parametrize('operation', ['archive', 'delete'])
def test_erases_all_report_versions_and_git_objects_only_in_closing_course(room, operation):
    state, courses = room.admin.state, room.portal.courses
    other = _second_course(room)
    sid = state.get_student_by_key(KEY).id
    with state._write() as db:
        db.execute('INSERT INTO student_privacy_consents VALUES(?,?,?,?,?,?)',
                   (COURSE, sid, 'granted', POLICY_VERSION, 1, 'now'))
    _save(room, 'Private earlier version')
    grant(room)
    submission = submit(room, form(room))
    assert submission.status == 202
    submission_id = submission.body['result']['submission_id']
    state.transition_bundle_submission(submission_id, 'queued')
    state.transition_bundle_submission(submission_id, 'running')
    state.record_bundle_graded_result(submission_id, result_id='result_01', score=3, max_score=4)
    state.publish_bundle_result(submission_id)
    _save(room, 'Private later version', submission_id=submission_id)
    attached = lab_reports.inspect_report(state, COURSE, RELEASE, sid)['blocks'][1]['evidence']
    assert attached['source'] == SOURCE.decode() and attached['score'] == 3
    room.cookies = login(room.portal, key='990002')
    export = _save(room, 'Private nonconsenting student')
    assert submit(room, export, path=DETAIL + '/report').status == 200
    with state._connection() as db:
        scopes = [r[0] for r in db.execute(
            'SELECT scope FROM lab_report_revisions WHERE course_key=?', (COURSE,))]
        assert len(scopes) == 3 and len(set(scopes)) == 2
        survivor = db.execute('SELECT scope FROM lab_report_revisions WHERE course_key=?',
                              ('come3105',)).fetchone()[0]
        assert survivor not in scopes
        surviving_files = report_git.read(db, survivor, other['commit'])
        assert b'Other course only' in surviving_files['report.md']

    result = _close(courses, operation, _preview(courses, operation))
    assert result['cleanup_status'] == 'complete'
    if operation == 'archive':
        assert result['aggregate']['assignments'] == []
    with state._connection() as db:
        for table in ('lab_report_templates', 'lab_report_revisions'):
            assert [r[0] for r in db.execute(f'SELECT course_key FROM {table}')] == ['come3105']
        assert {r[0] for r in db.execute('SELECT DISTINCT scope FROM lab_report_objects')} == {survivor}
        assert report_git.read(db, survivor, other['commit']) == surviving_files
        assert not db.execute('SELECT 1 FROM bundle_submission_requests WHERE submission_id=?',
                              (submission_id,)).fetchone()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        journal = 'admin_course_deletions' if operation == 'delete' else 'admin_course_privacy_archives'
        log = json.dumps(dict(db.execute(f'SELECT * FROM {journal} WHERE course_key=?', (COURSE,)).fetchone()))
        for private in [*scopes, 'Private ', 'private run', export['commit'], submission_id]:
            assert private not in log
    assert submit(room, export, path=DETAIL + '/report').status in (401, 403, 404)
    with pytest.raises(PlatformNotFound):
        lab_reports.inspect_report(state, COURSE, RELEASE, sid)
    assert lab_reports.inspect_report(state, 'come3105', 'exercise-two', sid)['commit'] == other['commit']


@pytest.mark.parametrize('operation', ['archive', 'delete'])
def test_late_save_invalidates_preview_and_failed_closure_preserves_every_version(room, operation):
    state, courses = room.admin.state, room.portal.courses
    first = _save(room, 'Original text')
    stale = _preview(courses, operation)
    last = _save(room, 'Changed after preview')
    with pytest.raises(PlatformConflict, match='변경'):
        _close(courses, operation, stale)
    journal = 'admin_course_deletions' if operation == 'delete' else 'admin_course_privacy_archives'
    with state._write() as db:
        db.execute(f"CREATE TRIGGER fail_closure BEFORE INSERT ON {journal} "
                   "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='synthetic failure'):
        _close(courses, operation, _preview(courses, operation))
    assert courses.get_course(COURSE)['status'] == 'active'
    for form in (first, last):
        assert submit(room, form, path=DETAIL + '/report').status == 200
