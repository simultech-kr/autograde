"""Real HTTP student shell projection: scoped cookies and current receipt only."""
from datetime import datetime, timedelta, timezone
import json

from test_course_portal import portal, request, cookie, claim, connect, WEB
from test_student_registration import member_login
from test_student_portal_home import submit


def member(portal):
    status, headers, _ = member_login(portal[0], key='20260001', password='student-pass-2026')
    assert status == 303
    return cookie(headers)


def course(web, auth, key='come3105'):
    status, headers, raw = request(web, f'/student/api/course/{key}', cookie=auth)
    return status, headers, json.loads(raw)


def test_json_course_requires_member_and_active_enrollment(portal):
    web, _, services, _, _ = portal
    assert course(web, None)[0] == 401
    auth = member(portal)
    status, headers, body = course(web, auth)
    assert status == 200 and body['ok']
    assert headers['Cache-Control'] == 'no-store'
    assert body['result']['course']['course_key'] == 'come3105'
    assert body['result']['links'] == {'assignments': '/courses/come3105/assignments'}
    assert body['result']['overview']['assignments'][0]['assignment_id'] == 'asn_come3105'
    state = services['come3105'].state
    with state._write() as db:
        db.execute("UPDATE platform_enrollments SET active=0 WHERE course_key='come3105'")
    assert course(web, auth)[0] == 403
    assert course(web, auth, 'missing')[0] == 404


def test_python_release_terms_follow_visible_assignment_and_current_deadline(portal):
    web, _, services, _, _ = portal
    state = services['come3105'].state
    source = state.get_bundle_assignment('asn_come3105')
    common = {key: getattr(source, key) for key in (
        'course_key', 'starter_path', 'starter_digest', 'starter_size_bytes',
        'assessment_path', 'assessment_digest', 'runner_image', 'rubric_version')}
    due = datetime.now(timezone.utc) + timedelta(days=1)
    policies = ('immediate', 'score_only', 'after_deadline', 'manual')
    for policy in policies:
        state.register_bundle_assignment_release(
            **common, assignment_id='asn_' + policy, assignment_key=policy, release_id='v1',
            title='Python 과제', environment_package='python-3.12', result_policy=policy,
            max_score=120.5, ready=True, due_at=due)
    auth = member(portal)
    before = course(web, auth)[2]['result']['overview']
    assignments = {item['assignment_id']: item for item in before['assignments']}
    assert 'result_policy' not in assignments['asn_come3105']  # Other environments stay unchanged.
    for policy in policies:
        item = assignments['asn_' + policy]
        assert (item['result_policy'], item['max_score']) == (policy, 120.5)
        assert not set(item).intersection({'score', 'rubric', 'diagnostics', 'tests', 'assessment_path'})
    extended = state.extend_bundle_deadline('asn_after_deadline', course_key='come3105',
        due_at=due + timedelta(hours=2), reason='private audit note', actor='teacher')
    path = '/student/api/course/come3105/assignments/asn_after_deadline'
    status, _, raw = request(web, path, cookie=auth)
    assert status == 200 and b'private audit note' not in raw
    row, = json.loads(raw)['result']['overview']['assignments']
    assert row['due_at'] == extended.due_at != assignments['asn_after_deadline']['due_at']
    assert row['result_policy'] == 'after_deadline'
    state.set_bundle_assignment_availability('asn_after_deadline', course_key='come3105', ready=False)
    assert not json.loads(request(web, path, cookie=auth)[2])['result']['overview']['assignments']


def test_claim_checks_origin_csrf_scope_and_preserves_common_login(portal):
    web, api, services, _, _ = portal
    auth = member(portal)
    payload = {'csrf': course(web, auth)[2]['result']['csrf'], 'assignment_id': 'asn_come3105'}
    path = '/student/api/course/come3105/claims'
    for origin in [None, 'null', 'https://untrusted.invalid', WEB.replace('20010', '20000')]:
        status, headers, body = request(web, path, method='POST', origin=origin, cookie=auth, data=payload)
        assert status == 403 and 'Set-Cookie' not in headers and json.loads(body)['ok'] is False
    assert request(web, path, method='POST', origin=WEB, cookie=auth, data={**payload, 'csrf': 'bad'})[0] == 403
    assert request(web, path, method='POST', origin=WEB, cookie=auth, data={**payload, 'assignment_id': 'asn_come2201'})[0] == 404
    status, _, body = request(web, path, method='POST', origin=WEB, cookie=auth, data=payload)
    assert status == 200
    result = json.loads(body)['result']['claim']
    assert result['assignment_id'] == payload['assignment_id'] and result['code'].startswith('AK1-')
    assert connect(api, result['code'])[1]['access_token']
    assert course(web, auth)[0] == 200
    services['come3105'].state.set_bundle_assignment_availability('asn_come3105', course_key='come3105', ready=False)
    assert request(web, path, method='POST', origin=WEB, cookie=auth, data=payload)[0] == 403


def test_latest_queued_and_private_grades_are_not_previous_best(portal, tmp_path):
    web, api, services, _, _ = portal
    _, tokens = connect(api, claim(web, 'come3105'))
    first = submit(portal, tmp_path, number=1, token=tokens['access_token'], score=9, published=True)
    second = submit(portal, tmp_path, number=2, token=tokens['access_token'])
    auth = member(portal)
    latest = course(web, auth)[2]['result']['overview']['latest'][0]
    assert latest['submission_id'] == second and latest['state'] == 'queued' and latest['score'] is None
    assert latest['previous_best_id'] == first and latest['previous_best_score'] == 9
    state = services['come3105'].state
    state.transition_bundle_submission(second, 'running')
    state.record_bundle_graded_result(second, result_id='private-result', score=3, max_score=10,
                                    rubric={'private': 'PRIVATE'}, diagnostics=[{'message': 'SECRET'}])
    result = course(web, auth)[2]['result']['overview']
    assert result['latest'][0]['score'] is None and result['latest'][0]['state'] == 'graded'
    assert 'PRIVATE' not in json.dumps(result) and 'SECRET' not in json.dumps(result)
    state.publish_bundle_result(second)
    latest = course(web, auth)[2]['result']['overview']['latest'][0]
    assert latest['score'] == 3 and latest['previous_best_score'] == 9


def test_student_api_is_not_on_ide_listener_and_rejects_selector_injection(portal):
    web, api, _, _, _ = portal
    auth = member(portal)
    assert request(api, '/student/api/course/come3105', cookie=auth)[0] == 404
    assert request(web, '/student/api/course/come3105?student_key=20269999', cookie=auth)[0] == 400
    assert request(web, '/student/api/course/come3105', method='DELETE', cookie=auth)[0] == 405
    assert request(web, '/student/api/course/come3105/claims', cookie=auth)[0] == 405
