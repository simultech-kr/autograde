"""Browser presence must come from an instructor action, never a live dashboard."""
import base64
import json
import re

import pytest

from autograde import classroom_stream
from autograde.instructor_sessions import IDLE_AGE, MAX_AGE, totp
from autograde.platform_service import StudentPlatformService
from autograde.python_semester import create
from test_classroom_stream import open_stream, event
from test_course_portal import cookie, csrf, request
from test_instructor_browser_auth import browser_http, login, PASSWORD
from test_instructor_python import isolated
from test_instructor_upload_http import http_setup
from test_instructor_web import setup, WEB, AUTH, BASE


STATUS = '/instructor/session/status'
API = '/instructor/api/v1'
COURSE = API + '/courses/come2201'


@pytest.fixture
def clock(browser_http, monkeypatch):
    auth = browser_http[2].browser
    now = [1_800_000_000.0]
    monkeypatch.setattr(auth, 'clock', lambda: now[0])
    return now


def read(server, session, path=STATUS, **kwargs):
    status, headers, body = request(server, path, cookie=session, **kwargs)
    assert status == 200 and 'Set-Cookie' not in headers
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Type'].startswith('application/json')
    return json.loads(body)


def denied(response, expected):
    status, headers, body = response
    assert status == expected and 'Location' not in headers and 'Set-Cookie' not in headers
    assert headers['Cache-Control'] == 'no-store'
    assert 'error' in json.loads(body)
    assert b'"scope"' not in body and b'"remaining_seconds"' not in body


def test_form_left_by_another_login_never_renews_the_current_session(browser_http, clock):
    server, _, _ = browser_http
    old = cookie(login(server)[1])
    fields = {'csrf': read(server, old, API + '/bootstrap')['csrf']}
    current = cookie(login(server)[1])
    clock[0] += IDLE_AGE - 5
    for path in ('/instructor/logout', BASE + '/students'):
        status, _, _ = request(server, path, cookie=current, method='POST', origin=WEB, data=fields)
        assert status == 403
        assert read(server, current)['remaining_seconds'] == 5
    clock[0] += 5
    denied(request(server, STATUS, cookie=current), 401)


def test_status_is_an_opaque_per_login_label_for_both_dashboards(browser_http, clock):
    server, _, identities = browser_http
    first = cookie(login(server)[1])
    second = cookie(login(server)[1])
    status = read(server, first)
    assert set(status) == {'scope', 'remaining_seconds'}
    assert status['remaining_seconds'] == IDLE_AGE and re.fullmatch(r'[0-9a-f]{64}', status['scope'])
    first_token = first.split('=', 1)[1]
    internal = identities.browser.session(first_token)
    assert status['scope'] not in (first_token, internal['sid'], internal['csrf'], internal['principal'].user_id)
    assert status['scope'] != read(server, second)['scope']
    clock[0] += 65.25
    for endpoint in ('/bootstrap', '/classroom/bootstrap'):
        data = read(server, first, API + endpoint)
        assert data['session_scope'] == status['scope']
        assert data['session_remaining_seconds'] == IDLE_AGE - 65
        assert internal['sid'] not in json.dumps(data)
    identities.set_grant('teacher', 'come2201', allowed=False)
    denied(request(server, STATUS, cookie=first), 401)
    denied(request(server, STATUS, cookie=second), 401)
    denied(request(server, STATUS), 401)


def test_all_automatic_reads_expire_at_the_idle_deadline(browser_http, clock):
    server, _, _ = browser_http
    session = cookie(login(server)[1])
    # Alternate whole-page bootstrap, results and progress refresh, new
    # subscriptions, snapshots, student detail and the independent timer.
    paths = [STATUS, API + '/bootstrap', API + '/classroom/bootstrap', API + '/courses',
             COURSE + '/results', COURSE + '/results?progress_only=1', COURSE + '/classroom']
    for seconds in range(5, IDLE_AGE, 5):
        clock[0] += 5
        if seconds not in (5, 60, 65, 300, 900, 1500, 1795):
            read(server, session, COURSE + ('/results' if seconds % 10 else '/results?progress_only=1'))
            continue
        for path in paths:
            payload = read(server, session, path)
            if path == STATUS:
                assert payload['remaining_seconds'] == IDLE_AGE - seconds
        denied(request(server, COURSE + '/classroom/students/absent', cookie=session), 404)
        assert request(server, API + '/entry', cookie=session)[0] == 303
    clock[0] += 5
    for path in paths:
        denied(request(server, path, cookie=session), 401)


def test_legacy_live_dashboard_reauthorization_is_also_read_only(browser_http, clock):
    server, web, identities = browser_http
    service = StudentPlatformService(
        state=web.courses.state, server_secret=b'w' * 32, course_key='come2201',
        public_base_url='https://grade.example.edu:20000',
        instructor_authorizer=identities.authorize_course)
    web.dashboard_service = lambda key: service
    session = cookie(login(server)[1])
    clock[0] += IDLE_AGE - 5
    assert read(server, session, BASE + '/submissions/live')['course_key'] == 'come2201'
    clock[0] += 5
    denied(request(server, STATUS, cookie=session), 401)


def test_semester_check_refresh_does_not_keep_a_login_alive(isolated, browser_http, clock):
    server, _, _ = browser_http
    create(isolated[2], 'come2201', 'course-status-test', ['02-signal'])
    session = cookie(login(server)[1])
    clock[0] += IDLE_AGE - 4
    status, _, html = request(server, BASE + '/assignments/semester', cookie=session)
    assert status == 200 and b'<section data-term-overview' in html
    clock[0] += 4
    denied(request(server, STATUS, cookie=session), 401)


def test_reauthorized_open_sse_stream_expires_without_clicks(browser_http, clock, monkeypatch):
    server, _, _ = browser_http
    session = cookie(login(server)[1])
    monkeypatch.setattr(classroom_stream, 'POLL_SECONDS', 0.025)
    clock[0] += IDLE_AGE - 5
    with open_stream((None, server), auth=None, cookie=session) as response:
        assert response.status == 200
        assert event(response, 'snapshot')[1]['course_key'] == 'come2201'
        clock[0] += 5
        _, payload = event(response, 'access_revoked')
        assert payload['error']['code'] == 'instructor_login_required'
        assert response.read() == b''
    denied(request(server, COURSE + '/classroom/events', cookie=session), 401)


@pytest.mark.parametrize('username', ['teacher', 'reader'])
def test_activity_requires_current_login_origin_and_only_its_csrf(browser_http, clock, username):
    server, _, _ = browser_http
    other = cookie(login(server)[1])
    session = cookie(login(server, username)[1])
    other_csrf = read(server, other, API + '/bootstrap')['csrf']
    current = read(server, session, API + '/classroom/bootstrap')
    valid = {'csrf': current['csrf']}
    clock[0] += IDLE_AGE - 1
    denied(request(server, STATUS + '?unexpected=1', cookie=session), 400)
    denied(request(server, STATUS + '?unexpected=1', cookie=session, method='POST', origin=WEB, data=valid), 400)
    for origin, form, expected in ((None, valid, 403), ('https://unrelated.test', valid, 403),
                                   (WEB, {'csrf': other_csrf}, 403), (WEB, {'csrf': '한' * 43}, 403),
                                   (WEB, {'scope': current['session_scope']}, 403),
                                   (WEB, {**valid, 'sid': 'unexpected'}, 400)):
        denied(request(server, STATUS, cookie=session, method='POST', origin=origin, data=form), expected)
        assert read(server, session)['remaining_seconds'] == 1
    renewed = read(server, session, method='POST', origin=WEB, data=valid)
    assert renewed == {'scope': current['session_scope'], 'remaining_seconds': IDLE_AGE}
    clock[0] += 1
    denied(request(server, STATUS, cookie=other), 401)
    clock[0] += IDLE_AGE - 1
    denied(request(server, STATUS, cookie=session, method='POST', origin=WEB, data=valid), 401)


def test_confirmed_activity_cannot_override_the_absolute_deadline(browser_http, clock):
    server, _, _ = browser_http
    session = cookie(login(server)[1])
    data = {'csrf': read(server, session, API + '/bootstrap')['csrf']}
    for elapsed in range(600, MAX_AGE, 600):
        clock[0] += 600
        result = read(server, session, method='POST', origin=WEB, data=data)
        assert result['remaining_seconds'] == min(MAX_AGE - elapsed, IDLE_AGE)
    clock[0] += 600
    denied(request(server, STATUS, cookie=session, method='POST', origin=WEB, data=data), 401)


def test_mfa_enrollment_keeps_its_own_deadline_and_rotates_scope(browser_http, clock):
    server, _, identities = browser_http
    session = cookie(login(server, 'owner')[1])
    initial = read(server, session)
    assert initial['remaining_seconds'] == 600
    token = csrf(request(server, '/instructor/account', cookie=session)[2])
    clock[0] += 590
    active = read(server, session, method='POST', origin=WEB, data={'csrf': token})
    assert active == {'scope': initial['scope'], 'remaining_seconds': 10}
    denied(request(server, API + '/bootstrap', cookie=session), 403)
    clock[0] += 10
    denied(request(server, STATUS, cookie=session), 401)
    session = cookie(login(server, 'owner')[1])
    before = read(server, session)
    raw = session.split('=', 1)[1]
    auth = identities.browser
    seed = auth.begin_enrollment(raw)
    full, _ = auth.finish_enrollment(raw, totp(seed, int(clock[0]) // 30))
    denied(request(server, STATUS, cookie=session), 401)
    after = read(server, session.replace(raw, full))
    assert after['scope'] != before['scope'] and after['remaining_seconds'] == IDLE_AGE


def test_basic_mode_does_not_create_or_advertise_a_private_browser_session(setup):
    browser, *_ = setup
    browser.web.next_ui_policy = lambda: {'come2201'}
    for path in (API + '/bootstrap', API + '/classroom/bootstrap'):
        data = browser.get(path).body
        assert data['principal']['mode'] == 'shared'
        assert 'session_scope' not in data and 'session_remaining_seconds' not in data
    assert browser.web.request('GET', STATUS, {}, browser.cookies, authorization=AUTH).status == 404


def test_personal_basic_also_keeps_its_existing_contract(browser_http):
    server, _, identities = browser_http
    identities.browser_auth = False
    basic = 'Basic ' + base64.b64encode(('teacher:' + PASSWORD).encode()).decode()
    for path in (API + '/bootstrap', API + '/classroom/bootstrap'):
        status, headers, body = request(server, path, authorization=basic)
        assert status == 200 and cookie(headers).startswith('autograde_instructor_web=')
        data = json.loads(body)
        assert data['principal']['mode'] == 'personal'
        assert 'session_scope' not in data and 'session_remaining_seconds' not in data
    assert request(server, STATUS, authorization=basic)[0] == 404
