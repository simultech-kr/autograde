"""Personal password change and recovery over real HTTP with isolated students and credentials."""
import pytest

from autograde.platform_auth import verify_student_password
from autograde.platform_state import PlatformAccessDenied
from autograde.student_registration import RegistrationError
from test_course_portal import portal, register_member, request, cookie, csrf, claim, connect, WEB
from test_student_registration import member_login
from test_student_membership_api import api as membership_api, CookieBrowser, register, activation, KEY as API_KEY


KEY = '20260001'
PASSWORD = 'student-pass-2026'
CHANGED = 'updated private student password'


def test_password_change_requires_current_member_session_origin_csrf_and_confirmation(portal):
    web, _, _, facade, _ = portal
    path = '/student/password'
    assert request(web, path)[0] == 403
    status, headers, _ = member_login(web, key=KEY, password=PASSWORD)
    assert status == 303
    session = cookie(headers)
    status, _, body = request(web, path, cookie=session)
    assert status == 200
    fields = {'csrf': csrf(body), 'current_password': PASSWORD, 'new_password': CHANGED, 'confirm_password': CHANGED}
    assert request(web, path, method='POST', cookie=session, origin='https://other.invalid', data=fields)[0] == 403
    assert request(web, path, method='POST', cookie=session, origin=WEB, data={**fields, 'csrf': 'wrong'})[0] == 403
    for changes in ({'confirm_password': 'not the same password'}, {'new_password': '123456', 'confirm_password': '123456'}, {'student_key': '20260002'}):
        assert request(web, path, method='POST', cookie=session, origin=WEB, data={**fields, **changes})[0] == 400
    assert facade.members.store.authenticate(KEY, PASSWORD)['verified']


def test_change_password_requires_current_password_and_revokes_all_old_auth(portal):
    web, api, services, _, _ = portal
    _, tokens = connect(api, claim(web, 'come3105'))
    _, headers, _ = member_login(web, key=KEY, password=PASSWORD)
    member = cookie(headers)
    status, _, body = request(web, '/student/password', cookie=member)
    assert status == 200 and b'name="confirm_password"' in body
    fields = {'csrf': csrf(body), 'current_password': PASSWORD, 'new_password': CHANGED, 'confirm_password': CHANGED}
    for changes in ({'current_password': 'incorrect current password'}, {'confirm_password': 'mismatch'}):
        status, _, error = request(web, '/student/password', method='POST', cookie=member, origin=WEB, data={**fields, **changes})
        assert status in {400, 403}
        assert PASSWORD.encode() not in error and CHANGED.encode() not in error
        assert b'name="confirm_password"' in error
    assert request(api, '/v1/assignments', token=tokens['access_token'])[0] == 200
    status, headers, _ = request(web, '/student/password', method='POST', cookie=member, origin=WEB, data=fields)
    assert status == 303 and headers['Location'] == '/student/login'
    assert request(web, '/student/account', cookie=member)[0] == 403
    assert request(web, '/student/api/course/come2201', cookie=member)[0] == 401
    assert member_login(web, key=KEY, password=PASSWORD)[0] == 403
    assert request(api, '/v1/assignments', token=tokens['access_token'])[0] == 401
    assert member_login(web, key=KEY, password=CHANGED)[0] == 303
    for course in services:
        credential = services[course].state.get_student_password_credential(student_key=KEY, course_key=course)
        assert verify_student_password(CHANGED, credential.password_hash)


def test_reusing_current_password_is_rejected_without_changing_account(portal):
    facade = portal[3]
    account = facade.members.store.account(KEY)
    with pytest.raises(RegistrationError, match='다른'):
        facade.members.store.change_password(account, PASSWORD, PASSWORD)
    assert facade.members.store.account(KEY)['password_hash'] == account['password_hash']


def test_password_change_rechecks_previous_verifier_before_writing(portal):
    store = portal[3].members.store
    old = store.account(KEY)
    store.change_password(old, PASSWORD, CHANGED)
    with pytest.raises(PlatformAccessDenied):
        store.change_password(old, CHANGED, 'stale session cannot overwrite')
    assert store.authenticate(KEY, CHANGED)['verified']


def test_api_confirmation_is_required_for_change_and_reset(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    data = register(browser)
    fields = {'csrf': data['csrf'], 'current_password': 'synthetic member api password', 'new_password': CHANGED}
    assert membership_api(browser, 'password', fields)[0] == 400
    assert membership_api(browser, 'password', {**fields, 'confirm_password': 'different'})[0] == 400
    assert membership_api(browser)[2]['result']['authenticated']
    code = activation(facade.members.store)
    data = membership_api(browser, 'activate', {'csrf': data['csrf'], 'token': code})[2]['result']
    recovery = facade.members.store.issue_token('come3105', API_KEY, 'reset', actor='test-admin', reason='synthetic verified identity')['token']
    reset = {'csrf': data['csrf'], 'student_key': API_KEY, 'token': recovery, 'new_password': CHANGED}
    assert membership_api(browser, 'reset', reset)[0] == 400
    assert membership_api(browser, 'reset', {**reset, 'confirm_password': 'different'})[0] == 400
    assert membership_api(browser, 'reset', {**reset, 'confirm_password': CHANGED})[0] == 200


def test_password_change_preserves_other_students_and_inactive_enrollments(portal):
    _, _, services, facade, _ = portal
    service = services['come3105']
    state = service.state
    register_member(state, '20260002', ['come3105'], password='second student password')
    current = state.get_student_password_credential(student_key=KEY, course_key='come3105')
    state.upsert_enrollment(student_id=current.student_id, course_key='come2201', active=False)
    before = state.get_student_password_credential(student_key='20260002', course_key='come3105').password_hash
    facade.members.store.change_password(facade.members.store.account(KEY), PASSWORD, CHANGED)
    assert before == state.get_student_password_credential(student_key='20260002', course_key='come3105').password_hash
    with state._connection() as db:
        assert db.execute('SELECT active FROM platform_enrollments WHERE student_id=? AND course_key=?', (current.student_id, 'come2201')).fetchone()['active'] == 0


def test_password_change_does_not_restore_credentials_for_closed_courses(portal):
    _, _, services, facade, _ = portal
    state = services['come3105'].state
    account = facade.members.store.account(KEY)
    # Simulate a closed course whose enrollment row is still present.
    # Updating a password in another course must never rebuild its credential.
    with state._write() as db:
        db.execute("UPDATE admin_courses SET status='archived' WHERE course_key='come2201'")
        db.execute("DELETE FROM platform_student_passwords WHERE enrollment_id IN (SELECT id FROM platform_enrollments WHERE course_key='come2201')")
    facade.members.store.change_password(account, PASSWORD, CHANGED)
    with state._connection() as db:
        assert not db.execute("SELECT 1 FROM platform_student_passwords p JOIN platform_enrollments e ON e.id=p.enrollment_id WHERE e.course_key='come2201'").fetchone()
