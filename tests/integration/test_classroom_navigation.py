"""Classroom bookmarks, fallback and authenticated re-entry over the HTTP boundary."""
import base64
from datetime import datetime, timedelta, timezone

import pytest

from autograde.classroom_commands import ClassroomCommands
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_state import PlatformAccessDenied, utc_iso
from test_course_portal import cookie, portal, request
from test_instructor_submission_review import AUTH
from test_instructor_web_api import PASSWORD, ROOT, api, read


ROOM = '/courses/come3105/instructor/classroom'
ENTRY = ROOT + '/entry'
SNAPSHOT = ROOT + '/courses/come3105/classroom'
TARGET = '/app/classroom?course_key=come3105'
TASK = 'asn_come3105'


def entry(api, task=TASK, *, course='come3105', **options):
    return read(api, ENTRY, screen='classroom', course_key=course, assignment_id=task, **options)


def assert_denied(response, expected=400):
    status, headers, _ = response
    assert status == expected
    assert headers['Cache-Control'] == 'no-store'
    assert 'Location' not in headers


def test_classroom_bookmark_follows_current_course_policy_and_explicit_fallback(api):
    env, web = api
    selected = ROOM + '?assignment_id=' + TASK
    enabled = {'come2201'}
    web.next_ui_policy = lambda: frozenset(enabled)

    status, headers, body = request(env[0], selected, authorization=AUTH)
    assert status == 200 and b'data-classroom-enhancement' in body
    session = cookie(headers)
    assert read(api, SNAPSHOT, session=session, assignment_id=TASK)[2]['selected_assignment_id'] == TASK
    enabled.add('come3105')
    status, headers, _ = request(env[0], selected, authorization=AUTH, cookie=session)
    assert status == 303 and headers['Location'] == TARGET + '&assignment_id=' + TASK
    assert headers['Cache-Control'] == 'no-store'
    status, _, body = request(env[0], selected + '&legacy=1', authorization=AUTH, cookie=session)
    assert status == 200 and b'data-classroom-enhancement' in body
    enabled.clear()
    status, _, body = request(env[0], selected, authorization=AUTH, cookie=session)
    assert status == 200 and b'data-classroom-enhancement' in body


def test_classroom_bookmark_and_entry_reject_ambiguous_or_unrelated_parameters(api):
    for path in (ROOM + '?', ENTRY + '?screen=classroom&course_key=come3105&'):
        for query in ('assignment_id=', 'assignment_id=//host', 'assignment_id=bad%2Fpath',
                      'assignment_id=' + 'z' * 129, 'assignment_id=asn_come3105&%61ssignment_id=asn_come2201',
                      'assignment_id=asn_come3105&student_key=20260001', 'legacy=1&legacy=1', 'legacy=true'):
            assert_denied(request(api[0][0], path + query, authorization=AUTH))
    for query in ('screen=classroom&assignment_id=' + TASK,
                  'screen=classroom&course_key=come3105&course_key=come2201',
                  'screen=results&screen=classroom', 'screen=classroom&legacy=1'):
        assert_denied(request(api[0][0], ENTRY + '?' + query, authorization=AUTH))
    # A valid results-only filter must not enter the classroom.
    assert_denied(entry(api, case_filter='precheck'))
    assert_denied(entry(api, student='20260001'))


def test_classroom_entry_establishes_browser_state_without_replacing_authentication(api):
    assert_denied(entry(api, authorization=None), 401)
    assert_denied(read(api, SNAPSHOT, assignment_id=TASK), 403)
    status, headers, _ = entry(api)
    assert status == 303 and headers['Location'] == TARGET + '&assignment_id=' + TASK
    assert all(flag in headers['Set-Cookie'] for flag in ('Path=/', 'Secure', 'HttpOnly', 'SameSite=Strict'))
    session = cookie(headers)
    assert_denied(entry(api, authorization=None, session=session), 401)
    assert_denied(read(api, SNAPSHOT, authorization=None, session=session), 401)
    status, headers, snapshot = read(api, SNAPSHOT, session=session, assignment_id=TASK)
    assert status == 200 and snapshot['selected_assignment_id'] == TASK
    assert 'Set-Cookie' not in headers
    assert_denied(read(api, SNAPSHOT, session='autograde_instructor_web=bad', assignment_id=TASK), 403)


def test_classroom_entry_rechecks_course_and_current_bundle_visibility(api):
    session = cookie(entry(api)[1])
    for task in ('asn_come2201', 'missing', 'invalid.id', 'bad~id'):
        rejected = entry(api, task, session=session)
        assert_denied(rejected)
        assert rejected[2]['error']['code'] == 'invalid_return_target'
        assert 'Set-Cookie' not in rejected[1]
    assert entry(api, 'asn_come2201', course='come2201', session=session)[0] == 303
    state = api[1].courses.state
    for active, ready in ((False, True), (True, False)):
        state.set_bundle_assignment_availability(TASK, course_key='come3105', active=active, ready=ready)
        assert_denied(entry(api, session=session))
        assert_denied(read(api, SNAPSHOT, session=session, assignment_id=TASK), 404)
    state.set_bundle_assignment_availability(TASK, course_key='come3105', ready=True)
    assert entry(api, session=session)[0] == 303


def test_classroom_entry_does_not_expose_scheduled_bundle(api):
    state = api[1].courses.state
    original = state.get_bundle_assignment(TASK)
    shared = {name: getattr(original, name) for name in (
        'course_key', 'starter_path', 'starter_digest', 'starter_size_bytes', 'assessment_path',
        'assessment_digest', 'runner_image', 'rubric_version', 'max_score', 'result_policy')}
    state.register_bundle_assignment_release(
        **shared, assignment_id='future', assignment_key='future', title='Scheduled task',
        release_id='v1', ready=True, opens_at=datetime.now(timezone.utc) + timedelta(days=1))
    session = cookie(entry(api)[1])
    assert_denied(entry(api, 'future', session=session))
    assert_denied(read(api, SNAPSHOT, session=session, assignment_id='future'), 404)


@pytest.mark.parametrize('planned', [False, True])
def test_classroom_git_entry_and_ide_requests_share_the_same_opening_rules(api, planned):
    state = api[1].courses.state
    opening = datetime.now(timezone.utc) + timedelta(days=1) if planned else None
    task = state.register_assignment(
        assignment_id='git-lab', student_id=state.get_student_by_key('20260001').id, course_key='come3105',
        assignment_key='git-task', release_id='v1', github_repository_id=1234, repository_owner='example',
        repository_name='lab', clone_url='https://github.com/example/lab.git', submission_mode='branch',
        target_ref='main', result_policy='immediate', assessment_path='/private/assessment',
        assessment_digest='a' * 64, runner_image='pilot-local:v1', rubric_version='v1', max_score=10, ready=planned,
        opens_at=opening)
    session = cookie(entry(api)[1])
    assert_denied(entry(api, 'git-lab', session=session))
    assert_denied(read(api, SNAPSHOT, session=session, assignment_id='git-lab'), 404)
    with state._connection() as db:
        params = (db, 'come3105', task.student_id, task.assignment_id)
        with pytest.raises(PlatformAccessDenied):
            ClassroomCommands.require_assignment(*params, utc_iso())
        if planned:
            ClassroomCommands.require_assignment(*params, utc_iso(opening))
            return

    state.set_assignment_availability('git-lab', course_key='come3105', ready=True)
    with state._connection() as db:
        ClassroomCommands.require_assignment(db, 'come3105', task.student_id, task.assignment_id, utc_iso())
    status, headers, _ = entry(api, 'git-lab')
    assert status == 303 and headers['Location'] == TARGET + '&assignment_id=git-lab'
    session = cookie(headers)
    assert read(api, SNAPSHOT, session=session, assignment_id='git-lab')[2]['selected_assignment_id'] == 'git-lab'
    state.set_assignment_availability('git-lab', course_key='come3105', active=False)
    assert_denied(entry(api, 'git-lab', session=session))
    assert_denied(read(api, SNAPSHOT, session=session, assignment_id='git-lab'), 404)


def test_personal_classroom_links_recheck_grant_before_resolving_task(api, tmp_path):
    identities = InstructorIdentityStore(tmp_path / 'instructors.sqlite3')
    identities.initialize()
    identities.create('teacher', 'Test instructor', 'instructor', PASSWORD)
    identities.set_grant('teacher', 'come3105', allowed=True)
    api[1].identities = identities
    auth = 'Basic ' + base64.b64encode(('teacher:' + PASSWORD).encode()).decode()
    status, headers, _ = entry(api, authorization=auth)
    assert status == 303
    session = cookie(headers)
    for task in ('asn_come2201', 'missing'):
        assert_denied(entry(api, task, course='come2201', authorization=auth, session=session), 404)
    identities.set_grant('teacher', 'come3105', allowed=False)
    assert_denied(entry(api, authorization=auth, session=session), 404)
    # The grant change invalidates the original signed browser state. Even a
    # freshly bound session must not recover data for the revoked course.
    assert_denied(read(api, SNAPSHOT, authorization=auth, session=session, assignment_id=TASK), 403)
    current = cookie(read(api, ROOT + '/classroom/bootstrap', authorization=auth)[1])
    assert_denied(read(api, SNAPSHOT, authorization=auth, session=current, assignment_id=TASK), 404)
    for suffix in ('', '&legacy=1'):
        assert_denied(request(api[0][0], ROOM + '?assignment_id=' + TASK + suffix,
                              authorization=auth, cookie=session), 404)
