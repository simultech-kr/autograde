"""Loopback portal and IDE. Only the Google endpoints are substituted."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import threading
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request

import pytest

from autograde.google_auth_web import CALLBACK, LOGIN, GoogleAuth, configured_provider
from autograde.google_membership import GoogleMembership
from autograde.google_provider import GoogleIdentity, GoogleProvider, GoogleProviderError
from autograde.pilot_config import load_pilot_config, PilotConfigError
from autograde.platform_portal import CoursePortal
from test_course_portal import WEB, API, SECRET, portal, request, cookie, connect, serving
from test_instructor_web import AUTH, BASE, setup
from test_student_browser_sessions import CookieBrowser


class Provider:
    def __init__(self):
        self.exchanges = []
        self.roster_reads = []
        self.email = 'student123@gmail.com'

    def authorization_url(self, **options):
        self.params = options
        return GoogleProvider('test', 'not-sent', WEB + CALLBACK).authorization_url(**options)

    def exchange(self, *, code, **options):
        self.exchanges.append(code)
        assert self.params == dict(options, state=self.params['state'])
        if code != 'valid/temporary':
            raise GoogleProviderError('Google 인증에 실패했습니다.')
        if options['role'] == 'teacher':
            return GoogleIdentity('teacher123', 'teacher@gmail.com', 'sensitive-test-token')
        return GoogleIdentity('student123', self.email)

    def courses(self, token):
        assert token == 'sensitive-test-token'
        return [{'id':'123', 'name':'컴퓨터공학', 'section':'01'}]

    def students(self, token, course_id):
        assert token == 'sensitive-test-token'
        self.roster_reads.append(course_id)
        return [{'id':'student123', 'email':self.email}]


@pytest.fixture
def google(portal):
    web, _, services, facade, _ = portal
    provider = Provider()
    facade.google = GoogleAuth(facade, provider)
    return facade.google, provider, GoogleMembership(services['come3105'].state)


def start(web, suffix=''):
    browser = CookieBrowser(web)
    status, headers, _ = browser.request(LOGIN + suffix)
    assert status == 303, headers
    assert all('HttpOnly; SameSite=Lax; Secure' in value for value in headers.get_all('Set-Cookie'))
    parsed = urlsplit(headers['Location'])
    query = parse_qs(parsed.query)
    assert parsed.hostname == 'accounts.google.com' and query['scope'] == ['openid email']
    assert query['redirect_uri'] == [WEB + CALLBACK]
    assert 'not-sent' not in parsed.query and query['code_challenge_method'] == ['S256']
    logical = Request(WEB + CALLBACK)
    browser.jar.add_cookie_header(logical)
    return logical.get_header('Cookie'), query['state'][0]


def callback(state, **kwargs):
    return CALLBACK + '?' + urlencode(dict(state=state, **kwargs))


def upload(roster):
    content = b'student_key,email\n00001234,student123@gmail.com\n'
    preview = roster.preview_csv('come3105', content, actor='prof')
    roster.apply_csv('come3105', preview['change_id'], actor='prof')


def test_classroom_then_google_signin_to_student_portal_and_ide(portal, google):
    web, api, _, _, _ = portal
    auth, provider, roster = google
    # Connect by instructor session, never by student cookie or course id alone.
    teacher = {'sid':'prof-a'}
    begin = auth.connect(teacher)
    query = parse_qs(urlsplit(begin.headers['Location']).query)
    assert 'classroom.rosters.readonly' in query['scope'][0]
    status, headers, body = request(web, callback(query['state'][0], code='valid/temporary'),
                                    cookie=cookie(begin.headers))
    assert status == 200 and b'/instructor/google' in body
    assert b'sensitive-test-token' not in body and 'sensitive-test-token' not in str(headers)
    assert auth.courses({'sid':'prof-b'}) is None
    with pytest.raises(ValueError):
        auth.classroom(teacher, 'different-course')
    assert provider.roster_reads == []
    course, students = auth.classroom(teacher, '123')
    roster.sync_classroom('come3105', course['id'], course['name'], students, actor='prof')
    upload(roster)
    assert json.loads(request(web,'/student/api/bootstrap')[2])['result']['google_login_enabled']
    suffix = '?view=scores&course_key=come3105&assignment=asn_come3105'
    flow, state = start(web, suffix)
    path = callback(state, code='valid/temporary', scope='openid email', prompt='select_account', authuser='0')
    status, headers, body = request(web, path, cookie=flow)
    assert status == 303 and headers['Location'] == '/app/student' + suffix, (headers,body)
    assert headers['Referrer-Policy'] == 'no-referrer'
    assert request(web, path, cookie=flow)[0] == 403
    student = cookie(headers)
    boot = json.loads(request(web, '/student/api/bootstrap', cookie=student)[2])['result']
    assert boot['student'] == {'student_key':'00001234', 'verified':True, 'login_provider':'google'}
    assert 'gmail.com' not in str(boot)
    assert [r['course_key'] for r in boot['courses'] if r['enrolled']] == ['come3105']
    assert request(web, '/student/api/course/come2201', cookie=student)[0] == 403
    for destination in ('/student/account', '/courses/come3105/portal',
                        '/courses/come3105/assignments', '/courses/come3105/results'):
        status, _, html = request(web, destination, cookie=student)
        assert status == 200 and '>수업 연결</a>' in html.decode()
        assert b'href="/student/password"' not in html and b'/courses/come2201/privacy' not in html
    result = json.loads(request(web, '/student/api/course/come3105', cookie=student)[2])['result']
    payload = {'csrf':result['csrf'], 'assignment_id':'asn_come3105'}
    status, _, body = request(web,'/student/api/course/come3105/claims',method='POST',origin=WEB,
                              data=payload,cookie=student)
    assert status == 200, body
    assert connect(api, json.loads(body)['result']['claim']['code'])[1]['access_token']
    assert request(web, '/student/api/logout',method='POST',origin=WEB,cookie=student,
                   data={'csrf':boot['csrf']})[0] == 200
    assert request(web, '/student/api/course/come3105',cookie=student)[0] == 401
    auth.clock = lambda: float('inf')
    assert auth.courses(teacher) is None


def test_other_browser_denial_replay_expiry_and_provider_errors(portal, google):
    web, *_ = portal
    auth, provider, _ = google
    flow, state = start(web)
    path = callback(state, code='valid/temporary')
    assert request(web, path)[0] == 403
    assert request(web, path, cookie=flow+'bad')[0] == 403
    assert request(web, path+'&state=other', cookie=flow)[0] == 400
    assert request(web, path+'&return_to=https://example.test', cookie=flow)[0] == 400
    assert request(web, callback(state,error='access_denied'), cookie=flow)[0] == 403
    assert request(web, path, cookie=flow)[0] == 403
    assert not provider.exchanges
    flow, state = start(web)
    status, headers, body = request(web, callback(state,code='sensitive-error-code'),cookie=flow)
    assert status == 403 and b'sensitive-error-code' not in body
    assert 'Max-Age=0' in headers['Set-Cookie']
    flow, state = start(web)
    auth.clock = lambda: float('inf')
    assert request(web, callback(state,code='valid/temporary'),cookie=flow)[0] == 403
    assert provider.exchanges == ['sensitive-error-code']


def _begin(browser):
    status, headers, _ = browser.request(LOGIN)
    assert status == 303
    state = parse_qs(urlsplit(headers['Location']).query)['state'][0]
    target = callback(state, code='valid/temporary')
    logical = Request(WEB + target)
    browser.jar.add_cookie_header(logical)
    return target, logical.get_header("Cookie")


def _current(browser):
    return json.loads(browser.request('/student/api/bootstrap')[2])['result']


@pytest.mark.parametrize('action', ['login', 'logout', 'login-logout', 'replace', 'remote', 'new-flow'])
def test_old_google_signin_cannot_overwrite_a_new_seat(portal, google, action):
    web, *_ = portal
    _, provider, roster = google
    upload(roster)
    browser = CookieBrowser(web)
    if action in ('logout', 'replace', 'remote'):
        assert browser.course_login('come2201')[0] == 200
    path, original = _begin(browser)
    if action in ('login', 'login-logout'):
        assert browser.course_login('come2201')[0] == 200
    if action in ('logout', 'login-logout'):
        assert browser.request('/student/api/logout', data={'csrf': _current(browser)['csrf']})[0] == 200
    if action == 'replace':
        assert browser.signup(course=None)[0] == 303
    if action == 'remote':
        assert CookieBrowser(web).course_login('come2201')[0] == 200
    if action == 'new-flow':
        fresh, _ = _begin(browser)
    prior = browser.cookie('autograde_member')
    status, headers, _ = browser.request(path)
    assert status == 403 and 'Set-Cookie' not in headers
    assert not provider.exchanges
    assert browser.cookie('autograde_member') == prior
    assert request(web, path, cookie=original)[0] == 403
    if action == 'new-flow':
        assert browser.request(fresh)[0] == 303
        assert _current(browser)['student']['login_provider'] == 'google'
    elif action in ('login', 'replace'):
        assert _current(browser)['student']['student_key'] == ('20260001' if action == 'login' else '20269999')
    else:
        assert not _current(browser)['authenticated']


def test_google_marker_cannot_authenticate_and_binding_stays_callback_only(portal, google):
    web, *_ = portal
    auth, provider, roster = google
    upload(roster)
    browser = CookieBrowser(web)
    path, original = _begin(browser)
    items = {item.name: item for item in browser.jar}
    marker, binding = items['autograde_student_transition'], items['autograde_google_flow']
    assert marker.path == '/' and binding.path == CALLBACK and marker.value != binding.value
    for item in (marker, binding):
        assert item.secure and item.has_nonstandard_attr('HttpOnly')
        assert item.get_nonstandard_attr('SameSite') == 'Lax'
    for item in (marker, binding):
        assert request(web, path, cookie=f'{item.name}={item.value}')[0] == 403
    assert not provider.exchanges
    assert not _current(browser)['authenticated']
    assert browser.request(path)[0] == 303
    assert _current(browser)['student']['login_provider'] == 'google'
    assert not auth._exchanging and not auth._flows
    assert browser.cookie(marker.name) is browser.cookie(binding.name) is None
    assert request(web, path, cookie=original)[0] == 403


@pytest.mark.parametrize('action', ['switch', 'session-expired', 'flow-expired'])
def test_google_start_with_current_member_requires_that_same_live_session(portal, google, action):
    web, _, _, facade, _ = portal
    auth, provider, roster = google
    upload(roster)
    browser = CookieBrowser(web)
    assert browser.course_login('come2201')[0] == 200
    first = browser.cookie('autograde_member')
    path, _ = _begin(browser)
    if action == 'switch':
        assert browser.request(path)[0] == 303
        assert browser.cookie('autograde_member') != first
        assert _current(browser)['student']['login_provider'] == 'google'
        assert request(web, '/student/api/session', cookie='autograde_member=' + first)[0] == 401
    else:
        if action == 'session-expired':
            facade.clock = lambda: float('inf')
        else:
            auth.clock = lambda: float('inf')
        status, headers, _ = browser.request(path)
        assert status == 403 and 'Set-Cookie' not in headers
        assert not provider.exchanges


@pytest.mark.parametrize('step', ['provider', 'membership', 'new-attempt', 'late-error', 'logout'])
def test_ordinary_signin_rechecks_after_exchange_and_account_matching(portal, google, monkeypatch, step):
    web, *_ = portal
    _, provider, roster = google
    upload(roster)
    browser = CookieBrowser(web)
    if step == 'logout':
        assert browser.course_login('come2201')[0] == 200
        csrf = _current(browser)['csrf']
    path, original = _begin(browser)
    target, method = (GoogleMembership, 'authenticate') if step == 'membership' else (provider, 'exchange')
    normal = getattr(target, method)
    ready, resume = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        result = normal(*args, **kwargs)
        ready.set()
        assert resume.wait(10)
        if step == 'late-error':
            raise GoogleProviderError('취소된 요청')
        return result

    monkeypatch.setattr(target, method, slow)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(request, web, path, cookie=original)
        try:
            assert ready.wait(5)
            if step in ('new-attempt', 'late-error'):
                fresh, _ = pool.submit(_begin, browser).result(timeout=3)
            elif step == 'logout':
                logout = pool.submit(browser.request, '/student/api/logout', data={'csrf': csrf})
                assert logout.result(timeout=3)[0] == 200
            else:
                replacement = pool.submit(browser.course_login, 'come2201')
                assert replacement.result(timeout=3)[0] == 200
        finally:
            resume.set()
        status, headers, _ = pending.result()
    assert status == 403 and 'Set-Cookie' not in headers
    if step in ('new-attempt', 'late-error'):
        monkeypatch.setattr(target, method, normal)
        assert browser.request(fresh)[0] == 303
        assert _current(browser)['student']['login_provider'] == 'google'
    elif step == 'logout':
        assert not _current(browser)['authenticated']
    else:
        assert _current(browser)['student']['student_key'] == '20260001'
    assert request(web, path, cookie=original)[0] == 403


def test_classroom_requires_both_lists_and_resulting_session_keeps_student_role(portal, google):
    web, *_ = portal
    _, provider, roster = google
    roster.sync_classroom('come3105','123','수업',[],actor='prof')
    upload(roster)
    flow, state = start(web)
    status, headers, body = request(web, callback(state,code='valid/temporary'),cookie=flow)
    assert status == 403 and 'Max-Age=0' in headers['Set-Cookie']
    assert provider.email.encode() not in body
    assert roster.overview('come3105')['matched'] == 0


def test_off_by_default_and_explicit_web_client_config(tmp_path,portal):
    web, _, services, _, _ = portal
    assert 'google_login_enabled' not in json.loads(request(web,'/student/api/bootstrap')[2])['result']
    assert request(web,LOGIN)[0] == 404
    config = tmp_path / 'portal.csv'
    csv = ('key,value\ncourse_key,come3105\ndata_root,./data\nlisten,127.0.0.1\nport,18080\n'
           f'public_base_url,{API}\nweb_public_base_url,{WEB}\nweb_port,18081\ninstructor_assignment_web_enabled,true\n')
    config.write_text(csv)
    assert configured_provider(load_pilot_config(config)) is None
    config.write_text(csv+'google_oauth_enabled,maybe\n')
    with pytest.raises(PilotConfigError):
        load_pilot_config(config)
    config.write_text(csv+'google_oauth_enabled,true\n')
    settings = load_pilot_config(config)
    pytest.importorskip('google.auth.transport.requests')
    credentials = tmp_path / 'google-oauth.local.json'
    def client(url):
        credentials.write_text(json.dumps({'web':{'client_id':'client','client_secret':'private-value',
                                                  'redirect_uris':[url]}}))
        credentials.chmod(0o600)
    with pytest.raises(PilotConfigError):
        configured_provider(settings)
    client(API + CALLBACK)
    with pytest.raises(PilotConfigError) as wrong:
        configured_provider(settings)
    assert 'private-value' not in str(wrong.value)
    client(WEB + CALLBACK)
    controller = type('Controller', (), {})()
    app = CoursePortal(services, SECRET, WEB, API, instructor=controller, google_provider=configured_provider(settings))
    assert app.google == controller.google and app.google.provider.redirect_uri == WEB + CALLBACK
    if os.name != 'nt':
        credentials.chmod(0o644)
        with pytest.raises(PilotConfigError):
            configured_provider(settings)


def test_actual_teacher_connect_and_return_with_strict_instructor_cookie(setup):
    browser, state, courses, *_ = setup
    provider = Provider()
    facade = CoursePortal({}, b'w' * 32, WEB, API, courses=courses, instructor=browser.web, google_provider=provider)
    hub = '/instructor/google'
    instructor = '; '.join(f'{name}={value}' for name, value in browser.cookies.items())
    with serving(facade, WEB) as web:
        def ask(path, data=None):
            return request(web, path, method='GET' if data is None else 'POST', cookie=instructor,
                           data=data, origin=WEB, authorization=AUTH)
        status, headers, _ = ask(hub)
        assert status == 200 and 'https://accounts.google.com' in headers['Content-Security-Policy']
        assert ask(hub+'/connect', {'csrf':'wrong'})[0] == 403
        status, headers, body = ask(hub+'/connect', {'csrf':browser.csrf})
        assert status == 303, body
        # The cross-site return only sends our Lax flow cookie, not the Strict instructor cookie.
        path = callback(provider.params['state'], code='valid/temporary')
        status, _, body = request(web, path, cookie=cookie(headers))
        assert status == 200 and hub.encode() in body
        assert '컴퓨터공학'.encode() in ask(hub)[2]
        assert '컴퓨터공학'.encode() not in request(web, hub, authorization=AUTH)[2]
        status, _, body = ask(BASE+'/registrations/google/link',
                              {'csrf':browser.csrf,'classroom_id':'123','confirm':'yes'})
        assert status == 200, body
        assert GoogleMembership(state).overview('come2201')['classroom_count'] == 1
        assert b'sensitive-test-token' not in body and provider.roster_reads == ['123']


@pytest.mark.parametrize('scenario', [
    'same', 'other-subject', 'changed-email', 'other-browser', 'expired-session',
    'expired-proof', 'disabled-reenabled', 'logout', 'concurrent',
])
def test_google_practice_renewal_only_rotates_on_explicit_original_session_post(portal, google, scenario):
    from autograde.institution_plugins import PluginFlags
    from types import SimpleNamespace
    web, _, _, facade, _ = portal
    auth, provider, roster = google
    upload(roster)
    clock = facade.clock()
    facade.clock = lambda: clock
    path = '/student/api/renew-google'
    request_id = 'b' * 32
    begin = LOGIN + '?renew=' + request_id
    flow, state = start(web)
    response = request(web, callback(state, code='valid/temporary'), cookie=flow)
    student = cookie(response[1])

    def boot():
        return json.loads(request(web, '/student/api/bootstrap', cookie=student)[2])['result']

    csrf = boot()['csrf']

    def finish(token=csrf, origin=WEB, attempt=request_id, receipt='c' * 32):
        return request(web, path, method='POST', cookie=student, data={'csrf': token, 'request_id': attempt, 'receipt': receipt}, origin=origin)

    assert request(web, begin, cookie=student)[0] == 403
    clock += 435
    assert request(web, begin)[0] == 403
    assert request(web, begin + '&view=course', cookie=student)[0] == 400
    assert finish()[0] == 403
    status, headers, _ = request(web, begin, cookie=student)
    assert status == 303
    query = parse_qs(urlsplit(headers['Location']).query)
    assert query['scope'] == ['openid email'] and query['prompt'] == ['select_account']
    callback_path = callback(query['state'][0], code='valid/temporary')
    cookies = cookie(headers) + '; ' + student
    if scenario == 'other-subject':
        provider.exchange = lambda **kw: GoogleIdentity('unknown-id', provider.email)
    if scenario == 'changed-email':
        provider.email = 'another@gmail.com'
    if scenario == 'other-browser':
        cookies = cookie(headers)
    if scenario == 'expired-session':
        clock += 166
    status, headers, body = request(web, callback_path, cookie=cookies)
    assert 'autograde_member=' not in str(headers) and b'gmail.com' not in body
    if scenario in ('other-subject', 'changed-email', 'other-browser', 'expired-session'):
        assert status == 403
        assert not boot().get('google_renewal')
        assert finish()[0] in (401, 403)
        return
    assert status == 200 and '로그인 연장 완료' in body.decode()
    assert request(web, callback_path, cookie=cookies)[0] == 403
    assert boot()['csrf'] == csrf and boot()['google_renewal']
    assert boot()['google_renewal']['request_id'] == request_id
    assert finish(attempt='d' * 32)[0] == 403
    assert finish(receipt='bad')[0] == finish(receipt=request_id)[0] == 403
    assert finish('wrong')[0] == finish(origin='https://example.invalid')[0] == 403
    if scenario == 'logout':
        assert request(web, '/student/api/logout', method='POST', cookie=student,
                       data={'csrf': csrf}, origin=WEB)[0] == 200
        assert finish()[0] == 401
        return
    if scenario in ('expired-proof', 'disabled-reenabled'):
        if scenario == 'expired-proof':
            clock += 91
        else:
            facade.plugins = SimpleNamespace(flags=lambda: PluginFlags(True, True, 2, 2))
        assert not boot().get('google_renewal')
        assert finish()[0] == 403 and boot()['csrf'] == csrf
        return
    if scenario == 'concurrent':
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: finish(), range(2)))
        assert sum(row[0] == 200 for row in results) == 1
        assert {row[0] for row in results} <= {200, 401, 403}
        return
    status, headers, body = finish()
    assert status == 200
    renewed = json.loads(body)['result']
    assert renewed['student']['student_key'] == '00001234' and renewed['csrf'] != csrf
    assert not renewed.get('google_renewal') and not boot()['authenticated']
    after = json.loads(request(web, '/student/api/bootstrap', cookie=cookie(headers))[2])['result']
    assert renewed['renewal_receipt'] == after['renewal_receipt'] == 'c' * 32
    assert 'Max-Age=600; HttpOnly; SameSite=Lax; Secure' in headers['Set-Cookie']
    assert finish()[0] == 401 and provider.roster_reads == []
