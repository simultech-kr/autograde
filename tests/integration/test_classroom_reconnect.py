"""A Classroom connection is scoped to the teacher who started it, including late replies."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.parse import parse_qs, urlsplit

import pytest

from autograde.google_auth_web import GoogleAuth
from autograde.google_provider import GoogleIdentity, GoogleProviderError
from autograde.instructor_sessions import IDLE_AGE
from test_course_portal import cookie, request
from test_google_login import Provider, callback
from test_instructor_browser_auth import browser_http, login
from test_instructor_web import setup, WEB


class Consent(Provider):
    def __init__(self):
        super().__init__()
        self.waiting, self.resume = Event(), Event()
        self.reads = 0

    def exchange(self, *, code, role, **kwargs):
        assert role == 'teacher'
        self.exchanges.append(code)
        if code.startswith('slow'):
            self.waiting.set()
            assert self.resume.wait(10)
        if code.endswith('error'):
            raise GoogleProviderError('연결을 확인하세요.')
        return GoogleIdentity('faculty', 'faculty@example.test', code)

    def courses(self, token):
        self.reads += 1
        return [dict(id='1', name='second' if token == 'new' else 'first')]


class Teacher:
    def __init__(self, server, web, identities):
        self.server = server
        self.portal = server.facade
        self.provider = Consent()
        self.google = self.portal.google = web.google = GoogleAuth(self.portal, self.provider)
        self.auth = identities.browser
        status, headers, _ = login(server)
        assert status == 303
        self.cookie = cookie(headers)
        self.session = self.auth.session(self.cookie.split('=', 1)[1], touch=False)

    def post(self, path):
        return request(self.server, path, cookie=self.cookie, method='POST', origin=WEB,
                       data={'csrf': self.session['csrf']})

    def begin(self, code):
        status, headers, _ = self.post('/instructor/google/connect')
        assert status == 303
        state = parse_qs(urlsplit(headers['Location']).query)['state'][0]
        # A Strict instructor cookie can be absent after a cross-site redirect.
        return lambda: request(self.server, callback(state, code=code), cookie=cookie(headers))

    def courses(self):
        return self.google.courses(self.session)

    def logout(self):
        assert self.post('/instructor/logout')[0] == 303


@pytest.fixture
def teacher(browser_http):
    return Teacher(*browser_http)


def refused(result):
    status, headers, _ = result
    assert status == 403 and 'Set-Cookie' not in headers


@pytest.mark.parametrize('step', ['replace', 'retry', 'error', 'logout', 'revoked', 'expired'])
def test_inflight_callback_cannot_change_fresh_connection_or_restore_access(teacher, step):
    old = teacher.begin('slow-error' if step == 'error' else 'slow')
    with ThreadPoolExecutor(max_workers=1) as pool:
        late = pool.submit(old)
        try:
            assert teacher.provider.waiting.wait(5)
            if step == 'logout':
                teacher.logout()
            elif step == 'revoked':
                teacher.auth.identities.set_grant('teacher', 'come2201', allowed=False)
            elif step == 'expired':
                teacher.google.clock = lambda: float('inf')
            else:
                new = teacher.begin('new')
                if step == 'replace':
                    assert new()[0] == 200
                    assert teacher.courses()[0]['name'] == 'second'
        finally:
            teacher.provider.resume.set()
        refused(late.result(timeout=5))
    if step in ('retry', 'error'):
        assert new()[0] == 200
    if step in ('retry', 'replace', 'error'):
        assert teacher.courses()[0]['name'] == 'second'
    else:
        assert teacher.courses() is None and teacher.provider.reads == 0
    assert not teacher.google._exchanging and not teacher.google._flows


@pytest.mark.parametrize('step', ['logout', 'idle', 'revoked'])
@pytest.mark.parametrize('completed', [False, True])
def test_session_end_retires_pending_and_active_grants(teacher, step, completed, monkeypatch):
    accept = teacher.begin('new')
    if completed:
        assert accept()[0] == 200
    if step == 'logout':
        teacher.logout()
    elif step == 'idle':
        now = teacher.auth.clock() + IDLE_AGE + 1
        monkeypatch.setattr(teacher.auth, 'clock', lambda: now)
    else:
        teacher.auth.identities.set_grant('teacher', 'come2201', allowed=False)
    refused(accept())
    assert teacher.courses() is None and teacher.provider.reads == 0
    assert len(teacher.provider.exchanges) == int(completed)


def test_logout_during_classroom_read_does_not_publish_results(teacher, monkeypatch):
    assert teacher.begin('new')()[0] == 200

    def read(_):
        teacher.logout()
        return [{'id': '1', 'name': 'class'}]

    monkeypatch.setattr(teacher.provider, 'courses', read)
    with pytest.raises(ValueError, match='만료'):
        teacher.courses()
    assert teacher.courses() is None
