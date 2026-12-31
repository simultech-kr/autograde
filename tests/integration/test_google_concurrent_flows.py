"""Parallel Google browser tabs sharing one cookie jar and one loopback portal."""
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
import threading
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from test_course_portal import WEB, portal
from test_google_login import LOGIN, _current, callback, google, upload
from test_student_browser_sessions import CookieBrowser


TEACHER = {'sid': 'prof-a'}
RENEW = 'b' * 32


@pytest.fixture
def tabs(portal, google, monkeypatch):
    web, _, _, facade, _ = portal
    auth, provider, roster = google
    upload(roster)
    browser = CookieBrowser(web)
    # The single-flow fixture checks only its last authorization. Associate
    # each synthetic provider code with the request that actually issued it.
    pending = {}
    exchange = provider.exchange

    def by_code(*, code, **kwargs):
        provider.params = pending.pop(code)
        return exchange(code='valid/temporary', **kwargs)

    monkeypatch.setattr(provider, 'exchange', by_code)

    def begin(intent):
        if intent == 'teacher':
            # Same authorized controller entry as test_google_login. Feed
            # its cookie(s) through the same browser path and lifetime rules.
            response = auth.connect(TEACHER)
            assert response.status == 303
            headers = response.headers
            jar = Message()
            values = headers['Set-Cookie']
            for value in (values,) if isinstance(values, str) else values:
                jar['Set-Cookie'] = value
            browser.jar.extract_cookies(SimpleNamespace(info=lambda: jar),
                                        Request(WEB + '/instructor/google/connect'))
        else:
            assert intent in ('student', 'renew')
            path = LOGIN if intent == 'student' else LOGIN + '?renew=' + RENEW
            status, headers, _ = browser.request(path)
            assert status == 303
        state = parse_qs(urlsplit(headers['Location']).query)['state'][0]
        assert provider.params['state'] == state
        assert provider.params['role'] == ('teacher' if intent == 'teacher' else 'student')
        code = 'temporary-' + str(len(provider.exchanges) + len(pending))
        pending[code] = provider.params
        return SimpleNamespace(intent=intent, accept=callback(state, code=code),
                               cancel=callback(state, error='access_denied'))

    def finish(flow):
        status, headers, body = browser.request(flow.accept)
        assert status == (303 if flow.intent == 'student' else 200)
        assert 'sensitive-test-token' not in str(headers) and b'sensitive-test-token' not in body
        if flow.intent == 'teacher':
            assert b'/instructor/google' in body
        elif flow.intent == 'student':
            assert headers['Location'] == '/app/student'
        else:
            assert '로그인 연장 완료' in body.decode()
        assert browser.request(flow.accept)[0] == 403

    return SimpleNamespace(begin=begin, finish=finish, browser=browser, auth=auth,
                           facade=facade, provider=provider)


def assert_both(tabs):
    boot = _current(tabs.browser)
    assert boot['student'] == {'student_key': '00001234', 'verified': True, 'login_provider': 'google'}
    assert 'gmail.com' not in str(boot) and 'sensitive-test-token' not in str(boot)
    assert tabs.auth.courses(TEACHER)[0]['id'] == '123'
    assert tabs.auth.courses({'sid': 'prof-b'}) is None
    assert not tabs.provider.roster_reads


@pytest.mark.parametrize('intents', [('teacher', 'student'), ('student', 'teacher')])
@pytest.mark.parametrize('reverse', [True, False])
def test_classroom_and_signin_complete_in_either_order(tabs, intents, reverse):
    flows = [tabs.begin(intent) for intent in intents]
    first, last = reversed(flows) if reverse else flows
    tabs.finish(first)
    assert _current(tabs.browser)['authenticated'] == (first.intent == 'student')
    assert (tabs.auth.courses(TEACHER) is not None) == (first.intent == 'teacher')
    tabs.finish(last)
    assert_both(tabs)


@pytest.mark.parametrize('other,aborted', [('teacher', 'student'), ('student', 'teacher')])
def test_cancel_and_retry_preserves_other_pending_tab(tabs, other, aborted):
    kept, cancelled = tabs.begin(other), tabs.begin(aborted)
    assert tabs.browser.request(cancelled.cancel)[0] == 403
    assert tabs.browser.request(cancelled.accept)[0] == 403
    assert not tabs.provider.exchanges
    retry = tabs.begin(aborted)
    tabs.finish(kept)
    tabs.finish(retry)
    assert_both(tabs)


@pytest.mark.parametrize('first,second', [('teacher', 'student'), ('student', 'teacher')])
def test_late_provider_response_cannot_clear_other_tabs_binding(tabs, first, second, monkeypatch):
    slow = tabs.begin(first)
    exchange = tabs.provider.exchange
    ready, resume = threading.Event(), threading.Event()

    def delay(**kwargs):
        result = exchange(**kwargs)
        ready.set()
        assert resume.wait(10)
        return result

    monkeypatch.setattr(tabs.provider, 'exchange', delay)
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(tabs.finish, slow)
        try:
            assert ready.wait(5)
            other = pool.submit(tabs.begin, second).result(timeout=3)
        finally:
            resume.set()
        pending.result(timeout=5)
    tabs.finish(other)
    assert_both(tabs)


def test_repeated_student_attempt_supersedes_only_student_tab(tabs):
    first, kept, retry = tabs.begin('student'), tabs.begin('teacher'), tabs.begin('student')
    assert tabs.browser.request(first.accept)[0] == 403
    assert not tabs.provider.exchanges
    tabs.finish(retry)
    tabs.finish(kept)
    assert_both(tabs)


def test_premature_renewal_does_not_cancel_signin(tabs):
    current = tabs.begin('student')
    assert tabs.browser.request(LOGIN + '?renew=' + RENEW)[0] == 403
    tabs.finish(current)
    assert _current(tabs.browser)['student']['student_key'] == '00001234'


def start_practice(tabs):
    clock = tabs.facade.clock()
    tabs.facade.clock = lambda: clock
    tabs.finish(tabs.begin('student'))
    clock += 435
    return _current(tabs.browser)['csrf']


@pytest.mark.parametrize('order', [('renew', 'student', 'teacher'), ('teacher', 'student', 'renew')])
def test_renewal_proof_does_not_replace_login_or_interrupt_classroom(tabs, order):
    csrf = start_practice(tabs)
    flows = {intent: tabs.begin(intent) for intent in order}
    tabs.finish(flows['renew'])
    current = _current(tabs.browser)
    assert current['csrf'] == csrf and current['google_renewal']['request_id'] == RENEW
    assert tabs.browser.request('/student/api/renew-google', data={
        'csrf': csrf, 'request_id': RENEW, 'receipt': 'c' * 32})[0] == 200
    renewed = _current(tabs.browser)
    assert renewed['csrf'] != csrf and not renewed.get('google_renewal')
    assert tabs.browser.request(flows['student'].accept)[0] == 403
    tabs.finish(flows['teacher'])
    assert _current(tabs.browser)['csrf'] == renewed['csrf']
    assert_both(tabs)


def test_refused_renewal_preserves_session_and_pending_signin(tabs):
    csrf = start_practice(tabs)
    signin, proof = tabs.begin('student'), tabs.begin('renew')
    tabs.provider.email = 'unmatched@gmail.com'
    assert tabs.browser.request(proof.accept)[0] == 403
    current = _current(tabs.browser)
    assert current['csrf'] == csrf and not current.get('google_renewal')
    tabs.provider.email = 'student123@gmail.com'
    tabs.finish(signin)
    assert _current(tabs.browser)['student']['student_key'] == '00001234'
