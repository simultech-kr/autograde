"""Real portal cookies, two course scopes and IDE credentials on loopback only."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
import test_course_portal
from test_accepted_assignment_catalog import accept, clone_release
from test_codeoss_api_failure_scenarios import (
    api,
    bundle,
    decoded,
    device,
    redeem,
    submit,
)
from test_course_portal import connect, register_member
from test_student_browser_sessions import CookieBrowser
from test_student_privacy_http import member_browser, read_api

from autograde import student_ide_connection
from autograde.course_admin import CourseAdminService
from autograde.platform_state import utc_iso
from autograde.python_web_submission import _web_actor

portal = test_course_portal.portal
COURSE = 'come3105'
OTHER = 'come2201'
BASE = '/student/api/course/' + COURSE
URL = BASE + '/ide-connection'


def page(browser, course=COURSE):
    status, _, body = read_api(browser, '/student/api/course/' + course)
    assert status == 200
    return body['result']


def issue(browser, csrf, assignment='asn_come3105'):
    status, _, body = read_api(browser, BASE + '/claims', fields={'csrf': csrf, 'assignment_id': assignment})
    assert status == 200
    return body['result']['claim']['code']


def review(browser, csrf, counts):
    status, headers, body = read_api(browser, URL, fields={'csrf': csrf, 'action': 'review'})
    assert status == 200 and not headers.get_all('Set-Cookie')
    result = body['result']
    assert set(result) == {'schema_version', 'course_key', 'student_key', 'session_count', 'approval_count',
                           'claim_count', 'connected_at', 'last_seen_at', 'review', 'disconnected'}
    assert result['schema_version'] == 1 and result['course_key'] == COURSE and result['student_key'] == '20260001'
    assert (result['session_count'], result['approval_count'], result['claim_count']) == counts
    assert not result['disconnected']
    if any(counts):
        assert re.fullmatch(r'[0-9]{1,16}\.[0-9a-f]{64}', result['review'])
    else:
        assert result['review'] is None
    if not counts[0]:
        assert result['connected_at'] is result['last_seen_at'] is None
    return result


def disconnect(csrf, result):
    return {'csrf': csrf, 'action': 'disconnect', 'confirm': 'disconnect', 'review': result['review']}


def changed(browser, fields, path=URL):
    status, _, body = read_api(browser, path, fields=fields)
    assert status == 409 and body['error']['code'] == 'ide_connection_changed'


def test_disconnect_retains_web_course_work_and_unrelated_seats(portal, tmp_path):
    _, server, services, facade, _ = portal
    service = services[COURSE]
    state = service.state
    other = accept(portal, 'asn_come2201', course=OTHER)
    register_member(state, '20260002', [COURSE])
    peer = accept(portal, student='20260002')
    tokens = accept(portal)
    receipt = decoded(submit(portal, tokens['access_token'], bundle(portal, tmp_path)), 202)['submission']
    submission_id = receipt['submission_id']
    state.transition_bundle_submission(submission_id, 'queued')
    state.transition_bundle_submission(submission_id, 'running')
    state.record_bundle_graded_result(submission_id, result_id='graded', score=8, max_score=10,
                                      rubric={}, diagnostics=[])
    state.publish_bundle_result(submission_id)
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    account = facade.members.store.account('20260001')
    student = account['student_id']
    state.issue_student_activation(activation_id='untouched', student_id=student, course_key=COURSE,
        code_hmac='f' * 64, expires_at=service._aware_now() + timedelta(minutes=5))
    with state._write() as db:
        actor = _web_actor(db, COURSE, student, utc_iso())
        preserved = tuple(db.execute('SELECT * FROM platform_sessions WHERE session_id=?', (actor,)).fetchone())
    approved = issue(browser, csrf)
    pending = device(portal, approved)
    assert redeem(portal, approved, pending)[0] == 200
    code = issue(browser, csrf)
    start = device(portal, code)
    result = review(browser, csrf, (1, 1, 1))
    assert result['connected_at'].endswith('Z')
    private = state.list_student_sessions(student_id=student, course_key=COURSE)[0]
    assert private.session_id not in json.dumps(result)
    assert private.device_label not in json.dumps(result)
    # Routine IDE polling and token rotation do not invalidate the review.
    assert api(server, '/v1/me', token=tokens['access_token'])[0] == 200
    rotated = decoded(api(server, '/v1/tokens/refresh', method='POST',
                          payload={'refresh_token': tokens['refresh_token']}))
    assert review(browser, csrf, (1, 1, 1))['last_seen_at'].endswith('Z')
    before = page(browser)
    fields = disconnect(csrf, result)
    status, _, body = read_api(browser, URL, fields=fields)
    assert status == 200
    assert body['result'] == {
        'schema_version': 1, 'student_key': '20260001', 'course_key': COURSE, 'session_count': 0,
        'approval_count': 0, 'claim_count': 0, 'connected_at': None, 'last_seen_at': None,
        'review': None, 'disconnected': True,
    }
    changed(browser, fields)
    review(browser, csrf, (0, 0, 0))
    assert api(server, '/v1/me', token=rotated['access_token'])[0] == 401
    assert api(server, '/v1/tokens/refresh', method='POST', payload={'refresh_token': rotated['refresh_token']})[0] == 401
    assert api(server, '/v1/device-authorizations/token', method='POST', payload={'device_code': pending})[0] == 400
    assert redeem(portal, code, start)[0] == 403
    for unaffected in (peer, other):
        assert api(server, '/v1/me', token=unaffected['access_token'])[0] == 200
    with state._connection() as db:
        assert db.execute("SELECT state FROM platform_student_activations WHERE activation_id='untouched'").fetchone()[0] == 'issued'
        assert preserved == tuple(db.execute('SELECT * FROM platform_sessions WHERE session_id=?', (actor,)).fetchone())
        assert db.execute('''SELECT r.state FROM platform_refresh_tokens r JOIN platform_sessions s
            ON s.token_family_id=r.token_family_id JOIN platform_token_families f ON f.token_family_id=s.token_family_id
            WHERE s.session_id=? AND s.revoked_at IS NOT NULL AND f.revoked_at IS NOT NULL AND r.state!='used'
            ''', (private.session_id,)).fetchone()[0] == 'revoked'
    assert page(browser)['overview'] == before['overview']
    _, replacement = connect(server, issue(browser, csrf))
    graded = decoded(api(server, '/v1/submissions/' + submission_id + '/result', token=replacement['access_token']))
    assert graded['result']['score'] == 8


def test_exact_http_form_scope_and_browser_identity_required(portal):
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    assert read_api(browser, URL)[0] == 405
    good = {'action': 'review', 'csrf': csrf}
    assert read_api(CookieBrowser(portal[0]), URL, fields=good)[0] == 401
    for origin in (None, 'https://unrelated.example'):
        assert read_api(browser, URL, fields=good, origin=origin)[0] == 403
    assert read_api(browser, URL, fields={**good, 'csrf': 'invalid'})[0] == 403
    assert read_api(browser, URL, fields={**good, 'student_key': '20260002'})[0] == 400
    review(browser, csrf, (0, 0, 0))
    issue(browser, csrf)
    fields = disconnect(csrf, review(browser, csrf, (0, 0, 1)))
    for invalid in ({k: v for k, v in fields.items() if k != 'confirm'}, {**fields, 'confirm': 'yes'}):
        assert read_api(browser, URL, fields=invalid)[0] == 400
    for invalid in ('', '한글', '123.' + '0' * 64):
        changed(browser, {**fields, 'review': invalid})
    changed(browser, fields, '/student/api/course/come2201/ide-connection')
    fresh = member_browser(portal)
    assert read_api(browser, URL, fields=fields)[0] == 401
    fresh_csrf = page(fresh)['csrf']
    changed(fresh, {**fields, 'csrf': fresh_csrf})
    review(fresh, fresh_csrf, (0, 0, 1))


def test_review_invalid_after_replacement_even_if_counts_match_or_more_codes_issued(portal):
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    issue(browser, csrf)
    fields = disconnect(csrf, review(browser, csrf, (0, 0, 1)))
    code = issue(browser, csrf)
    changed(browser, fields)
    fields = disconnect(csrf, review(browser, csrf, (0, 0, 1)))
    approval = device(portal, code)
    assert redeem(portal, code, approval)[0] == 200
    changed(browser, fields)
    fields = disconnect(csrf, review(browser, csrf, (0, 1, 0)))
    decoded(api(portal[1], '/v1/device-authorizations/token', method='POST', payload={'device_code': approval}))
    changed(browser, fields)
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 0)))
    _, replacement = connect(portal[1], issue(browser, csrf))
    changed(browser, fields)
    assert api(portal[1], '/v1/me', token=replacement['access_token'])[0] == 200
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 0)))
    clone_release(portal, 'other_lab')
    issue(browser, csrf, 'other_lab')
    changed(browser, fields)
    review(browser, csrf, (1, 0, 1))


def test_review_expiry_and_target_expiry_are_independent(portal, monkeypatch):
    service = portal[2][COURSE]
    now = service._aware_now()
    monkeypatch.setattr(service, '_now', lambda: now)
    tokens = accept(portal)
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 0)))
    tick = portal[3].clock()
    monkeypatch.setattr(portal[3], 'clock', lambda: tick + 120)
    changed(browser, fields)
    issue(browser, csrf)
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 1)))
    now += timedelta(seconds=901)
    changed(browser, fields)
    # An expired access token does not hide a refreshable session.
    assert api(portal[1], '/v1/me', token=tokens['access_token'])[0] == 401
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 0)))
    now += timedelta(hours=4)
    changed(browser, fields)
    review(browser, csrf, (0, 0, 0))


def test_two_simultaneous_confirmations_only_one_commits(portal):
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    issue(browser, csrf)
    fields = disconnect(csrf, review(browser, csrf, (0, 0, 1)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: read_api(browser, URL, fields=fields)[0], range(2)))
    assert sorted(statuses) == [200, 409]
    review(browser, csrf, (0, 0, 0))


def test_authorization_and_claim_have_separate_expiry_and_course_revision_guard(portal, monkeypatch):
    service = portal[2][COURSE]
    now = service._aware_now()
    monkeypatch.setattr(service, '_now', lambda: now)
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    code = issue(browser, csrf)
    assert redeem(portal, code, device(portal, code))[0] == 200
    now += timedelta(seconds=240)
    issue(browser, csrf)
    fields = disconnect(csrf, review(browser, csrf, (0, 1, 1)))
    now += timedelta(seconds=61)
    changed(browser, fields)
    fields = disconnect(csrf, review(browser, csrf, (0, 0, 1)))
    with service.state._write() as db:
        db.execute('UPDATE admin_courses SET auth_revision=auth_revision+1 WHERE course_key=?', (COURSE,))
    changed(browser, fields)
    with service.state._write() as db:
        db.execute("UPDATE admin_courses SET status='preparation' WHERE course_key=?", (COURSE,))
    assert read_api(browser, URL, fields={'csrf': csrf, 'action': 'review'})[0] == 403


@pytest.mark.parametrize('cause', ['enrollment', 'course', 'verified', 'logout'])
def test_concurrent_access_loss_rolls_back_disconnect(portal, monkeypatch, cause):
    service = portal[2][COURSE]
    portal[3].courses = CourseAdminService(service.state)
    tokens = accept(portal)
    browser = member_browser(portal)
    csrf = page(browser)['csrf']
    fields = disconnect(csrf, review(browser, csrf, (1, 0, 0)))
    original = student_ide_connection._disconnect

    def interrupted(db, targets, now):
        original(db, targets, now)
        if cause == 'enrollment':
            db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
        elif cause == 'course':
            db.execute('UPDATE admin_courses SET auth_revision=auth_revision+1 WHERE course_key=?', (COURSE,))
        elif cause == 'verified':
            db.execute("UPDATE student_accounts SET verified=0 WHERE student_key='20260001'")
        else:
            portal[3].members.sessions.clear()

    monkeypatch.setattr(student_ide_connection, '_disconnect', interrupted)
    assert read_api(browser, URL, fields=fields)[0] == 403
    assert api(portal[1], '/v1/me', token=tokens['access_token'])[0] == 200
