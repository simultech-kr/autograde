"""Loopback portal and IDE. Only the Google endpoints are substituted."""
import json
import os
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from autograde.google_auth_web import CALLBACK, LOGIN, GoogleAuth, configured_provider
from autograde.google_membership import GoogleMembership
from autograde.google_provider import GoogleIdentity, GoogleProvider, GoogleProviderError
from autograde.pilot_config import load_pilot_config, PilotConfigError
from autograde.platform_portal import CoursePortal
from test_course_portal import WEB, API, SECRET, portal, request, cookie, connect, serving
from test_instructor_web import AUTH, BASE, setup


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
    status, headers, _ = request(web, LOGIN + suffix)
    assert status == 303, headers
    assert 'HttpOnly; SameSite=Lax; Secure' in headers['Set-Cookie']
    parsed = urlsplit(headers['Location'])
    query = parse_qs(parsed.query)
    assert parsed.hostname == 'accounts.google.com' and query['scope'] == ['openid email']
    assert query['redirect_uri'] == [WEB + CALLBACK]
    assert 'not-sent' not in parsed.query and query['code_challenge_method'] == ['S256']
    return cookie(headers), query['state'][0]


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
