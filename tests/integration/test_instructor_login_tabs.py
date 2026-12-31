"""A login form and an authenticated instructor have distinct cookie scopes."""
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from urllib.parse import urlencode

import pytest

from autograde.instructor_account_web import LOGIN_COOKIE, LOGIN_PATH
from autograde.instructor_sessions import COOKIE, IDLE_AGE, MAX_AGE
from autograde.platform_auth import sign_browser_value
from autograde.platform_service import PlatformAPIError
from test_course_portal import cookie, csrf, request
from test_instructor_browser_auth import browser_http, login, PASSWORD
from test_instructor_web import setup, WEB


def _form(page, username='teacher'):
    return dict(username=username, password=PASSWORD, csrf=csrf(page), factor='')


def test_only_same_origin_stale_login_navigation_gets_html_before_reading_any_body(browser_http):
    server, _, _ = browser_http
    for origin, accept, html in ((WEB, 'text/html,application/xhtml+xml', True),
                                 (WEB, 'application/json', False),
                                 ('https://foreign.invalid', 'text/html', False)):
        conn = HTTPConnection(*server.server_address[:2], timeout=3)
        try:
            conn.putrequest('POST', LOGIN_PATH)
            conn.putheader('Origin', origin)
            conn.putheader('Accept', accept)
            conn.putheader('Content-Type', 'application/x-www-form-urlencoded')
            conn.putheader('Content-Length', '100')
            conn.endheaders()  # Deliberately omit the announced body. Preflight must not wait for it.
            reply = conn.getresponse()
            body = reply.read()
            assert reply.status == 403 and not reply.getheader('Set-Cookie')
            assert reply.getheader('Cache-Control') == 'no-store'
            if html:
                assert reply.headers.get_content_type() == 'text/html'
                assert b'href="/instructor/login"' in body and b'<form' not in body
            else:
                assert reply.headers.get_content_type() == 'application/json'
        finally:
            conn.close()


def test_open_two_login_forms_then_sign_in_from_the_first(browser_http):
    server, _, _ = browser_http
    status, headers, first = request(server, LOGIN_PATH)
    entry = cookie(headers)
    item = SimpleCookie(headers['Set-Cookie'])[LOGIN_COOKIE]
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert item['path'] == LOGIN_PATH and item['max-age'] == '600' and not item['domain']
    assert item['httponly'] and item['secure'] and item['samesite'] == 'Strict'
    status, headers, second = request(server, LOGIN_PATH, cookie=entry)
    assert status == 200 and 'Set-Cookie' not in headers and csrf(first) == csrf(second)
    status, headers, retry = request(server, LOGIN_PATH, method='POST', cookie=entry, origin=WEB,
                                     data={**_form(second), 'password': 'incorrect'})
    assert status == 401 and 'Set-Cookie' not in headers and csrf(first) == csrf(retry)

    # Read both Set-Cookie fields. The normal fixture projects headers to a dict.
    conn = HTTPConnection(*server.server_address[:2], timeout=10)
    try:
        conn.request('POST', LOGIN_PATH, urlencode(_form(first)),
                     {'Origin': WEB, 'Cookie': entry, 'Content-Type': 'application/x-www-form-urlencoded'})
        reply = conn.getresponse()
        reply.read()
        assert reply.status == 303 and reply.getheader('Location') == '/instructor'
        fields = reply.headers.get_all('Set-Cookie')
        assert len(fields) == 2
        jar = SimpleCookie()
        for line in fields:
            jar.load(line)
    finally:
        conn.close()
    assert jar[LOGIN_COOKIE]['max-age'] == '0' and jar[LOGIN_COOKIE]['path'] == LOGIN_PATH
    assert jar[COOKIE]['max-age'] == str(MAX_AGE) and jar[COOKIE]['path'] == '/'
    assert jar[COOKIE]['httponly'] and jar[COOKIE]['secure'] and jar[COOKIE]['samesite'] == 'Strict'
    session = COOKIE + '=' + jar[COOKIE].value
    assert request(server, '/instructor/account', cookie=session)[0] == 200
    assert request(server, '/instructor/api/v1/bootstrap', cookie=entry)[0] == 401


@pytest.mark.parametrize('username,target', [('teacher', '/instructor'), ('owner', '/instructor/account')])
def test_a_signed_in_or_enrolling_browser_cannot_be_switched_by_a_stale_tab(browser_http, username, target,
                                                                            monkeypatch):
    server, _, identities = browser_http
    _, headers, first = request(server, LOGIN_PATH)
    entry = cookie(headers)
    _, headers, _ = login(server, username)
    session = cookie(headers)
    status, headers, _ = request(server, LOGIN_PATH, cookie=session)
    assert status == 303 and headers['Location'] == target and 'Set-Cookie' not in headers
    # Normally the login cookie has been cleared. Even with an entry cookie
    # from an overlapping GET, a stale tab must not attempt to log in again.
    monkeypatch.setattr(identities.browser, 'login', lambda *args: pytest.fail('unexpected account switch'))
    for jar, expected in ((session, 403), (entry + '; ' + session, 409)):
        status, headers, body = request(server, LOGIN_PATH, method='POST', cookie=jar, origin=WEB,
                                        data=_form(first, 'reader'))
        assert status == expected and 'Set-Cookie' not in headers
        if expected == 409:
            assert f'href="{target}"'.encode() in body and b'password' not in body
    assert request(server, '/instructor/account', cookie=session)[0] == 200
    assert request(server, '/instructor/api/v1/bootstrap', cookie=session)[0] == (200 if username == 'teacher' else 403)


def test_login_probe_does_not_extend_idle_session_or_hide_auth_errors(browser_http, monkeypatch):
    server, _, identities = browser_http
    auth = identities.browser
    now = auth.clock()
    monkeypatch.setattr(auth, 'clock', lambda: now)
    session = cookie(login(server)[1])
    now += IDLE_AGE - 10
    assert request(server, LOGIN_PATH, cookie=session)[0] == 303
    now += 11
    status, headers, _ = request(server, LOGIN_PATH, cookie=session)
    assert status == 200 and cookie(headers).startswith(LOGIN_COOKIE + '=')
    assert request(server, '/instructor/api/v1/bootstrap', cookie=session)[0] == 401

    def unavailable(*args, **kwargs):
        raise PlatformAPIError(503, 'instructor_identity_unavailable', '잠시 후 다시 시도하세요.')

    monkeypatch.setattr(auth, 'session', unavailable)
    status, headers, _ = request(server, LOGIN_PATH, cookie=session)
    assert status == 503 and 'Set-Cookie' not in headers


def test_login_expired_invalid_or_misnamed_entry_requires_a_new_form(browser_http):
    server, web, _ = browser_http
    _, headers, page = request(server, LOGIN_PATH)
    expired = sign_browser_value(web.secret, 'instructor-login', {'csrf': csrf(page)}, lifetime_seconds=600, now=1)
    for jar in (cookie(headers).replace(LOGIN_COOKIE, COOKIE), LOGIN_COOKIE + '=' + expired, LOGIN_COOKIE + '=broken'):
        assert request(server, LOGIN_PATH, cookie=jar, method='POST', origin=WEB, data=_form(page))[0] == 403
        status, new, fresh = request(server, LOGIN_PATH, cookie=jar)
        assert status == 200 and csrf(fresh) != csrf(page) and cookie(new).startswith(LOGIN_COOKIE + '=')
