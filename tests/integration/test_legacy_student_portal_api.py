"""Only student members can use Next.js course APIs, even if old roster data exists.

All listeners, students, gradebooks, archives and mutations below are synthetic.
The assertions exercise the actual cookie, CSRF and download boundaries.
"""
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import tarfile

import pytest

from test_course_portal import portal, request, connect, register_member, login as course_login
from test_student_browser_sessions import CookieBrowser
from test_student_membership_api import api
from test_student_registration import member_login
from test_student_portal_home import submit
from test_student_gradebook_http import prepare as prepare_gradebook
from test_student_material_http import (
    material_http, publish_material, download_path, assert_file, PDF, ZIP,
)


KEY = '20260001'
COURSE = 'come3105'
OTHER = 'come2201'
COURSE_PATH = '/student/api/course/' + COURSE
PERSONAL = 'student-pass-2026'


def login(browser, *, key=KEY, password=PERSONAL):
    initial = api(browser)[2]['result']
    status, headers, body = api(browser, 'login', {
        'csrf': initial['csrf'], 'student_key': key, 'password': password,
    })
    assert status == 200, body
    assert body['result']['authenticated']
    return body['result'], headers


def own(browser, course=COURSE):
    status, headers, raw = browser.request('/student/api/course/' + course)
    assert status == 200, raw
    assert headers['Cache-Control'] == 'no-store'
    return json.loads(raw)['result']


def test_member_claim_download_latest_score_and_teacher_gradebook(portal, tmp_path):
    web, ide, services, _, _ = portal
    state = services[COURSE].state
    browser = CookieBrowser(web)
    data, headers = login(browser)
    assert 'auth_method' not in data
    assert data['student'] == {'student_key': KEY, 'verified': True}
    assert {row['course_key'] for row in data['courses']} == {COURSE, OTHER}
    assert all(row['enrolled'] and row['status'] == 'matched' for row in data['courses'])
    auth_cookie = next(item for item in browser.jar if item.name == 'autograde_member')
    assert auth_cookie.path == '/' and auth_cookie.secure
    assert auth_cookie.has_nonstandard_attr('HttpOnly')
    assert auth_cookie.get_nonstandard_attr('SameSite') == 'Lax'
    assert all(PERSONAL not in value for value in headers.get_all('Set-Cookie'))

    before = own(browser)
    assert before['overview']['assignments'][0]['assignment_id'] == 'asn_' + COURSE
    status, _, raw = browser.request(COURSE_PATH + '/claims', data={
        'csrf': before['csrf'], 'assignment_id': 'asn_' + COURSE,
    })
    assert status == 200, raw
    granted = json.loads(raw)['result']['claim']
    assert granted['assignment_id'] == 'asn_' + COURSE
    _, token = connect(ide, granted['code'])
    status, download_headers, archive = request(ide, f'/v1/assignments/asn_{COURSE}/starter', token=token['access_token'])
    assert status == 200
    with tarfile.open(fileobj=BytesIO(archive), mode='r:gz') as bundle:
        assert bundle.extractfile('answer.txt').read() == b'answer'
    assert request(ide, f'/v1/assignments/asn_{OTHER}/starter', token=token['access_token'])[0] in {403, 404}
    assert api(browser)[2]['result']['authenticated']  # issuing a code must not log out the portal

    previous = submit(portal, tmp_path, number=1, token=token['access_token'], score=9, published=True)
    current = submit(portal, tmp_path, number=2, token=token['access_token'])
    latest = own(browser)['overview']['latest'][0]
    assert latest['submission_id'] == current and latest['state'] == 'queued' and latest['score'] is None
    assert latest['previous_best_id'] == previous and latest['previous_best_score'] == 9
    state.transition_bundle_submission(current, 'running')
    state.record_bundle_graded_result(current, result_id='member-next-result', score=3, max_score=10,
                                     diagnostics=[{'message': 'PRIVATE_ONLY'}])
    assert own(browser)['overview']['latest'][0]['score'] is None
    state.publish_bundle_result(current)
    prepare_gradebook(portal)
    result = own(browser)
    assert result['overview']['latest'][0]['score'] == 3
    assert result['overview']['latest'][0]['previous_best_score'] == 9
    assert [item['value'] for item in result['gradebook']['items']] == [0, None, 9.5, '<img src=x onerror=alert(1)>']
    assert 'ONLY-OTHER-STUDENT' not in json.dumps(result) and 'PRIVATE_ONLY' not in json.dumps(result)
    assert browser.request(COURSE_PATH + '?student_key=20260002')[0] == 400


@pytest.mark.parametrize(('extension', 'content', 'mime'), [
    ('.pdf', PDF, 'application/pdf'), ('.zip', ZIP, 'application/zip'),
], ids=['pdf', 'zip'])
def test_member_downloads_only_assigned_pdf_or_zip(material_http, extension, content, mime):
    env = material_http
    path = publish_material(env, filename=KEY + extension, content=content)
    browser = CookieBrowser(env.server)
    data, _ = login(browser)
    assert 'auth_method' not in data
    result = own(browser, 'come2201')
    assert result['links']['materials'] == '/courses/come2201/materials'
    status, _, listing = browser.request(result['links']['materials'])
    assert status == 200 and download_path(path).encode() in listing
    assert_file(browser.request(download_path(path), data={'csrf': result['csrf']}),
                content=content, content_type=mime, extension=extension)
    other = CookieBrowser(env.server)
    other_data, _ = login(other, key='20260002')
    assert other.request(download_path(path), data={'csrf': other_data['csrf']})[0] in {403, 404}
    status, _, _ = api(browser, 'logout', {'csrf': api(browser)[2]['result']['csrf']})
    assert status == 200
    assert browser.request(download_path(path), data={'csrf': result['csrf']})[0] in {401, 403}


@pytest.mark.parametrize('origin', [None, 'null', 'https://other.invalid', 'https://grade.example.edu:20000'])
def test_member_login_rejects_cross_origin_without_issuing_a_session(portal, origin):
    browser = CookieBrowser(portal[0])
    entry = api(browser)[2]['result']
    status, headers, _ = api(browser, 'login', {
        'csrf': entry['csrf'], 'student_key': KEY, 'password': PERSONAL,
    }, origin=origin)
    assert status == 403 and headers.get_all('Set-Cookie') is None
    assert browser.cookie('autograde_member') is None


def test_invalid_csrf_wrong_password_and_rate_limit_cannot_create_a_session(portal):
    browser = CookieBrowser(portal[0])
    entry = api(browser)[2]['result']
    fields = {'csrf': entry['csrf'], 'student_key': KEY, 'password': 'wrong password'}
    assert api(browser, 'login', {**fields, 'csrf': 'forged'})[0] == 403
    for _ in range(5):
        assert api(browser, 'login', fields)[0] == 403
    assert api(browser, 'login', fields)[0] == 429
    assert browser.cookie('autograde_member') is None


def test_one_member_login_grants_only_current_enrollments(portal):
    browser = CookieBrowser(portal[0])
    login(browser)
    assert own(browser, OTHER)['course']['course_key'] == OTHER
    state = portal[2][OTHER].state
    with state._write() as db:
        db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (OTHER,))
    assert browser.request('/student/api/course/' + OTHER)[0] == 403
    assert own(browser)['student_key'] == KEY
    courses = api(browser)[2]['result']['courses']
    assert {row['course_key'] for row in courses if row['enrolled']} == {COURSE}


def test_claim_requires_current_csrf_origin_and_member_assignment_scope(portal):
    browser = CookieBrowser(portal[0])
    data, _ = login(browser)
    payload = {'csrf': data['csrf'], 'assignment_id': 'asn_' + COURSE}
    path = COURSE_PATH + '/claims'
    for origin in (None, 'null', 'https://other.invalid'):
        assert browser.request(path, data=payload, origin=origin)[0] == 403
    assert browser.request(path, data={**payload, 'csrf': 'forged'})[0] == 403
    assert browser.request(path, data={**payload, 'assignment_id': 'asn_' + OTHER})[0] in {403, 404}
    assert browser.request(path, data={**payload, 'student_key': '20260002'})[0] in {400, 403}
    assert own(browser)['student_key'] == KEY


def test_member_password_change_requires_current_password_and_revokes_old_sessions(portal):
    browser = CookieBrowser(portal[0])
    data, _ = login(browser)
    old = browser.cookie('autograde_member')
    updated = 'synthetic new password'
    fields = {'csrf': data['csrf'], 'current_password': PERSONAL,
              'new_password': updated, 'confirm_password': updated}
    status, _, body = api(browser, 'password', {**fields, 'current_password': '999999'})
    assert status == 403 and body['error']['code'] == 'invalid_current_password'
    assert api(browser)[2]['result']['authenticated'] and browser.cookie('autograde_member') == old
    assert api(browser, 'password', {**fields, 'new_password': '111111', 'confirm_password': '111111'})[0] == 400
    status, _, changed = api(browser, 'password', fields)
    assert status == 200 and not changed['result']['authenticated']
    assert request(portal[0], COURSE_PATH, cookie='autograde_member=' + old)[0] == 401
    assert api(browser, 'login', {'csrf': changed['result']['csrf'], 'student_key': KEY, 'password': PERSONAL})[0] == 403
    login(browser, password=updated)
    assert own(browser)['student_key'] == KEY


def test_claim_retry_recovers_original_and_never_reopens_consumed_or_replaced_code(portal):
    web, ide, services, _, _ = portal
    browser = CookieBrowser(web)
    data, _ = login(browser)
    fields = {'csrf': data['csrf'], 'assignment_id': 'asn_' + COURSE}
    path = COURSE_PATH + '/claims'

    def issue(key):
        status, _, raw = browser.request(path, data={**fields, 'request_id': key})
        body = json.loads(raw)
        return status, body['result']['claim'] if status == 200 else body['error']['code']

    assert issue('short')[0] == 400
    first, second = 'ab' * 16, 'cd' * 16
    status, original = issue(first)
    assert status == 200 and issue(first) == (200, original)
    with services[COURSE].state._connection() as db:
        records = db.execute('SELECT * FROM platform_assignment_grants').fetchall()
        assert len(records) == 1 and original['code'] not in str(dict(records[0]))
    status, replacement = issue(second)
    assert status == 200 and replacement['code'] != original['code']
    assert issue(first) == (409, 'claim_attempt_closed')
    assert issue(second) == (200, replacement)
    connect(ide, replacement['code'])
    assert issue(second) == (409, 'claim_attempt_closed')
    with services[COURSE].state._connection() as db:
        assert sorted(row[0] for row in db.execute('SELECT state FROM platform_assignment_grants')) == ['consumed', 'revoked']


def test_concurrent_retry_preserves_expiry_even_after_short_code_tag_collision(portal, monkeypatch):
    import autograde.platform_service as platform
    service = portal[2][COURSE]
    credential = service.state.get_student_password_credential(student_key=KEY, course_key=COURSE)
    assignment = 'asn_' + COURSE
    derive = platform.replayable_assignment_claim_code
    def colliding(secret, grant_id, candidate):
        return 'AK1-2222-2222-2222' if candidate == 0 else derive(secret, grant_id, candidate)
    monkeypatch.setattr(platform, 'replayable_assignment_claim_code', colliding)
    def issue(key):
        return service.create_authenticated_assignment_claim(credential, assignment, attempt_key=key)
    first, _ = issue('first test attempt')
    with ThreadPoolExecutor(max_workers=2) as pool:
        original, replayed = list(pool.map(issue, ['second test attempt'] * 2))
    assert original == replayed and original[0].claim_tag != first.claim_tag
    with service.state._connection() as db:
        assert db.execute('SELECT COUNT(*) FROM platform_assignment_grants').fetchone()[0] == 2
    after_expiry = datetime.fromisoformat(original[0].expires_at) + timedelta(seconds=1)
    monkeypatch.setattr(service, '_now', lambda: after_expiry)
    with pytest.raises(platform.PlatformAPIError) as error:
        issue('second test attempt')
    assert error.value.status == 409 and error.value.code == 'claim_attempt_closed'


@pytest.mark.parametrize('revoke', ['password', 'student', 'enrollment', 'course', 'lockout', 'member'])
def test_member_session_rechecks_live_account_and_course_authority(portal, revoke):
    browser = CookieBrowser(portal[0])
    login(browser)
    state = portal[2][COURSE].state
    old = browser.cookie('autograde_member')
    assert own(browser)['student_key'] == KEY
    if revoke == 'password':
        store = portal[3].members.store
        store.change_password(store.account(KEY), PERSONAL, 'replacement password')
    else:
        with state._write() as db:
            if revoke == 'student':
                db.execute('UPDATE platform_students SET active=0 WHERE student_key=?', (KEY,))
            elif revoke == 'member':
                db.execute('UPDATE student_accounts SET active=0 WHERE student_key=?', (KEY,))
            elif revoke == 'enrollment':
                db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=?', (COURSE,))
            elif revoke == 'course':
                db.execute("UPDATE admin_courses SET status='preparation' WHERE course_key=?", (COURSE,))
            else:
                db.execute("UPDATE platform_student_passwords SET locked_until='2999-01-01T00:00:00Z' WHERE enrollment_id=(SELECT id FROM platform_enrollments WHERE course_key=? LIMIT 1)", (COURSE,))
    status, _, body = request(portal[0], COURSE_PATH, cookie='autograde_member=' + old)
    assert status in {401, 403, 404} and b'overview' not in body
    if revoke in {'student', 'member', 'password'}:
        assert not api(browser)[2]['result']['authenticated']
    else:
        assert own(browser, OTHER)['student_key'] == KEY


@pytest.mark.parametrize('account', ['missing', 'inactive', 'active'])
def test_six_digit_course_password_cannot_create_a_session_or_claim_a_member_identity(portal, account):
    service = portal[2][COURSE]
    state = service.state
    key = '20260002' if account == 'missing' else KEY
    if account == 'missing':
        student = state.upsert_local_student(student_key=key, auth_subject='local:' + key)
        state.upsert_enrollment(student_id=student.id, course_key=COURSE)
    elif account == 'inactive':
        with state._write() as db:
            db.execute('UPDATE student_accounts SET active=0 WHERE student_key=?', (key,))
    service.set_student_password(student_key=key, password='000001')
    browser = CookieBrowser(portal[0])
    entry = api(browser)[2]['result']
    fields = {'csrf': entry['csrf'], 'student_key': key, 'password': '000001'}
    assert api(browser, 'login', fields)[0] == 403
    assert member_login(portal[0], key=key, password='000001')[0] == 403
    assert course_login(portal[0], COURSE, student=key, password='000001')[0] == 403
    assert browser.cookie('autograde_member') is None
    assert browser.request(COURSE_PATH)[0] == 401
    if account == 'active':
        # A stale course verifier cannot be adopted by the member session.
        login(browser)
        assert browser.request(COURSE_PATH)[0] == 403
        assert own(browser, OTHER)['student_key'] == KEY
        members = portal[3].members.store
        members.change_password(members.account(key), PERSONAL, 'renewed-member-password')
        login(browser, password='renewed-member-password')
        assert own(browser)['student_key'] == KEY
    elif account == 'missing':
        assert api(browser, 'register', {**fields, 'password': PERSONAL})[0] == 409
        with state._connection() as db:
            assert not db.execute('SELECT 1 FROM student_accounts WHERE student_key=?', (key,)).fetchone()


@pytest.mark.parametrize('logout_path', ['/student/api/logout', '/student/logout'], ids=['json', 'html'])
def test_unverified_signup_cannot_evict_another_verified_member(portal, logout_path):
    web = portal[0]
    proven = CookieBrowser(web)
    login(proven)
    unverified = CookieBrowser(web)
    assert unverified.signup()[0] == 303
    pending = api(unverified)[2]['result']
    assert not pending['student']['verified']
    assert unverified.request(COURSE_PATH)[0] == 403
    assert unverified.request(logout_path, data={'csrf': pending['csrf']})[0] in {200, 303}
    assert not api(unverified)[2]['result']['authenticated']
    assert own(proven)['student_key'] == KEY


def test_password_rotation_during_projection_cannot_upgrade_an_old_session(portal, monkeypatch):
    browser = CookieBrowser(portal[0])
    login(browser)
    service = portal[2][COURSE]
    store = portal[3].members.store
    original = service.state.get_student_password_credential
    rotated = []

    def replace_before_read(**kwargs):
        if kwargs['course_key'] == COURSE and not rotated:
            rotated.append(True)
            store.change_password(store.account(KEY), PERSONAL, 'replacement password')
        return original(**kwargs)

    monkeypatch.setattr(service.state, 'get_student_password_credential', replace_before_read)
    status, _, body = browser.request(COURSE_PATH)
    assert rotated and status in {401, 403} and b'overview' not in body
    assert not api(browser)[2]['result']['authenticated']


def test_switch_and_logout_cannot_restore_previous_member_cookie(portal):
    web = portal[0]
    key = '20260002'
    register_member(portal[2][COURSE].state, key, [COURSE], password='second student password')
    browser = CookieBrowser(web)
    login(browser)
    previous = browser.cookie('autograde_member')
    current, _ = login(browser, key=key, password='second student password')
    raw_member = browser.cookie('autograde_member')
    assert own(browser)['student_key'] == key
    assert api(browser, 'logout', {'csrf': current['csrf']})[0] == 200
    assert browser.cookie('autograde_member') is None
    assert not api(browser)[2]['result']['authenticated']
    for invalid in (previous, raw_member):
        assert request(web, COURSE_PATH, cookie='autograde_member=' + invalid)[0] == 401


def test_member_login_retains_separate_privacy_choices_per_course(portal):
    browser = CookieBrowser(portal[0])
    data, _ = login(browser)
    status, _, raw = browser.request('/student/api/privacy')
    assert status == 200, raw
    overview = json.loads(raw)['result']
    assert overview['student_key'] == KEY
    assert {row['course_key'] for row in overview['consents']} == {COURSE, OTHER}
    status, _, raw = browser.request(COURSE_PATH + '/privacy')
    assert status == 200, raw
    result = json.loads(raw)['result']
    status, _, raw = browser.request(COURSE_PATH + '/privacy', data={
        'csrf': data['csrf'], 'decision': 'declined', 'policy_version': result['policy']['version'],
        'revision': str(result['revision']),
    })
    assert status == 200, raw
    assert json.loads(raw)['result']['decision'] == 'declined'

    status, _, raw = browser.request('/student/api/privacy')
    assert status == 200
    assert {row['course_key']: row['decision'] for row in json.loads(raw)['result']['consents']} == {
        COURSE: 'declined', OTHER: 'unanswered',
    }
