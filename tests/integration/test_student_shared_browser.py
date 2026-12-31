"""A shared seat must not receive private responses prepared before sign-out."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier, Event

import pytest

from autograde import student_portal_api
from test_course_portal import portal, request as http_request, WEB
from test_legacy_student_portal_api import login, own
from test_student_gradebook_http import prepare as publish_gradebook
from test_student_workbench_api import pin
from test_student_browser_sessions import CookieBrowser
import test_exam_paper_http as exams
import test_student_material_http as materials
from test_exam_paper_http import exam_http
from test_student_material_http import material_http

KEY = '20260001'
COURSE = 'come2201'


def pause_after(monkeypatch, obj, method):
    """Pause only the first read so a second request can switch the browser."""
    ready, resume = Event(), Event()
    original = getattr(obj, method)

    def paused(*args, **kwargs):
        result = original(*args, **kwargs)
        if not ready.is_set():
            ready.set()
            assert resume.wait(10)
        return result

    monkeypatch.setattr(obj, method, paused)
    return ready, resume


def interrupt_by_logout(browser, csrf, pause, path, **options):
    ready, resume = pause
    token = browser.cookie('autograde_member')
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(http_request, browser.server, path, cookie=f'autograde_member={token}', **options)
        try:
            assert ready.wait(5)
            logout = pool.submit(browser.request, '/student/api/logout', data={'csrf': csrf})
            assert logout.result(timeout=3)[0] == 200
        finally:
            resume.set()
        status, headers, body = pending.result()
    assert status in (401, 403)
    assert KEY.encode() not in body and csrf.encode() not in body
    # A fresh login form may set only the course entry challenge.
    if headers.get('Set-Cookie'):
        assert path.endswith('/results') and headers['Set-Cookie'].startswith('autograde_portal_')
    assert materials.PDF not in body and not headers.get('Content-Disposition')
    return body


@pytest.mark.parametrize('path', ['/student/api/bootstrap', '/student/account', '/student/api/home',
                                  '/student/api/session', '/student/api/session?course_key=come3105',
                                  '/student/api/course/come3105'])
def test_member_snapshot_denied_after_logout(portal, monkeypatch, path):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    account, _ = login(browser)
    if path == '/student/api/session':
        pause = pause_after(monkeypatch, facade.members.store, 'account')
    elif path.startswith('/student/api/session?'):
        pause = pause_after(monkeypatch, facade.members, 'course_credential')
    elif path.startswith('/student/api/course/'):
        pause = pause_after(monkeypatch, student_portal_api, 'submission_overview')
    else:
        pause = pause_after(monkeypatch, facade.members.store, 'summary')
    interrupt_by_logout(browser, account['csrf'], pause, path)


def test_delayed_login_response_cannot_overwrite_replacement_cookie(portal, monkeypatch):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    csrf = json.loads(browser.request('/student/api/bootstrap')[2])['result']['csrf']
    ready, resume = pause_after(monkeypatch, facade.members.store, 'summary')
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(browser.request, '/student/api/login', data={
            'csrf': csrf, 'student_key': KEY, 'password': 'student-pass-2026'})
        try:
            assert ready.wait(5)
            replacement = CookieBrowser(web)
            login(replacement)
        finally:
            resume.set()
        status, headers, body = pending.result()
    assert status == 401 and KEY.encode() not in body
    assert not headers.get('Set-Cookie') and browser.cookie('autograde_member') is None
    assert replacement.request('/student/account')[0] == 200


@pytest.mark.parametrize('via_api', [True, False])
def test_logout_can_interrupt_file_read(material_http, monkeypatch, via_api):
    env = material_http
    path = materials.download_path(materials.publish_material(env))
    browser = CookieBrowser(env.server)
    account, _ = login(browser)
    course = own(browser, COURSE)
    item, = course['materials']['items']
    data = {'csrf': course['csrf']}
    if via_api:
        path, data = item['download_path'], pin(item, course['csrf'])
    pause = pause_after(monkeypatch, env.materials, 'download_snapshot')
    interrupt_by_logout(browser, account['csrf'], pause, path, method='POST', origin=WEB, data=data)


@pytest.mark.parametrize('fixture, module, publish, attr, method', [
    ('material_http', materials, materials.publish_material, 'materials', 'download_snapshot'),
    ('exam_http', exams, exams.publish_paper, 'papers', 'download'),
])
@pytest.mark.parametrize('listing', [True, False])
def test_private_file_response_denied_after_password_change(
        request, monkeypatch, fixture, module, publish, attr, method, listing):
    env = request.getfixturevalue(fixture)
    path = module.download_path(publish(env))
    browser = module.student_login(env)
    service = getattr(env, attr)
    operation = 'list_for_student' if listing else method
    original = getattr(service, operation)

    def rotated(*args, **kwargs):
        result = original(*args, **kwargs)
        env.services[COURSE].set_student_password(student_key=KEY, password='654321')
        return result

    monkeypatch.setattr(service, operation, rotated)
    status, headers, body = browser.get(path.rsplit('/', 2)[0]) if listing else browser.post(path)
    assert status == 403
    assert KEY.encode() not in body and module.PDF not in body
    assert not headers.get('Content-Disposition') and not headers.get('X-Autograde-SHA256')


@pytest.mark.parametrize('section', ['assignments', 'results', 'privacy'])
def test_html_read_denied_after_rotation_during_navigation(portal, monkeypatch, section):
    web, _, services, facade, _ = portal
    browser = CookieBrowser(web)
    account, _ = login(browser)
    original = facade._student_nav

    def rotate(*args, **kwargs):
        navigation = original(*args, **kwargs)
        services[COURSE].set_student_password(student_key=KEY, password='654321')
        return navigation

    monkeypatch.setattr(facade, '_student_nav', rotate)
    status, _, body = browser.request(f'/courses/{COURSE}/{section}')
    assert status == 403
    assert account['csrf'].encode() not in body and KEY.encode() not in body


def test_course_login_superseded_while_rendering_does_not_reset_browser(portal, monkeypatch):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    ready, resume = pause_after(monkeypatch, facade, '_student_nav')
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(browser.course_login, COURSE)
        try:
            assert ready.wait(5)
            replacement = CookieBrowser(web)
            assert replacement.course_login('come3105')[0] == 200
        finally:
            resume.set()
        status, headers, body = pending.result()
    assert status == 403 and KEY.encode() not in body and b'asn_come2201' not in body
    assert not headers.get('Set-Cookie') and browser.cookie('autograde_member') is None
    assert replacement.request('/student/account')[0] == 200


@pytest.mark.parametrize('via_api', [True, False])
def test_one_login_can_read_two_courses_at_the_same_time(portal, monkeypatch, via_api):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    login(browser)
    grant = 'autograde_member=' + browser.cookie('autograde_member')
    both_reading = Barrier(2, timeout=5)
    owner, method = (student_portal_api, 'submission_overview') if via_api else (facade, '_assignments')
    original = getattr(owner, method)

    def simultaneous(*args, **kwargs):
        both_reading.wait()
        return original(*args, **kwargs)

    monkeypatch.setattr(owner, method, simultaneous)
    prefix = '/student/api/course/' if via_api else '/courses/'
    courses = ('come3105', 'come2201')
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [pool.submit(http_request, web, prefix + course, cookie=grant) for course in courses]
        for course, response in zip(courses, pending):
            status, headers, body = response.result()
            assert status == 200 and not headers.get('Set-Cookie')
            for candidate in courses:
                assert (f'asn_{candidate}'.encode() in body) == (candidate == course)
    assert browser.request('/student/account')[0] == 200


def test_logout_can_interrupt_personal_material_search(material_http, monkeypatch):
    from autograde import student_workbench_api
    env = material_http
    materials.publish_material(env)
    browser = CookieBrowser(env.server)
    account, _ = login(browser)
    pause = pause_after(monkeypatch, student_workbench_api, 'material_catalog')
    interrupt_by_logout(browser, account['csrf'], pause, f'/student/api/course/{COURSE}/materials/search',
                        method='POST', origin=WEB,
                        data={'csrf': account['csrf'], 'page': '1', 'query': '', 'format': 'all'})


@pytest.mark.parametrize('path, operation', [
    ('/student/api/privacy', 'overview'),
    (f'/student/api/course/{COURSE}/privacy', 'snapshot'),
])
def test_logout_can_interrupt_privacy_read(portal, monkeypatch, path, operation):
    web, _, _, facade, _ = portal
    browser = CookieBrowser(web)
    account, _ = login(browser)
    pause = pause_after(monkeypatch, facade.privacy, operation)
    interrupt_by_logout(browser, account['csrf'], pause, path)


@pytest.mark.parametrize('path', ['/student/api/course/come3105', '/courses/come3105/results'])
def test_logout_drops_private_gradebook_already_read_from_sqlite(portal, monkeypatch, path):
    web, _, _, facade, _ = portal
    publish_gradebook(portal)
    browser = CookieBrowser(web)
    account, _ = login(browser)
    status, _, before = browser.request(path)
    assert status == 200 and b'9.5' in before and b'ONLY-OTHER-STUDENT' not in before
    pause = pause_after(monkeypatch, facade.gradebook, 'student_view')
    after = interrupt_by_logout(browser, account['csrf'], pause, path)
    assert b'9.5' not in after and b'onerror=alert(1)' not in after
