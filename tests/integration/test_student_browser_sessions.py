"""Real HTTP with a browser-like cookie jar, including Secure/Path handling."""
from http.cookiejar import CookieJar, Cookie
import http.client
import json
import re
from urllib.parse import urlencode
from urllib.request import Request

import pytest

from test_course_portal import portal, request, csrf, WEB
from test_exam_paper_http import exam_http
from test_student_material_http import material_http

PASSWORD = 'synthetic cookie audit password'


class CookieBrowser:
    def __init__(self, server):
        self.server = server
        self.jar = CookieJar()

    def request(self, path, *, data=None, origin=WEB):
        headers = {}
        if data is not None:
            headers = {'Content-Type': 'application/x-www-form-urlencoded'}
            if origin is not None:
                headers['Origin'] = origin
        logical = Request(WEB + path, data=None if data is None else urlencode(data).encode(), headers=headers)
        self.jar.add_cookie_header(logical)
        connection = http.client.HTTPConnection(*self.server.server_address[:2], timeout=20)
        try:
            connection.request(logical.get_method(), path, body=logical.data, headers=dict(logical.header_items()))
            response = connection.getresponse()
            self.jar.extract_cookies(response, logical)
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def cookie(self, name):
        return next((cookie.value for cookie in self.jar if cookie.name == name), None)

    def signup(self, key='20269999', course='come3105'):
        _, _, body = self.request('/student/register')
        response = self.request('/student/register', data={
            'csrf': csrf(body), 'student_key': key, 'password': PASSWORD})
        if response[0] == 303 and course:
            _, _, page = self.request('/student/account')
            assert self.request('/student/enroll', data={'csrf': csrf(page), 'course_key': course})[0] == 200
        return response

    def course_login(self, course='come3105', *, key='20260001', password='student-pass-2026'):
        _, _, body = self.request(f'/courses/{course}')
        return self.request(f'/courses/{course}/login', data={
            'csrf': csrf(body), 'student_key': key, 'password': password})


def logout_csrf(body):
    form = re.search(rb'<form [^>]*action="/courses/[^"]+/logout"[^>]*>(.*?)</form>', body, re.S)
    assert form
    return csrf(form[1])


def assert_member_switched(browser, course, previous, headers):
    current = browser.cookie('autograde_member')
    assert current and current != previous
    assert browser.cookie('autograde_member_entry') is None
    assert browser.cookie(f'autograde_portal_{course}') is None
    assert headers.get_all('Set-Cookie')[-1].startswith('autograde_member=')
    assert request(browser.server, '/student/account', cookie=f'autograde_member={previous}')[0] == 403


def test_entry_cookie_does_not_replace_authenticated_member_cookie(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    token = browser.cookie('autograde_member')
    assert token and browser.cookie('autograde_member_entry') is None
    for path in ('/student/login', '/student/register'):
        status, headers, body = browser.request(path)
        assert status == 200
        assert browser.cookie('autograde_member') == token
        assert browser.cookie('autograde_member_entry')
        assert headers.get_all('Set-Cookie')[0].startswith('autograde_member_entry=')
        assert browser.request('/student/account')[0] == 200
    for item in browser.jar:
        assert item.secure and item.domain_specified is False
        assert item.has_nonstandard_attr('HttpOnly')
        assert item.get_nonstandard_attr('SameSite') == 'Lax'
    entry = next(item for item in browser.jar if item.name == 'autograde_member_entry')
    assert entry.path == '/student'
    account = next(item for item in browser.jar if item.name == 'autograde_member')
    assert account.path == '/'


def test_shared_seat_logout_confirmation_requires_original_login(portal):
    web, _, _, _, _ = portal
    browser = CookieBrowser(web)
    assert browser.course_login()[0] == 200
    _, _, first = browser.request('/student/account')
    token = csrf(first)
    value = {'csrf': token, 'reply': 'confirmed'}
    for origin in (None, 'https://unrelated.invalid'):
        assert browser.request('/student/logout', data=value, origin=origin)[0] == 403
    assert browser.request('/student/logout', data={**value, 'reply': 'unknown'})[0] == 400
    assert browser.request('/student/account')[0] == 200
    status, headers, result = browser.request('/student/logout', data=value)
    assert status == 200 and json.loads(result) == {'ok': True, 'signed_out': True}
    assert len(headers.get_all('Set-Cookie')) == 2 and 'no-store' in headers['Cache-Control']
    assert browser.cookie('autograde_member') is None
    assert browser.request('/student/account')[0] == 403
    assert browser.course_login()[0] == 200
    successor = browser.cookie('autograde_member')
    status, headers, _ = browser.request('/student/logout', data=value)
    assert status == 403 and 'Set-Cookie' not in headers
    assert browser.cookie('autograde_member') == successor
    assert browser.request('/student/account')[0] == 200


def test_previous_course_identity_cannot_return_after_next_student_logs_out(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.course_login()[0] == 200
    old = browser.cookie('autograde_member')
    assert old and browser.cookie('autograde_portal_come3105') is None
    assert browser.signup()[0] == 303
    _, _, body = browser.request('/student/account')
    status, headers, _ = browser.request('/student/logout', data={'csrf': csrf(body)})
    assert status == 303
    assert len(headers.get_all('Set-Cookie')) == 2
    assert browser.cookie('autograde_member') is None
    assert b'name="assignment_id"' not in browser.request('/courses/come3105')[2]
    # Even a copied pre-switch grant has been revoked server-side.
    assert b'name="assignment_id"' not in request(web, '/courses/come3105', cookie=f'autograde_member={old}')[2]


def test_successful_course_login_switches_member_and_clears_entry_cookie(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    old_member = browser.cookie('autograde_member')
    status, headers, body = browser.course_login()
    assert status == 200 and b'name="assignment_id"' in body
    assert_member_switched(browser, 'come3105', old_member, headers)
    _, _, body = browser.request('/courses/come3105')
    assert browser.request('/courses/come3105/logout', data={'csrf': logout_csrf(body)})[0] == 303
    assert browser.cookie('autograde_member') is None
    assert b'name="assignment_id"' not in browser.request('/courses/come3105')[2]


def test_invalid_member_cookie_fails_closed_until_explicit_course_login(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.course_login()[0] == 200
    browser.jar.set_cookie(Cookie(0, 'autograde_member', 'expired-member-cookie', None, False,
        'grade.example.edu', False, False, '/', True, True, None, True, None, None, {'HttpOnly': None}))
    assert b'name="assignment_id"' not in browser.request('/courses/come3105')[2]
    assert browser.course_login()[0] == 200
    assert browser.cookie('autograde_member') not in {None, 'expired-member-cookie'}
    assert b'name="assignment_id"' in browser.request('/courses/come3105')[2]


def test_new_member_login_revokes_previous_member_cookie(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    previous = browser.cookie('autograde_member')
    assert browser.signup(key='20268888')[0] == 303
    assert request(web, '/student/account', cookie=f'autograde_member={previous}')[0] == 403
    assert b'20268888' in browser.request('/student/account')[2]


@pytest.mark.parametrize('fixture_name,destination', [('material_http', 'materials'), ('exam_http', 'exam-papers')])
def test_material_and_exam_logout_revoke_common_login(request, fixture_name, destination):
    env = request.getfixturevalue(fixture_name)
    browser = CookieBrowser(env.server)
    env.portal.members.store.upload_eligibility('come2201', b'student_key\n20269999\n')
    assert browser.signup(course='come2201')[0] == 303
    from test_student_registration import activate_member
    activate_member(env.server, course='come2201')
    token = browser.cookie('autograde_member')
    base = f'/courses/come2201/{destination}'
    status, _, body = browser.request(base)
    assert status == 200 and b'name="csrf"' in body
    status, headers, body = browser.request(base + '/logout', data={'csrf': csrf(body)})
    assert status == 303 and headers['Location'] == '/student'
    assert browser.cookie('autograde_member') is None
    assert browser.request('/student/account')[0] == 403
    from test_course_portal import request as raw_request
    assert raw_request(env.server, '/student/account', cookie=f'autograde_member={token}')[0] == 403


def test_session_rotation_does_not_happen_on_csrf_or_origin_rejection(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    original = browser.cookie('autograde_member')
    _, _, body = browser.request('/student/login')
    form = {'csrf': csrf(body), 'student_key': '20269999', 'password': PASSWORD}
    assert browser.request('/student/login', data=form, origin='https://other.example.edu')[0] == 403
    assert browser.cookie('autograde_member') == original
    assert browser.request('/student/account')[0] == 200
    assert browser.request('/student/login', data={**form, 'csrf': 'invalid-csrf'})[0] == 403
    assert browser.cookie('autograde_member') == original
    assert browser.request('/student/account')[0] == 200


@pytest.mark.parametrize('origin', [None, 'null', 'https://other.example.edu', 'https://grade.example.edu:20000'])
def test_course_web_post_requires_exact_origin_without_rotating_login(portal, origin):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    _, _, body = browser.course_login()
    original = browser.cookie('autograde_member')
    status, headers, _ = browser.request('/courses/come3105/logout', data={'csrf': logout_csrf(body)}, origin=origin)
    assert status == 403 and not headers.get_all('Set-Cookie')
    assert browser.cookie('autograde_member') == original
    assert b'name="assignment_id"' in browser.request('/courses/come3105')[2]


@pytest.mark.parametrize('fixture_name,destination', [('material_http', 'materials'), ('exam_http', 'exam-papers')])
def test_direct_distribution_login_replaces_common_member_and_preserves_origin_boundary(request, fixture_name, destination):
    env = request.getfixturevalue(fixture_name)
    browser = CookieBrowser(env.server)
    assert browser.signup(course='come2201')[0] == 303
    old_member = browser.cookie('autograde_member')
    base = f'/courses/come2201/{destination}'
    _, _, body = browser.request(base)
    status, headers, _ = browser.request(base + '/login', data={
        'csrf': csrf(body), 'student_key': '20260001', 'password': 'student-pass-2026'})
    assert status == 303
    assert_member_switched(browser, 'come2201', old_member, headers)
    _, _, body = browser.request(base)
    original = browser.cookie('autograde_member')
    status, headers, _ = browser.request(base + '/logout', data={'csrf': csrf(body)}, origin=None)
    assert status == 403 and not headers.get_all('Set-Cookie')
    assert browser.cookie('autograde_member') == original
    assert browser.request(base + '/logout', data={'csrf': csrf(body)})[0] == 303
    assert b'name="password"' in browser.request(base)[2]


def test_direct_course_home_login_rotates_member_cookie(portal):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    old_member = browser.cookie('autograde_member')
    _, _, body = browser.request('/courses/come3105/portal')
    status, headers, _ = browser.request('/courses/come3105/portal/login', data={
        'csrf': csrf(body), 'student_key': '20260001', 'password': 'student-pass-2026'})
    assert status == 303
    assert_member_switched(browser, 'come3105', old_member, headers)
    assert b'20260001' in browser.request('/courses/come3105/portal')[2]
    original = browser.cookie('autograde_member')
    status, headers, _ = browser.request('/courses/come3105/portal/login', data={'csrf': 'unused'}, origin=None)
    assert status == 403 and not headers.get_all('Set-Cookie')
    assert browser.cookie('autograde_member') == original


def test_python_member_menu_and_course_tabs_are_distinct_and_reachable(portal):
    web, *_ = portal
    browser = CookieBrowser(web)
    guest = browser.request('/courses/come3105/assignments')[2].decode()
    assert 'aria-label="학생 메뉴"' not in guest and 'aria-label="수업 메뉴"' not in guest
    assert browser.course_login()[0] == 200
    for path in ('/student', '/student/account', '/student/password', '/courses/come3105/portal',
                 '/courses/come3105/assignments', '/courses/come3105/results', '/courses/come3105/privacy'):
        status, _, data = browser.request(path)
        assert status == 200, path
        page = data.decode()
        menu = page.split('aria-label="학생 메뉴">')[1].split('</nav>')[0]
        assert re.findall(r'>([^<>]+)</a>', menu) == ['내 수업', '수강 선택', '내 계정', '정보 활용 설정']
        assert menu.startswith('<a href="/student"')
        assert 'href="/student/account#course-catalog"' in menu
        assert 'href="/student/account#account-settings"' in menu
        if path.startswith('/courses/'):
            assert 'href="/courses/come3105/privacy"' in menu
            tabs = page.split('aria-label="수업 메뉴"')[1].split('</nav>')[0]
            assert re.findall(r'>([^<>]+)</a>', tabs) == ['실습 과제', '내 점수']
            if path.endswith('/results'):
                assert 'data-parent-link href="/courses/come3105/assignments"' in page
        else:
            assert 'aria-label="수업 메뉴"' not in page
            assert 'href="/student/account#privacy-settings"' in menu
            if path != '/student/password':
                for anchor in ('course-catalog', 'account-settings', 'privacy-settings'):
                    assert f'id="{anchor}"' in page
                assert 'href="/courses/come3105/privacy"' in page


def test_python_pending_member_cannot_navigate_to_unverified_course_settings(portal):
    web, *_ = portal
    browser = CookieBrowser(web)
    assert browser.signup()[0] == 303
    _, _, body = browser.request('/student/account')
    page = body.decode()
    assert 'id="privacy-settings"' in page and 'aria-label="학생 메뉴"' in page
    assert '/courses/come3105/privacy' not in page and '/courses/come3105/portal' not in page
    assert browser.request('/student/logout', data={'csrf': csrf(body)})[0] == 303
    assert 'aria-label="학생 메뉴"' not in browser.request('/student')[2].decode()
