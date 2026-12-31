"""Personal account errors keep the signed-in workspace and support a safe retry."""
import re

import pytest

from autograde.instructor_sessions import totp
from test_course_portal import cookie, csrf, request
from test_instructor_browser_auth import PASSWORD, browser_http, login
from test_instructor_grant_picker import admin
from test_instructor_portal import Elements
from test_instructor_stable_menu import Menus
from test_instructor_web import WEB, Forms, setup


ACCOUNT = '/instructor/account'
NEW_PASSWORD = 'synthetic-changed-password'


@pytest.mark.parametrize('action,correct_password,status', [
    ('password', True, 400),  # New password and confirmation differ.
    ('password', False, 401),
    ('mfa', False, 401),
])
def test_personal_error_keeps_menus_and_blank_retry_form(browser_http, action, correct_password, status):
    server, _, _ = browser_http
    session = cookie(login(server)[1])
    before, _, original = request(server, ACCOUNT, cookie=session)
    assert before == 200
    path = ACCOUNT + '/' + action
    fields = {'current_password': PASSWORD if correct_password else 'incorrect-current-password'}
    if action == 'password':
        fields.update(new_password=NEW_PASSWORD, confirm_password=(
            'mistyped-new-password' if correct_password else NEW_PASSWORD), factor='synthetic-unused-code')
    actual, headers, page = request(server, path, method='POST', origin=WEB, cookie=session,
                                    data={'csrf': csrf(original), **fields})
    assert actual == status
    assert headers['Cache-Control'] == 'no-store'
    html = page.decode()
    assert '<h2>내 교수자 계정</h2>' in html
    assert 'data-parent-link href="/instructor"' in html
    assert 'role="alert"' in html
    previous, current = Menus(original.decode()), Menus(html)
    assert current.primary == previous.primary and '/instructor' in current.primary
    assert current.utility == previous.utility and ACCOUNT in current.utility
    assert current.ids == previous.ids and current.ids
    assert all(value not in html for value in fields.values())
    assert 'otpauth:' not in html
    inputs = [item for item in Elements(html).all('input')
              if item.get('type') == 'password' or item.get('name') == 'factor']
    assert {'current_password', 'new_password', 'confirm_password'} <= {item['name'] for item in inputs}
    assert not any(item.get('value') for item in inputs)
    retry, = [form for form in Forms(html).forms if form['action'] == path and form['method'] == 'post']
    corrected = {'current_password': PASSWORD}
    if action == 'password':
        corrected.update(new_password=NEW_PASSWORD, confirm_password=NEW_PASSWORD)
    result, response, content = request(server, path, method='POST', origin=WEB, cookie=session,
                                        data={**retry['fields'], **corrected})
    if action == 'mfa':
        assert result == 200 and b'otpauth:' in content
    else:
        assert result == 303 and response['Location'] == '/instructor/login'
        assert 'Max-Age=0' in response['Set-Cookie']
        assert request(server, ACCOUNT, cookie=session)[1]['Location'] == '/instructor/login'
        assert login(server)[0] == 401


@pytest.mark.parametrize('username', ['owner', 'teacher'])
def test_enrollment_retry_keeps_the_same_key_private_and_preserves_attempt_limit(
        browser_http, username, monkeypatch):
    server, _, store = browser_http
    now = store.browser.clock()
    monkeypatch.setattr(store.browser, 'clock', lambda: now)
    session = cookie(login(server, username)[1])
    status, _, account = request(server, ACCOUNT, cookie=session)
    assert status == 200
    if username == 'owner':
        assert b'data-parent-link href="/"' in account and b'href="/instructor"' not in account
    status, _, start = request(server, ACCOUNT + '/mfa', method='POST', origin=WEB, cookie=session,
                               data={'csrf': csrf(account), 'current_password': PASSWORD})
    assert status == 200
    key = re.search(rb'<code>([A-Z2-7]{32})</code>', start)[1]
    token = csrf(start)
    confirm = ACCOUNT + '/mfa/confirm'

    def post(factor):
        return request(server, confirm, method='POST', origin=WEB, cookie=session,
                       data={'csrf': token, 'factor': factor})

    for expected in (401, 401, 401, 401, 401, 429):
        status, headers, response = post('invalid-secret')
        assert status == expected and headers['Cache-Control'] == 'no-store'
        assert 'Set-Cookie' not in headers
        if expected == 429:
            assert headers['Retry-After'] == '60'
        assert not any(value in response for value in (
            key, b'otpauth:', b'invalid-secret', b'portal-navigation', b'come2201', b'RC-'))
        assert b'role="alert"' in response and b'data-parent-link href="/instructor/account"' in response
        assert csrf(response) == token
        form, = Forms(response.decode()).forms
        assert form['action'] == confirm and not form['fields'].get('factor')
    now += 61
    status, headers, page = post(totp(key.decode(), int(now) // 30))
    assert status == 200 and page.count(b'RC-') == 8
    assert cookie(headers) != session
    assert request(server, ACCOUNT, cookie=session)[0] == 303
    assert request(server, '/instructor', cookie=cookie(headers))[0] == 200


def test_password_validation_preserves_single_use_recovery_code(browser_http, admin):
    server, _, store = browser_http
    session, codes = admin
    recovery = codes.pop()
    account = request(server, ACCOUNT, cookie=session)[2]
    fields = dict(csrf=csrf(account), current_password=PASSWORD, factor=recovery)
    for new, confirm, expected in ((NEW_PASSWORD, 'different', 400), ('short', 'short', 400),
                                   (NEW_PASSWORD, NEW_PASSWORD, 303)):
        status, _, body = request(server, ACCOUNT + '/password', method='POST', origin=WEB, cookie=session,
                                  data=dict(fields, new_password=new, confirm_password=confirm))
        assert status == expected and recovery.encode() not in body
    assert request(server, ACCOUNT, cookie=session)[0] == 303
    assert sum(r['action'] == 'mfa_recovery_used' for r in store.browser.audit()) == 1


def test_revoked_session_cannot_render_account_or_retry_form(browser_http, monkeypatch):
    from autograde.platform_service import PlatformAPIError

    server, _, store = browser_http
    session = cookie(login(server)[1])
    account = request(server, ACCOUNT, cookie=session)[2]

    def invalidate(*args):
        store.browser.revoke('teacher')
        raise PlatformAPIError(401, 'instructor_login_required', '재인증 필요')

    monkeypatch.setattr(store.browser, 'reauthenticate', invalidate)
    status, _, body = request(server, ACCOUNT + '/mfa', method='POST', origin=WEB, cookie=session,
                              data=dict(csrf=csrf(account), current_password=PASSWORD))
    assert status == 401
    assert not any(value in body for value in (b'portal-navigation', b'teacher', b'come2201', b'<form'))
