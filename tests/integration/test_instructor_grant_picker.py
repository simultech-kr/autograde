"""Real account, MFA and course stores for the section grant portal."""
import re

import pytest

from autograde.instructor_sessions import totp
from test_course_portal import cookie, csrf, request
from test_instructor_browser_auth import PASSWORD, browser_http, login
from test_instructor_web import Forms, WEB, setup


PATH = '/instructor/accounts'


@pytest.fixture
def admin(browser_http):
    server, web, identities = browser_http
    restricted = cookie(login(server, 'owner')[1])
    assert request(server, PATH, cookie=restricted)[0] == 403
    account = request(server, '/instructor/account', cookie=restricted)[2]
    _, _, prompt = request(server, '/instructor/account/mfa', method='POST', cookie=restricted,
                           origin=WEB, data={'csrf': csrf(account)})
    seed = re.search(rb'<code>([A-Z2-7]{32})</code>', prompt)[1].decode()
    factor = totp(seed, int(identities.browser.clock()) // 30)
    status, headers, page = request(server, '/instructor/account/mfa/confirm', method='POST',
                                    cookie=restricted, origin=WEB, data={'csrf': csrf(prompt), 'factor': factor})
    assert status == 200
    return cookie(headers), re.findall(r'RC-[A-F0-9]{32}', page.decode())


def post_choice(server, admin, page, action, **changes):
    session, codes = admin
    fields = next(form['fields'] for form in Forms(page).forms if form['fields'].get('action') == action)
    return request(server, PATH, method='POST', cookie=session, origin=WEB,
                   data={**fields, 'current_password': PASSWORD, 'factor': codes.pop(), **changes})


def grants(identities, username):
    return next(a['courses'] for a in identities.list_accounts() if a['username'] == username)


def test_grant_picker_add_and_revoke_invalidate_sessions(browser_http, admin):
    server, web, identities = browser_http
    key = web.courses.create_course(code='py100', name='Python <실습>', year=2026,
                                    semester='2', section='03')['course_key']
    session = cookie(login(server)[1])
    status, _, page = request(server, PATH, cookie=admin[0])
    assert status == 200
    html = page.decode()
    assert 'id="course-grants"' in html and '<input name="course_key"' not in html
    picker = html.split('id="grant-course"')[1].split('id="revoke-course"')[0]
    assert '담당 교수자 (teacher)' in picker and '조회 조교 (reader)' in picker
    assert 'value="owner"' not in picker
    assert '03분반 · Python &lt;실습&gt; · 2026학년도 2학기' in picker
    assert f'value="{key}"' in picker and key not in re.sub('<[^>]+>', '', html)
    for field in ('username', 'course_key', 'grant'):
        assert f'<select name="{field}" required><option value="" disabled selected>' in html
    status, headers, _ = post_choice(server, admin, html, 'grant', username='teacher', course_key=key)
    assert status == 303 and headers['Location'] == PATH+'#course-grants'
    assert key in grants(identities, 'teacher') and key not in grants(identities, 'reader')
    assert request(server, '/instructor', cookie=session)[0] == 303
    session = cookie(login(server)[1])
    granted = request(server, PATH, cookie=admin[0])[2].decode()
    assert f'value="teacher:{key}"' in granted
    assert key not in re.sub('<[^>]+>', '', granted)
    status, headers, _ = post_choice(server, admin, granted, 'revoke', grant='teacher:'+key)
    assert status == 303 and headers['Location'] == PATH+'#course-grants'
    assert grants(identities, 'teacher') == ['come2201']
    assert request(server, '/instructor', cookie=session)[0] == 303


def test_missing_section_grant_can_only_be_revoked(browser_http, admin):
    server, _, identities = browser_http
    identities.set_grant('teacher', 'gone_001', allowed=True)
    page = request(server, PATH, cookie=admin[0])[2].decode()
    add, remove = page.split('id="revoke-course"')
    assert 'gone_001' not in add
    assert 'value="teacher:gone_001"' in remove and '삭제된 분반' in remove
    assert 'gone_001' not in re.sub('<[^>]+>', '', page)
    status, _, response = post_choice(server, admin, page, 'grant', username='reader', course_key='gone_001')
    assert status == 400 and b'/instructor/accounts#course-grants' in response
    assert 'gone_001' not in grants(identities, 'reader')
    assert post_choice(server, admin, page, 'revoke', grant='teacher:gone_001')[0] == 303
    assert grants(identities, 'teacher') == ['come2201']


def test_grant_requires_admin_csrf_reauthentication_and_unambiguous_choice(browser_http, admin):
    server, _, identities = browser_http
    teacher = cookie(login(server)[1])
    assert request(server, PATH, cookie=teacher)[0] == 403
    page = request(server, PATH, cookie=admin[0])[2].decode()
    target = {'grant': 'teacher:come2201'}
    assert post_choice(server, admin, page, 'revoke', **target, csrf='invalid')[0] == 403
    assert post_choice(server, admin, page, 'revoke', **target, factor='')[0] == 401
    assert post_choice(server, admin, page, 'revoke', **target, username='reader')[0] == 400
    assert post_choice(server, admin, page, 'revoke', grant='')[0] == 400
    assert post_choice(server, admin, page, 'grant', **target)[0] == 400
    assert grants(identities, 'teacher') == grants(identities, 'reader') == ['come2201']


def test_new_installation_offers_setup_before_assignment(browser_http, admin, monkeypatch):
    server, web, identities = browser_http
    owner = next(a for a in identities.list_accounts() if a['role'] == 'admin')
    monkeypatch.setattr(identities, 'list_accounts', lambda: [owner])
    monkeypatch.setattr(web.courses, 'list_courses', lambda: [])
    status, _, page = request(server, PATH, cookie=admin[0])
    assert status == 200
    grants = page.decode().split('id="course-grants"')[1].split('id="account-list"')[0]
    assert 'href="#create-account"' in grants
    assert 'href="/instructor/admin#course-registration"' in grants
    assert '<form' not in grants


def test_section_admin_handoff_creates_then_grants_and_displays_live_state(browser_http, admin):
    server, web, identities = browser_http
    key = web.courses.create_course(code='py105', name='Python <첫 수업>', year=2026,
                                    semester='2', section='03')['course_key']
    base = f'/courses/{key}/instructor'
    route = PATH + '?course_key=' + key
    page = request(server, base, cookie=admin[0])[2].decode()
    assert f'href="{route}#course-grants"' in page
    status, _, page = request(server, route, cookie=admin[0])
    assert status == 200
    page = page.decode()
    assert 'data-testid="grant-context"' in page and 'Python &lt;첫 수업&gt;' in page
    assert f'data-testid="grant-return" href="{base}"' in page
    assert f'value="{key}" selected' in page
    assert 'value="come2201"' not in page.split('id="grant-course"')[1].split('id="revoke-course"')[0]
    status, headers, _ = post_choice(server, admin, page, 'create', username='mentor', role='instructor',
                                     display_name='실습 <담당>', new_password=PASSWORD)
    assert status == 303 and grants(identities, 'mentor') == []
    account = next(a for a in identities.list_accounts() if a['username'] == 'mentor')
    selected = route + '&account=' + account['user_id']
    assert headers['Location'] == selected + '#course-grants'
    page = request(server, selected, cookie=admin[0])[2].decode()
    assert 'data-state="pending">미배정' in page and '실습 &lt;담당&gt;' in page
    assert 'value="mentor" selected' in page and PASSWORD not in page
    status, _, error = post_choice(server, admin, page, 'grant', username='mentor', course_key=key, factor='invalid')
    assert status == 401 and grants(identities, 'mentor') == []
    assert 'value="mentor" selected' in error.decode() and PASSWORD not in error.decode()
    status, headers, _ = post_choice(server, admin, error.decode(), 'grant', username='mentor', course_key=key)
    assert status == 303 and headers['Location'] == selected + '#course-grants'
    assert grants(identities, 'mentor') == [key]
    granted = request(server, selected, cookie=admin[0])[2].decode()
    assert 'data-state="assigned">배정 완료' in granted and '이 분반에 배정되어 있습니다' in granted
    assert 'value="mentor"' not in granted.split('id="grant-course"')[1].split('id="revoke-course"')[0]
    assert 'teacher:come2201' not in granted
    status, _, error = post_choice(server, admin, page, 'grant', username='mentor', course_key=key)
    assert status == 400 and '이미 배정된 계정' in error.decode()
    assert post_choice(server, admin, granted, 'revoke', grant='mentor:' + key)[0] == 303
    assert '미배정 상태' in request(server, selected, cookie=admin[0])[2].decode()


def test_context_requires_live_section_and_rejects_cross_section_or_account_escalation(browser_http, admin):
    server, web, identities = browser_http
    key = web.courses.create_course(code='py106', name='다른 수업', year=2026, semester='1')['course_key']
    route = PATH + '?course_key=' + key
    assert request(server, route, cookie=cookie(login(server)[1]))[0] == 403
    assert request(server, PATH + '?course_key=gone', cookie=admin[0])[0] == 400
    assert request(server, route + '&view=history', cookie=admin[0])[0] == 400
    page = request(server, route, cookie=admin[0])[2].decode()
    assert post_choice(server, admin, page, 'grant', username='teacher', course_key='come2201')[0] == 400
    assert post_choice(server, admin, page, 'grant', username='teacher', course_key=key, grant_context='invalid')[0] == 400
    assert post_choice(server, admin, page, 'create', username='forbidden', role='admin',
                       display_name='관리자', new_password=PASSWORD)[0] == 400
    assert all(a['username'] != 'forbidden' for a in identities.list_accounts())
    assert grants(identities, 'teacher') == ['come2201']


def test_disabled_account_cannot_receive_new_web_grants_even_from_stale_form(browser_http, admin):
    server, web, identities = browser_http
    key = web.courses.create_course(code='py107', name='추가 수업', year=2026, semester='1')['course_key']
    page = request(server, PATH, cookie=admin[0])[2].decode()
    identities.set_active('teacher', False)
    status, _, error = post_choice(server, admin, page, 'grant', username='teacher', course_key=key)
    assert status == 400 and '중지된 계정' in error.decode()
    assert grants(identities, 'teacher') == ['come2201']
    current = request(server, PATH, cookie=admin[0])[2].decode()
    assert 'value="teacher"' not in current.split('id="grant-course"')[1].split('id="revoke-course"')[0]
    assert post_choice(server, admin, current, 'revoke', grant='teacher:come2201')[0] == 303
    assert grants(identities, 'teacher') == []


def test_context_with_no_eligible_candidate_has_an_account_creation_link(browser_http, admin):
    server, _, _ = browser_http
    status, _, html = request(server, PATH + '?course_key=come2201', cookie=admin[0])
    assert status == 200
    add = html.decode().split('id="grant-course"')[1].split('id="revoke-course"')[0]
    assert 'href="#create-account"' in add and '<form' not in add
    assert '배정할 수 있는 활성 계정이 없습니다' in add
