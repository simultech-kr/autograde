"""Classroom grants follow a personal instructor login, including its expiry."""
import sqlite3
from types import SimpleNamespace

import pytest

from autograde.instructor_account_web import LOGIN_PATH
from autograde.instructor_sessions import COOKIE, IDLE_AGE, MAX_AGE, totp
from autograde.platform_service import PlatformAPIError
from test_course_portal import cookie, csrf, request
from test_instructor_browser_auth import PASSWORD, browser_http, login
from test_instructor_web import WEB, setup


@pytest.fixture
def seat(browser_http, monkeypatch):
    server, web, identities = browser_http
    auth = identities.browser
    now = [auth.clock()]
    monkeypatch.setattr(auth, 'clock', lambda: now[0])
    disconnected = []

    def disconnect(sid):
        assert not auth.active_session_id(sid)
        disconnected.append(sid)

    web.google = SimpleNamespace(disconnect=disconnect)
    return server, auth, now, disconnected


def _login(server, auth, username='teacher'):
    status, headers, _ = login(server, username)
    assert status == 303
    jar = cookie(headers)
    assert jar.startswith(COOKIE + '=')
    return jar, auth.session(jar.split('=', 1)[1], allow_enrollment=True, touch=False)


def _post(server, path, jar, **data):
    return request(server, path, method='POST', cookie=jar, origin=WEB, data=data)


def test_binding_lookup_is_read_only_and_does_not_reset_idle_age(seat, monkeypatch):
    server, auth, now, _ = seat
    jar, session = _login(server, auth)
    sid = session['sid']
    for invalid in (None, 1, '', jar.split('=', 1)[1], session['scope'], 'a' * 64):
        assert not auth.active_session_id(invalid)
    connect = auth.identities._connect

    def read_only(*, read_only):
        assert read_only is True
        return connect(read_only=True)

    monkeypatch.setattr(auth.identities, '_connect', read_only)
    now[0] += IDLE_AGE - 1
    assert auth.active_session_id(sid)
    now[0] += 1
    assert not auth.active_session_id(sid)


@pytest.mark.parametrize('reason', ['expired', 'revision', 'disabled', 'revoked', 'unavailable'])
def test_invalid_teacher_grant_binding_fails_closed(seat, reason, monkeypatch):
    server, auth, now, _ = seat
    _, session = _login(server, auth)
    sid = session['sid']
    assert auth.active_session_id(sid)
    if reason == 'expired':
        now[0] += MAX_AGE
        with auth.identities._connect() as db:
            db.execute('UPDATE instructor_browser_sessions SET touched=? WHERE digest=?', (now[0], sid))
    elif reason == 'revision':
        auth.identities.set_grant('teacher', 'come2201', allowed=False)
    elif reason == 'disabled':
        auth.identities.set_active('teacher', False)
    elif reason == 'revoked':
        auth.revoke('teacher')
    else:
        def unavailable(**kwargs):
            raise sqlite3.OperationalError('unavailable')
        monkeypatch.setattr(auth.identities, '_connect', unavailable)
    assert not auth.active_session_id(sid)


def test_only_the_authenticated_browser_can_disconnect_itself(seat):
    server, auth, _, disconnected = seat
    jar, first = _login(server, auth)
    _, second = _login(server, auth)
    status, headers, _ = _post(server, '/instructor/logout', jar, csrf=second['csrf'])
    assert status == 403 and 'Set-Cookie' not in headers and not disconnected
    assert auth.active_session_id(first['sid']) and auth.active_session_id(second['sid'])
    assert _post(server, '/instructor/logout', jar, csrf=first['csrf'])[0] == 303
    assert disconnected == [first['sid']] and auth.active_session_id(second['sid'])


def test_mfa_confirmation_disconnects_the_enrollment_session_only(seat):
    server, auth, now, disconnected = seat
    _, peer = _login(server, auth)
    jar, session = _login(server, auth, 'owner')
    assert not auth.active_session_id(session['sid'])
    seed = auth.begin_enrollment(jar.split('=', 1)[1])
    status, headers, _ = _post(server, '/instructor/account/mfa/confirm', jar,
                               csrf=session['csrf'], factor=totp(seed, int(now[0]) // 30))
    assert status == 200 and disconnected == [session['sid']]
    fresh = auth.session(cookie(headers).split('=', 1)[1])
    assert auth.active_session_id(fresh['sid']) and auth.active_session_id(peer['sid'])


def test_password_change_disconnects_only_after_success(seat):
    server, auth, _, disconnected = seat
    jar, session = _login(server, auth)
    password = PASSWORD + '-updated'
    form = dict(csrf=session['csrf'], current_password=PASSWORD, new_password=password)
    path = '/instructor/account/password'
    assert _post(server, path, jar, **form, confirm_password='mismatch')[0] == 400
    assert not disconnected and auth.active_session_id(session['sid'])
    assert _post(server, path, jar, **form, confirm_password=password)[0] == 303
    assert disconnected == [session['sid']]


def test_stale_login_tab_cannot_evict_an_active_browser(seat):
    server, auth, now, disconnected = seat
    old, first = _login(server, auth)
    now[0] += 120
    _, second = _login(server, auth)
    _, headers, form = request(server, LOGIN_PATH)
    jar = cookie(headers) + '; ' + old
    values = dict(csrf=csrf(form), username='teacher', password=PASSWORD)
    status, headers, _ = _post(server, LOGIN_PATH, jar, **values)
    assert status == 409 and 'Set-Cookie' not in headers and not disconnected
    assert auth.active_session_id(first['sid'])
    now[0] += IDLE_AGE - 120
    assert _post(server, LOGIN_PATH, jar, **dict(values, password='incorrect'))[0] == 401
    assert not disconnected
    assert _post(server, LOGIN_PATH, jar, **values)[0] == 303
    assert disconnected == [first['sid']] and auth.active_session_id(second['sid'])


def test_cookie_rotation_is_atomic_and_preserves_other_browsers_at_capacity(seat, monkeypatch):
    _, auth, now, disconnected = seat
    tokens = []
    for _ in range(5):
        tokens.append(auth.login('teacher', PASSWORD)[0])
        now[0] += 1
    seats = [auth.session(token)['sid'] for token in tokens]
    replace = dict(replace_token=tokens[-1], on_replaced=disconnected.append)

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError('simulated audit failure')

    with monkeypatch.context() as patch:
        patch.setattr(auth.identities, '_audit', fail)
        with pytest.raises(sqlite3.OperationalError):
            auth.login('teacher', PASSWORD, **replace)
    assert not disconnected and all(auth.active_session_id(sid) for sid in seats)
    fresh, _ = auth.login('teacher', PASSWORD, **replace)
    assert disconnected == [seats[-1]] and not auth.active_session_id(seats[-1])
    assert all(auth.active_session_id(sid) for sid in seats[:-1])
    assert auth.active_session_id(auth.session(fresh)['sid'])
    with pytest.raises(PlatformAPIError):
        auth.session(tokens[-1])
