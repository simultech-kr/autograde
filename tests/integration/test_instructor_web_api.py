"""Read-only instructor API contracts, real HTTP, auth, and snapshot semantics."""
import base64
from datetime import datetime, timedelta, timezone
import json
from urllib.parse import urlencode

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.domain import utc_iso
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_results_query import CourseResultsQuery
from autograde.instructor_web import InstructorWeb
from autograde.platform_auth import sign_browser_value
from test_course_portal import portal, request, cookie, SECRET, WEB
from test_instructor_submission_review import AUTH
from test_submission_timeline import scenario, grade


ROOT = '/instructor/api/v1'
RESULTS = ROOT + '/courses/come3105/results'
PASSWORD = 'synthetic-next-instructor-password'


@pytest.fixture
def api(portal):
    service = portal[2]['come3105']
    web = InstructorWeb(CourseAdminService(service.state), EnrollmentAdminService(service.state, SECRET), None,
                        authorize=service._authorize_instructor, secret=SECRET, web_url=WEB,
                        next_ui_policy=lambda: frozenset({'come3105', 'come2201'}))
    portal[3].instructor = web
    return portal, web


def read(api, path=RESULTS, *, authorization=AUTH, session=None, **query):
    suffix = '?' + urlencode(query) if query else ''
    status, headers, content = request(api[0][0], path + suffix, authorization=authorization, cookie=session)
    return status, headers, json.loads(content) if content else None


def assert_json(status, headers, payload, expected=200):
    assert status == expected, payload
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Type'].startswith('application/json')
    assert payload['contract_version'] == '1'
    assert payload['request_id'] == headers['X-Request-ID']
    assert len(payload['request_id']) == 32 and payload['server_time']


def test_entry_basic_cookie_not_login_safe_redirect_and_bootstrap(api):
    missing = read(api, ROOT + '/entry', authorization=None)
    assert_json(*missing, expected=401)
    assert missing[1]['WWW-Authenticate'].startswith('Basic realm=')
    status, headers, _ = request(api[0][0], ROOT + '/entry?screen=results&course_key=come3105', authorization=AUTH)
    assert status == 303 and headers['Location'] == '/app?course_key=come3105'
    assert headers['Cache-Control'] == 'no-store' and headers['X-Request-ID']
    assert all(value in headers['Set-Cookie'] for value in ('Path=/', 'Secure', 'HttpOnly', 'SameSite=Strict'))
    session = cookie(headers)
    assert read(api, ROOT + '/bootstrap', authorization=None, session=session)[0] == 401
    status, headers, data = read(api, ROOT + '/bootstrap', session=session)
    assert_json(status, headers, data)
    assert data['principal'] == {'id': 'shared', 'display_name': '공유 교수자', 'mode': 'shared'}
    assert len(data['csrf']) == 43 and data['capabilities'] == ['results.read', 'results.guidance', 'results.activity']
    assert {c['course_key'] for c in data['courses']} == {'come3105', 'come2201'}
    assert {c['course_key'] for c in read(api, ROOT + '/courses')[2]['courses']} == {'come3105', 'come2201'}
    assert AUTH not in json.dumps(data) and 'password' not in json.dumps(data)
    for query in ({'next': 'https://attacker.invalid'}, {'return_to': '//attacker.invalid'},
                  {'screen': 'https://attacker.invalid'}, {'course_key': '//attacker.invalid'},
                  {'course_key': 'come3105\r\nLocation: https://attacker.invalid'}):
        rejected = read(api, ROOT + '/entry', **query)
        # Unknown fields/control characters may be rejected by the HTTP parser
        # before the application contract; either boundary must fail closed.
        assert rejected[0] == 400 and rejected[1]['Cache-Control'] == 'no-store'
        assert 'error' in rejected[2]
        assert 'Location' not in rejected[1]
    assert read(api, ROOT + '/entry', course_key='missing')[0] == 404
    assert read(api, ROOT + '/entry', screen='results', course_key='come3105', assignment_id='lab-01')[1]['Location'] == '/app?course_key=come3105&assignment_id=lab-01'
    for target in ({'assignment_id': 'lab-01'}, {'course_key': 'come3105', 'assignment_id': '//host'},
                   {'screen': 'classroom', 'course_key': 'come3105', 'assignment_id': 'lab-01'}):
        assert read(api, ROOT + '/entry', **target)[0] == 400
    # Read APIs authenticate Basic every time; no signed cookie can replace it.
    forged = 'autograde_instructor_web=' + sign_browser_value(SECRET, 'instructor-web',
        {'sid': 's' * 43, 'csrf': 'c' * 43}, lifetime_seconds=3600)
    assert read(api, authorization=None, session=forged)[0] == 401
    assert 'Set-Cookie' not in read(api, session=session)[1]


def test_disabled_by_default_every_request_rollback_and_get_only(api):
    portal, web = api
    web.next_ui_policy = lambda: frozenset()
    for path in (ROOT + '/entry', ROOT + '/bootstrap', ROOT + '/courses', RESULTS):
        disabled = read(api, path)
        assert_json(*disabled, expected=404)
        assert disabled[2]['error']['code'] == 'next_ui_disabled'
    default = InstructorWeb(web.courses, web.students, None, authorize=web.authorize, secret=SECRET, web_url=WEB)
    assert default.request('GET', ROOT + '/bootstrap', {}, {}, authorization=AUTH).body['error']['code'] == 'next_ui_disabled'
    allowed = {'come3105'}
    web.next_ui_policy = lambda: frozenset(allowed)
    session = cookie(read(api, ROOT + '/bootstrap')[1])
    assert read(api, session=session)[0] == 200
    assert read(api, RESULTS.replace('come3105', 'come2201'))[0] == 404
    allowed.clear()
    assert read(api, session=session)[2]['error']['code'] == 'next_ui_disabled'
    allowed.add('come3105')
    status, headers, body = request(portal[0], RESULTS, method='POST', authorization=AUTH,
                                    cookie=session, origin=WEB, data={})
    assert status == 405 and headers['Cache-Control'] == 'no-store'
    assert json.loads(body)['error']['code'] == 'method_not_allowed'
    assert headers['Allow'] == 'GET'
    # Internal callers receive the same safe denial for all unsupported methods.
    for method in ('PUT', 'PATCH', 'DELETE'):
        response = web.request(method, RESULTS, {}, {}, authorization=AUTH)
        assert response.status == 405 and response.body['error']['code'] == 'method_not_allowed'


def test_personal_acl_revocation_disable_and_password_change(api, tmp_path):
    identities = InstructorIdentityStore(tmp_path / 'next-identities.sqlite3')
    identities.initialize()
    identities.create('teacher', 'Scoped professor', 'instructor', PASSWORD)
    identities.set_grant('teacher', 'come3105', allowed=True)
    api[1].identities = identities
    auth = 'Basic ' + base64.b64encode(('teacher:' + PASSWORD).encode()).decode()
    status, headers, bootstrap = read(api, ROOT + '/bootstrap', authorization=auth)
    assert_json(status, headers, bootstrap)
    assert bootstrap['principal']['mode'] == 'personal'
    assert bootstrap['principal']['caption'] == 'Scoped professor · 담당 교수자'
    assert 'username' not in bootstrap['principal']
    classroom = read(api, ROOT + '/classroom/bootstrap', authorization=auth)
    assert_json(*classroom)
    assert classroom[2]['principal'] == bootstrap['principal']
    assert [c['course_key'] for c in bootstrap['courses']] == ['come3105']
    session = cookie(headers)
    assert read(api, RESULTS.replace('come3105', 'come2201'), authorization=auth, session=session)[0] == 404
    assert read(api, ROOT + '/entry', authorization=auth, course_key='come2201')[0] == 404
    identities.set_grant('teacher', 'come3105', allowed=False)
    assert read(api, authorization=auth, session=session)[0] == 404
    identities.set_active('teacher', False)
    denied = read(api, ROOT + '/bootstrap', authorization=auth, session=session)
    assert_json(*denied, expected=401)
    assert 'Autograde personal instructor' in denied[1]['WWW-Authenticate']
    identities.set_active('teacher', True)
    identities.set_grant('teacher', 'come3105', allowed=True)
    identities.set_password('teacher', PASSWORD + '-changed')
    assert read(api, authorization=auth, session=session)[0] == 401


def test_current_score_previous_published_best_and_no_sensitive_fields(api, tmp_path):
    service, token, a, b, send, _ = scenario(api[0], tmp_path)
    first = send(a, 'first')['submission']['submission_id']
    grade(service.state, first, 8)
    second = send(b, 'second')['submission']['submission_id']
    grade(service.state, second, 10, publish=False)
    provisional = read(api)[2]['rows'][0]
    assert provisional['state'] == 'graded' and provisional['score'] == 10
    assert provisional['previous_best']['score'] == 8
    third = send(a, 'third')['submission']['submission_id']
    response = read(api)
    assert_json(*response)
    row = response[2]['rows'][0]
    assert row['submission_id'] == third and row['state'] == 'accepted'
    assert row['score'] is None and row['max_score'] is None
    assert row['previous_best'] == {'submission_id': first, 'received_at': row['received_at'], 'score': 8.0, 'max_score': 10.0}
    assert row['detail_url'] == '/courses/come3105/instructor/submissions/' + third
    assert row['submission_count'] == 3
    assert response[2]['summary']['pending'] == 1 and response[2]['summary']['submission_attempts'] == 3
    for private in (token, AUTH, str(a.path), 'source_digest', 'assessment_path', 'password', 'diagnostics', 'rubric'):
        assert private not in json.dumps(response[2])
    grade(service.state, third, 3)
    graded = read(api)[2]
    latest = graded['rows'][0]
    assert latest['score'] == 3 and latest['previous_best']['score'] == 8
    assert latest['row_key'] == row['row_key'] and latest['attention'] is True
    assert graded['summary']['completed'] == 1 and graded['summary']['attention'] == 1
    assert graded['version'] != response[2]['version']
    # The latest published result never becomes its own previous best.
    assert latest['previous_best']['submission_id'] != third
    # Publication of an earlier provisional grade must invalidate the version.
    service.state.publish_bundle_result(second)
    assert read(api, version=graded['version'])[0] == 409
    assert read(api)[2]['rows'][0]['previous_best']['submission_id'] == second


@pytest.mark.parametrize('damage', ['request_stamp', 'source_size', 'published_before_grading'])
def test_damaged_publication_never_wins_previous_best_across_ide_classroom_and_web(api, tmp_path, damage):
    from autograde.classroom_state import ClassroomState
    from test_legacy_student_portal_api import CookieBrowser, login, own

    service, token, a, b, send, _ = scenario(api[0], tmp_path)
    first = send(a, 'first')['submission']['submission_id']
    grade(service.state, first, 6, at=service._now())
    second = send(b, 'second')['submission']['submission_id']
    grade(service.state, second, 10, at=service._now())
    third = send(a, 'third')['submission']['submission_id']
    grade(service.state, third, 2, at=service._now())
    classroom = ClassroomState(service.state)
    browser = CookieBrowser(api[0][0])
    login(browser)

    def verify(expected_id, expected_score):
        response = read(api)[2]
        instructor, = response['rows']
        student, = own(browser)['overview']['latest']
        room = classroom.snapshot('come3105', {'assignment_id': 'asn_come3105'})
        card, = room['students']
        assert student['previous_best_score'] == expected_score
        assert student['score'] == instructor['score'] == 2
        for value in (instructor, card['submission'], service.get_submission(token, third)['submission'],
                      service.get_result(token, third)['result']):
            assert value['previous_best']['submission_id'] == expected_id
            assert value['previous_best']['score'] == expected_score
        return response['version'], room['version']

    old_version, room_version = verify(second, 10)
    with service.state._write() as db:
        later = utc_iso(service._now() + timedelta(minutes=1))
        if damage == 'request_stamp':
            db.execute('UPDATE bundle_submission_requests SET updated_at=? WHERE submission_id=?', (later, second))
        elif damage == 'source_size':
            db.execute('UPDATE bundle_submission_requests SET source_size_bytes=source_size_bytes+1 '
                       'WHERE submission_id=?', (second,))
        else:
            db.execute('UPDATE bundle_submission_results SET created_at=? WHERE submission_id=?', (later, second))
    new_version, changed = verify(first, 6)
    assert new_version != old_version and changed != room_version
    assert read(api, version=old_version)[0] == 409
    assert read(api, progress_only=1)[2]['version'] == new_version


@pytest.mark.parametrize('newer_pending', [False, True])
def test_publication_boundary_updates_latest_or_previous_best_and_poll_version(api, tmp_path, monkeypatch, newer_pending):
    from test_legacy_student_portal_api import CookieBrowser, login, own

    service, _, a, b, send, _ = scenario(api[0], tmp_path)
    first = send(a, 'first')['submission']['submission_id']
    grade(service.state, first, 8)
    later = send(b, 'later')['submission']['submission_id']
    grade(service.state, later, 10, publish=False)
    boundary = datetime.now(timezone.utc) + timedelta(minutes=5)
    service.state.publish_bundle_result(later, at=boundary)
    if newer_pending:
        send(a, 'pending')
    browser = CookieBrowser(api[0][0])
    login(browser)
    moment = boundary - timedelta(microseconds=1)
    for module in ('instructor_results_query', 'student_portal_data'):
        monkeypatch.setattr('autograde.' + module + '.utc_iso', lambda: utc_iso(moment))

    selected = {'assignment_id': 'asn_come3105'}

    def snapshot():
        result = read(api)[2]
        focused = read(api, **selected)[2]
        assert focused['rows'] == result['rows']
        assert focused['version'] == read(api, **selected, progress_only=1)[2]['version']
        row, = result['rows']
        student, = own(browser)['overview']['latest']
        assert student['submission_id'] == row['submission_id']
        assert student['previous_best_score'] == row['previous_best']['score']
        assert 'published_at' not in row and utc_iso(boundary) not in json.dumps(result)
        assert result['version'] == read(api, progress_only=1)[2]['version']
        return result['version'], focused['version'], row, student

    before, focused_before, teacher, student = snapshot()
    assert teacher['previous_best']['submission_id'] == first
    assert student['score'] is None and student['published_at'] is None
    assert read(api, status='published')[2]['total'] == 0
    if not newer_pending:
        assert teacher['status_label'] == '공개 상태 확인 필요' and teacher['score'] == 10
        assert teacher['attention'] and read(api, status='attention')[2]['total'] == 1

    moment = boundary
    after, focused_after, teacher, student = snapshot()
    assert before != after and focused_before != focused_after
    assert read(api, **selected, version=focused_before)[2]['error']['code'] == 'result_set_changed'
    assert read(api, version=before)[2]['error']['code'] == 'result_set_changed'
    assert read(api, status='published')[2]['total'] == int(not newer_pending)
    if newer_pending:
        assert teacher['previous_best']['submission_id'] == later and student['previous_best_score'] == 10
        assert teacher['score'] is student['score'] is None
    else:
        assert teacher['status_label'] == '결과 공개' and teacher['score'] == student['score'] == 10
        assert not teacher['attention'] and read(api, status='attention')[2]['total'] == 0
    moment += timedelta(seconds=1)
    assert read(api, progress_only=1)[2]['version'] == after
    assert read(api, **selected, progress_only=1)[2]['version'] == focused_after


def test_same_title_assignments_have_consistent_choices_for_both_roles_and_classroom(api):
    from autograde.classroom_state import ClassroomState
    from autograde.instructor_results import assignment_labels
    from test_legacy_student_portal_api import CookieBrowser, login, own

    service = api[0][2]['come3105']
    original = service.state.get_bundle_assignment('asn_come3105')
    copy = {name: getattr(original, name) for name in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version', 'max_score', 'result_policy')}
    ids = ['practice_a', 'practice_b', 'practice_c']
    for key, deadline in zip(ids, ['2035-04-03T04:50:00Z', '2035-04-03T04:50:48Z', '2035-04-04T04:50:00Z']):
        service.state.register_bundle_assignment_release(**copy, title='반복자 실습', assignment_id=key,
            assignment_key=key, release_id='v1', ready=True, due_at=deadline)

    student = CookieBrowser(api[0][0])
    login(student)
    sources = [own(student)['overview']['assignments'],
               read(api, assignment_id=ids[2], student='no match')[2]['assignments'],
               ClassroomState(service.state).snapshot('come3105', {'assignment_id': ids[1]})['assignments']]
    contexts = [{a['assignment_id']: a.get('title_context') for a in items if a['assignment_id'] in ids} for items in sources]
    assert contexts[0] == contexts[1] == contexts[2]
    choices = contexts[0]
    assert len(set(choices.values())) == len(ids)
    assert '2035-04-03 13:50' in choices[ids[0]] and '2035-04-03 13:50' in choices[ids[1]]
    assert choices[ids[2]] == '과제 04 · 마감 2035-04-04 13:50 KST'
    classic = assignment_labels(service.instructor_dashboard(AUTH)['rows'])
    for index, key in enumerate(ids, 2):
        assert choices[key].startswith(f'과제 {index:02d} · 마감 ')
        assert classic[key] == choices[key].replace(' · 마감 ', ' · 반복자 실습 · 마감 ')
        assert key not in classic[key]


def test_instructor_student_and_live_classroom_see_same_receipt_through_publication(api, tmp_path):
    from autograde.classroom_state import ClassroomState
    from test_legacy_student_portal_api import CookieBrowser, login, COURSE_PATH, KEY

    service, token, a, b, send, _ = scenario(api[0], tmp_path)
    student = CookieBrowser(api[0][0])
    login(student)
    first = send(a, 'earlier')['submission']['submission_id']
    grade(service.state, first, 9)
    sid = send(b, 'current')['submission']['submission_id']
    course, assignment = service.course_key, 'asn_come3105'

    def compare(stage, label, instructor_score, public_score):
        teacher = read(api, student=KEY)[2]['rows'][0]
        for selected in ('', assignment):
            latest = read(api, assignment_id=selected, student='no-match', status='unsubmitted')[2]
            assert latest['rows'] == []
            response = read(api, assignment_id=selected, progress_only=1)
            assert_json(*response)
            aggregate = response[2]
            assert set(aggregate) == {'version', 'grading_progress', 'course_key', 'server_time',
                                      'request_id', 'contract_version'}
            assert aggregate['version'] == latest['version']
            assert aggregate['grading_progress'] == latest['grading_progress'] == {
                'assignment_id': selected, 'submitted': 1, 'waiting': int(stage in ('accepted', 'queued')),
                'running': int(stage == 'running'), 'completed': int(stage in ('graded', 'published')),
                'awaiting_publication': int(stage == 'graded'),
                'oldest_pending_at': teacher['received_at'] if instructor_score is None else None}
        classroom = ClassroomState(service.state).snapshot(course, {'assignment_id': assignment}, student_key=KEY)
        live = classroom['student']['submission']
        status, _, body = student.request(COURSE_PATH)
        assert status == 200
        own = json.loads(body)['result']['overview']['latest'][0]
        assert sid == teacher['submission_id'] == live['latest']['submission_id'] == own['submission_id']
        assert stage == teacher['state'] == live['latest']['state'] == own['state']
        assert teacher['status_label'] == live['latest']['status_label'] == label
        assert teacher['score'] == live['latest']['score'] == instructor_score
        assert own['score'] == public_score
        assert teacher['previous_best']['score'] == live['previous_best']['score'] == own['previous_best_score'] == 9
        assert read(api, student=KEY, status='awaiting_publication')[2]['total'] == int(stage == 'graded')
        assert read(api, student=KEY, status='published')[2]['total'] == int(stage == 'published' and public_score is not None)

    compare('accepted', '제출 접수', None, None)
    service.state.transition_bundle_submission(sid, 'queued')
    compare('queued', '채점 대기', None, None)
    service.state.transition_bundle_submission(sid, 'running')
    compare('running', '채점 중', None, None)
    service.state.record_bundle_graded_result(sid, result_id='pending-grade', score=0, max_score=10)
    compare('graded', '채점 완료 · 공개 대기', 0, None)
    service.state.publish_bundle_result(sid)
    compare('published', '결과 공개', 0, 0)
    with service.state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id=?', (assignment,))
    assert read(api, student=KEY)[2]['rows'][0]['status_label'] == '공개 이력 · 현재 과제 숨김'
    assert read(api, student=KEY, status='published')[2]['total'] == 0
    assert json.loads(student.request(COURSE_PATH)[2])['result']['overview']['latest'] == []
    with service.state._write() as db:
        db.execute('UPDATE bundle_assignment_releases SET ready=1 WHERE assignment_id=?', (assignment,))
        db.execute('UPDATE bundle_submission_results SET published_at=NULL WHERE submission_id=?', (sid,))
    compare('published', '공개 상태 확인 필요', 0, None)
    assert read(api, student=KEY, status='attention')[2]['total'] == 1
    with service.state._write() as db:
        db.execute("UPDATE bundle_submission_results SET score=11 WHERE submission_id=?", (first,))
    assert read(api, student=KEY)[2]['rows'][0]['previous_best'] is None
    assert json.loads(student.request(COURSE_PATH)[2])['result']['overview']['latest'][0]['previous_best_id'] is None
    assert service.get_submission(token, sid)['submission']['previous_best'] is None


def test_live_grading_scope_and_no_fallback_to_roster(api):
    watch = dict(progress_only=1, assignment_id='asn_come3105')
    empty = read(api, **watch)
    assert_json(*empty)
    assert empty[2]['grading_progress']['submitted'] == 0
    assert empty[2]['grading_progress']['oldest_pending_at'] is None
    assert read(api, authorization=None, **watch)[0] == 401
    assert read(api, RESULTS.replace('come3105', 'come2201'), **watch)[0] == 404
    for extra in (dict(student='name'), dict(status='all'), dict(version='a'*64),
                  dict(case_filter='resolved:1'), dict(page=2), dict(progress_only='')):
        assert read(api, **{**watch, **extra})[0] == 400
    api[1].next_ui_policy = lambda: frozenset()
    assert read(api, **watch)[2]['error']['code'] == 'next_ui_disabled'


def test_live_activity_is_scoped_opt_in_and_contains_no_record_identifiers(api, tmp_path):
    service, _, a, b, send, _ = scenario(api[0], tmp_path)
    sid = send(a, 'original')['submission']['submission_id']
    latest = send(b, 'correction')['submission']['submission_id']
    service.state.transition_bundle_submission(sid, 'queued')
    service.state.transition_bundle_submission(sid, 'running')
    watch = dict(activity=1, progress_only=1)
    assert read(api, authorization=None, **watch)[0] == 401
    for value in ('', '0', 'yes', '-1'):
        assert read(api, activity=value, progress_only=1)[0] == 400
        assert read(api, activity=value)[0] == 400
    assert read(api, RESULTS.replace('come3105', 'come2201'), assignment_id='asn_come3105', **watch)[0] == 404
    assert 'activity' not in read(api, RESULTS.replace('come3105', 'come2201'), **watch)[2]['grading_progress']
    response = read(api, **watch)
    assert_json(*response)
    body = response[2]
    assert all(key not in json.dumps(body) for key in [sid, latest, 'student_key', 'source_digest', 'receipt_id'])
    p = body['grading_progress']
    assert p['submitted'] == p['waiting'] == 1 and p['running'] == 0
    assert p['activity']['running']['count'] == p['activity']['waiting']['count'] == 1
    assert body['version'] == read(api, progress_only=1)[2]['version']
    api[1].next_ui_policy = lambda: frozenset()
    assert read(api, **watch)[2]['error']['code'] == 'next_ui_disabled'


def test_other_assignment_activity_keeps_selected_page_and_poll_stable(api, tmp_path):
    service, _, answer, _, send, _ = scenario(api[0], tmp_path)
    state = service.state
    other = state.get_bundle_assignment('asn_come3105')
    shared = {name: getattr(other, name) for name in ('course_key', 'starter_path', 'starter_digest',
        'starter_size_bytes', 'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version',
        'max_score', 'result_policy')}
    state.register_bundle_assignment_release(**shared, title='검토 중인 과제', assignment_id='review',
        assignment_key='review', release_id='v1', ready=True)
    for index in range(20):
        student = state.upsert_local_student(student_key=f'group-{index:02}', auth_subject=f'local:group-{index}')
        state.upsert_enrollment(student_id=student.id, course_key=service.course_key)

    selected = {'assignment_id': 'review'}
    active = {'assignment_id': other.assignment_id}
    first = read(api, **selected)[2]
    other_version = read(api, **active)[2]['version']
    course_version = read(api)[2]['version']
    assert len({first['version'], other_version, course_version}) == 3
    assert read(api, **active, version=first['version'])[0] == 409

    def check_selection(submitted):
        progress = read(api, **selected, progress_only=1)[2]
        assert progress['version'] == first['version']
        assert progress['grading_progress'] == first['grading_progress']
        response = read(api, **selected, page=2, version=first['version'])
        assert_json(*response)
        page = response[2]
        assert page['version'] == first['version'] and page['summary'] == first['summary']
        assert len(page['rows']) == 1 and page['rows'][0]['assignment_id'] == 'review'
        assert len({row['row_key'] for row in first['rows'] + page['rows']}) == 21
        assert {item['assignment_id']: item['submitted'] for item in page['assignments']} == {
            'review': 0, other.assignment_id: submitted}
        return page['rows']

    second_page = check_selection(0)
    sid = send(answer, 'concurrent')['submission']['submission_id']
    assert check_selection(1) == second_page
    for query, prior in ((active, other_version), ({}, course_version)):
        assert read(api, **query, progress_only=1)[2]['version'] != prior
        assert read(api, **query, page=2, version=prior)[2]['error']['code'] == 'result_set_changed'
    pending = read(api, **active)[2]
    grade(state, sid, 9)
    assert check_selection(1) == second_page
    assert read(api, **active, version=pending['version'])[0] == 409
    assert read(api, **active, progress_only=1)[2]['grading_progress']['completed'] == 1


def test_hidden_history_error_status_and_course_isolation(api, tmp_path):
    service, _, a, _, send, _ = scenario(api[0], tmp_path)
    sid = send(a, 'failed')['submission']['submission_id']
    service.state.transition_bundle_submission(sid, 'queued')
    service.state.transition_bundle_submission(sid, 'running')
    service.state.transition_bundle_submission(sid, 'infra_failed',
                                                failure_code='synthetic_failure', failure_message='Synthetic fixture')
    other_student = service.state.upsert_local_student(student_key='waiting', auth_subject='local:waiting')
    service.state.upsert_enrollment(student_id=other_student.id, course_key='come3105')
    before = read(api)[2]
    assert before['total'] == 2 and before['summary']['unsubmitted'] == 1
    failed = read(api, status='attention')[2]
    assert failed['total'] == 1 and failed['rows'][0]['state'] == 'infra_failed'
    assert failed['rows'][0]['score'] is None and failed['summary']['submitted'] == 1
    other = read(api, RESULTS.replace('come3105', 'come2201'))[2]
    assert sid not in json.dumps(other) and other['summary']['submitted'] == 0
    with service.state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id='asn_come3105'")
    hidden = read(api)[2]
    live = read(api, progress_only=1, assignment_id='asn_come3105')[2]['grading_progress']
    assert live['submitted'] == 1 and not (live['waiting'] or live['running'] or live['completed'])
    assert live['oldest_pending_at'] is None
    assert hidden['total'] == 1 and hidden['rows'][0]['assignment_ready'] is False
    assert hidden['assignments'][0]['unsubmitted'] is None
    assert hidden['summary']['unsubmitted'] == 0
    # Another course's visibility change has no effect on this course's version.
    assert read(api, RESULTS.replace('come3105', 'come2201'), version=other['version'])[0] == 200
    with service.state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET active=0 WHERE assignment_id='asn_come3105'")
    assert read(api, version=hidden['version'])[0] == 409
    assert read(api)[2]['rows'] == []


def test_auth_precedes_reader_and_unexpected_error_does_not_disclose_data(api, monkeypatch, caplog):
    calls = []

    def broken(*args):
        calls.append(True)
        raise RuntimeError('synthetic-sensitive-source-and-password')

    monkeypatch.setattr(CourseResultsQuery, 'read', broken)
    assert read(api, authorization=None)[0] == 401 and not calls
    failed = read(api)
    assert_json(*failed, expected=500)
    assert calls and failed[2]['error']['code'] == 'internal_error'
    assert 'synthetic-sensitive' not in json.dumps(failed[2])
    assert 'synthetic-sensitive' not in caplog.text
    assert failed[2]['request_id'] in caplog.text and 'RuntimeError' in caplog.text


def test_full_roster_pagination_filters_assignment_census_and_rollback(api):
    state = api[0][2]['come3105'].state
    for index in range(105):
        student = state.upsert_local_student(student_key=f'roster-{index:03}', auth_subject=f'local:roster-{index}')
        state.upsert_enrollment(student_id=student.id, course_key='come3105', active=index != 104)
    first = read(api, page_size=40)[2]
    assert first['total'] == 105 and len(first['rows']) == 40
    assert first['summary']['active_students'] == 105 and first['summary']['unsubmitted'] == 105
    assert first['assignments'][0]['students'] == 105 and first['assignments'][0]['unsubmitted'] == 105
    assert all(r['state'] == 'unsubmitted' and r['score'] is None and r['detail_url'] is None for r in first['rows'])
    pages = [first] + [read(api, page_size=40, page=page, version=first['version'])[2] for page in (2, 3)]
    keys = [row['row_key'] for page in pages for row in page['rows']]
    assert len(keys) == len(set(keys)) == 105
    assert read(api, page=4, page_size=40)[2]['rows'] == []
    filtered = read(api, student='roster-00', status='unsubmitted', sort='student')[2]
    assert filtered['total'] == 10 and filtered['summary']['active_students'] == 105
    assert read(api, student='%')[2]['total'] == 0
    assert read(api, status='submitted')[2]['total'] == 0
    assert read(api, assignment_id='asn_come2201')[0] == 404
    with state._write() as db:
        db.execute("UPDATE bundle_assignment_releases SET ready=0 WHERE assignment_id='asn_come3105'")
    assert read(api, version=first['version'])[2]['error']['code'] == 'result_set_changed'
    hidden = read(api)[2]
    assert hidden['rows'] == [] and hidden['assignments'] == [] and hidden['summary']['active_students'] == 105


@pytest.mark.parametrize('query', [
    {'page': '0'}, {'page': '-1'}, {'page': '1.5'}, {'page': '1000001'}, {'page_size': '101'},
    {'page_size': '0'}, {'sort': 'received_at; DROP TABLE'}, {'status': 'bogus'},
    {'student': 's' * 101}, {'version': 'broken'},
])
def test_query_bounds(api, query):
    rejected = read(api, **query)
    assert_json(*rejected, expected=400)
    assert rejected[2]['error']['code'] == 'invalid_query'


@pytest.mark.parametrize('assignment', ['', 'asn_come3105'])
def test_one_snapshot_for_version_summary_rows_and_detect_later_row_shift(api, monkeypatch, assignment):
    state = api[0][2]['come3105'].state
    original = CourseResultsQuery._version
    inserted = []

    def mutate_after_snapshot(db, key, as_of, assignment_id):
        version = original(db, key, as_of, assignment_id)
        student = state.upsert_local_student(student_key='000-first', auth_subject='local:000-first')
        state.upsert_enrollment(student_id=student.id, course_key=key)
        inserted.append(student.id)
        return version

    monkeypatch.setattr(CourseResultsQuery, '_version', staticmethod(mutate_after_snapshot))
    before = read(api, page_size=1, assignment_id=assignment)[2]
    assert inserted and before['total'] == before['summary']['active_students'] == 1
    assert before['rows'][0]['student_key'] == '20260001'
    monkeypatch.setattr(CourseResultsQuery, '_version', staticmethod(original))
    conflict = read(api, page=2, page_size=1, version=before['version'], assignment_id=assignment)
    assert_json(*conflict, expected=409)
    assert conflict[2]['error']['code'] == 'result_set_changed'
    after = read(api, page_size=1, assignment_id=assignment)[2]
    assert after['total'] == after['summary']['active_students'] == 2
    assert after['rows'][0]['student_key'] == '000-first'
