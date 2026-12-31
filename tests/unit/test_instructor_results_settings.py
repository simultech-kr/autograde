"""Results opt-in through the real instructor controller, sessions and on-disk policy."""
import base64
import re

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import COOKIE, totp
from autograde.instructor_web import InstructorWeb
from autograde.pilot_config import NextResultsPolicy, load_pilot_config
from autograde.platform_service import PlatformAPIError, StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


WEB = 'https://grade.example.edu:20010'
PASSWORD = 'synthetic-test-password-2026'
BOOTSTRAP = '/instructor/api/v1/bootstrap'


def settings(key):
    return f'/courses/{key}/instructor/settings'


def action(key):
    return settings(key) + '/results-screen'


@pytest.fixture
def portal(tmp_path):
    config = tmp_path / 'pilot.csv'
    config.write_text(
        'key,value\ncourse_key,py101\ndata_root,state\n'
        'public_base_url,https://grade.example.edu:20000\nlisten,127.0.0.1\nport,18080\n'
        f'web_public_base_url,{WEB}\nweb_port,18081\nnext_web_port,18082\n'
        'instructor_assignment_web_enabled,true\ninstructor_auth_mode,personal\n'
        'instructor_next_results_enabled,false\n', encoding='utf-8')
    paths = AppPaths.from_value(tmp_path / 'state').ensure()
    state = PlatformStateStore(paths.database, initialize=False)
    state.migrate(seed_pilot_courses=False)
    courses = CourseAdminService(state)
    a, b, c = [courses.create_course(code='py101', name='파이썬 입문', year=2026,
                                    semester='2', section=section)['course_key']
               for section in ('01', '02', '03')]
    for key in (a, b):
        courses.set_status(key, 'active')
    identities = InstructorIdentityStore(paths.root / 'instructor-identities.sqlite3', browser_auth=True)
    identities.initialize()
    identities.create('owner', '관리자', 'admin', PASSWORD)
    identities.check_ready()
    auth = identities.browser
    token, level = auth.login('owner', PASSWORD)
    assert level == 'enroll'
    seed = auth.begin_enrollment(token)
    token, _ = auth.finish_enrollment(token, totp(seed, int(auth.clock()) // 30))
    secret = b'w' * 32
    web = InstructorWeb(courses, EnrollmentAdminService(state, secret),
                        AssignmentAdminService(state, paths, course_status=courses.get_course),
                        authorize=None, identities=identities, web_url=WEB, secret=secret,
                        next_ui_policy=NextResultsPolicy(load_pilot_config(config)))
    return web, {COOKIE: token}, config, a, b, c


def form(web, cookies, key, expected='enable'):
    page = web.request('GET', settings(key), {}, cookies)
    assert page.status == 200 and 'id="results-screen"' in page.body
    block = re.search(r'<form [^>]*action="' + re.escape(action(key)) + r'"[^>]*>(.*?)</form>', page.body, re.S)
    assert block and 'name="confirm"' in block[1] and 'required' in block[1]
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', block[1]))
    assert fields['action'] == expected and fields['revision'] and fields['csrf']
    assert fields['confirm'] == 'yes'
    return fields


def change(web, cookies, key, expected='enable'):
    result = web.request('POST', action(key), form(web, cookies, key, expected), cookies, WEB)
    assert result.status == 303 and result.headers['Location'] == settings(key) + '#results-screen'


def test_preparation_leads_to_roster_and_explicit_activation_before_results(portal):
    web, cookies, config, _, _, key = portal
    original = config.read_bytes()
    base = f'/courses/{key}/instructor'
    page = web.request('GET', settings(key), {}, cookies)
    assert page.status == 200 and 'id="course-status"' in page.body
    section = page.body.split('id="results-screen"', 1)[1].split('</section>', 1)[0]
    assert action(key) not in section and '되돌릴 수 없습니다' in section
    assert 'href="#course-status"' in section and f'href="{base}/students"' in section
    assert web.request('GET', base + '/students', {}, cookies).status == 200
    assert web.courses.get_course(key)['status'] == 'preparation'

    status = base + '/status'
    start = re.search(r'<form [^>]*action="' + re.escape(status) + r'"[^>]*>(.*?)</form>', page.body, re.S)
    assert start and '수업 운영 시작' in start[1]
    fields = dict(re.findall(r'name="(\w+)" value="([^"]*)"', start[1]))
    assert fields['confirm'] == 'yes' and fields['status'] == 'active'
    assert web.request('POST', status, fields, cookies, WEB).status == 303
    assert config.read_bytes() == original and not web.next_ui_policy()
    change(web, cookies, key)
    assert web.next_ui_policy() == {key}


def test_admin_connects_one_section_at_a_time_and_can_revert_immediately(portal):
    web, cookies, config, a, b, _ = portal
    original = config.read_bytes()
    assert web.request('GET', BOOTSTRAP, {}, cookies).status == 404
    change(web, cookies, a)
    assert next(config.parent.glob('*backup*')).read_bytes() == original
    assert web.next_ui_policy() == {a}
    assert f'/app?course_key={a}' in web.request('GET', settings(a), {}, cookies).body
    change(web, cookies, b)
    assert web.next_ui_policy() == {a, b}
    change(web, cookies, a, 'disable')
    response = web.request('GET', BOOTSTRAP, {}, cookies)
    assert response.status == 200 and [course['course_key'] for course in response.body['courses']] == [b]
    web.courses.set_status(b, 'archived')
    change(web, cookies, b, 'disable')
    assert not web.next_ui_policy()
    assert web.request('GET', BOOTSTRAP, {}, cookies).status == 404


def test_form_cannot_target_other_section_or_ignore_changed_course_and_config(portal):
    web, cookies, config, a, b, c = portal
    original = config.read_bytes()
    fields = form(web, cookies, a)
    assert action(c) not in web.request('GET', settings(c), {}, cookies).body
    assert web.request('POST', action(b), fields, cookies, WEB).status == 409
    unchecked = fields.copy()
    del unchecked['confirm']
    for modified in (dict(fields, course_key=b), unchecked, dict(fields, action='replace')):
        assert web.request('POST', action(a), modified, cookies, WEB).status == 400
    web.courses.update_course(a, name='파이썬 심화')
    assert web.request('POST', action(a), fields, cookies, WEB).status == 409
    assert config.read_bytes() == original and not list(config.parent.glob('*backup*'))
    fields = form(web, cookies, a)
    change(web, cookies, b)
    saved = config.read_bytes()
    assert web.request('POST', action(a), fields, cookies, WEB).status == 409
    assert config.read_bytes() == saved and web.next_ui_policy() == {b}


def test_origin_csrf_and_live_installation_identity_are_required(portal):
    web, cookies, config, a, _, _ = portal
    fields = form(web, cookies, a)
    for origin, data in [('https://other.example.edu', fields), (WEB, dict(fields, csrf='wrong'))]:
        with pytest.raises(PlatformAPIError) as exc:
            web.request('POST', action(a), data, cookies, origin)
        assert exc.value.status == 403
    changed = config.read_bytes().replace(b'data_root,state', b'data_root,unrelated')
    config.write_bytes(changed)
    assert action(a) not in web.request('GET', settings(a), {}, cookies).body
    failure = web.request('POST', action(a), fields, cookies, WEB)
    assert failure.status == 409 and str(config) not in failure.body
    assert config.read_bytes() == changed and not list(config.parent.glob('*backup*'))


def test_backup_failure_is_private_and_only_successful_retry_is_audited(portal, monkeypatch):
    web, cookies, config, a, _, _ = portal
    original = config.read_bytes()
    fields = form(web, cookies, a)

    def fail(*_):
        raise PermissionError(f'cannot write backup for {config}')

    with monkeypatch.context() as patch:
        patch.setattr('autograde.portal_ui_config._backup', fail)
        error = web.request('POST', action(a), fields, cookies, WEB)
    assert error.status == 503 and str(config) not in error.body and 'cannot write backup' not in error.body
    assert settings(a) + '#results-screen' in error.body
    assert config.read_bytes() == original and not web.next_ui_policy()
    change(web, cookies, a)
    auth = web.identities.browser
    events = [row for row in auth.audit() if row['action'] == 'results_screen_enable']
    assert len(events) == 1 and events[0]['course_key'] == a
    assert events[0]['actor'] == auth.session(cookies[COOKIE])['principal'].user_id


@pytest.mark.parametrize('role', ['instructor', 'assistant'])
def test_instructor_with_section_grant_cannot_change_the_results_policy(portal, role):
    web, cookies, config, a, _, _ = portal
    fields = form(web, cookies, a)
    web.identities.create('teacher', '담당 교수자', role, PASSWORD)
    web.identities.set_grant('teacher', a, allowed=True)
    auth = web.identities.browser
    token, _ = auth.login('teacher', PASSWORD)
    teacher = {COOKIE: token}
    fields['csrf'] = auth.session(token)['csrf']
    assert action(a) not in web.request('GET', settings(a), {}, teacher).body
    if role == 'assistant':
        with pytest.raises(PlatformAPIError) as exc:
            web.request('POST', action(a), fields, teacher, WEB)
        assert exc.value.status == 403 and exc.value.code == 'instructor_read_only'
    else:
        assert web.request('POST', action(a), fields, teacher, WEB).status == 403
    assert not web.next_ui_policy() and not list(config.parent.glob('*backup*'))


@pytest.mark.parametrize('shared', [True, False])
def test_even_an_admin_using_basic_authorization_cannot_configure_results(portal, shared):
    web, cookies, config, a, _, _ = portal
    fields = form(web, cookies, a)
    username = 'instructor' if shared else 'owner'
    basic = 'Basic ' + base64.b64encode((username + ':' + PASSWORD).encode()).decode()
    if shared:
        web.identities = None
        auth = object.__new__(StudentPlatformService)
        auth._instructor_token = PASSWORD
        web.authorize = auth._authorize_instructor
    else:
        web.identities = InstructorIdentityStore(web.identities.path, browser_auth=False)
    page = web.request('GET', settings(a), {}, {}, authorization=basic)
    assert page.status == 200 and action(a) not in page.body
    name, value = page.headers['Set-Cookie'].split(';', 1)[0].split('=', 1)
    fields['csrf'] = re.search('name="csrf" value="([^"]+)"', page.body)[1]
    assert web.request('POST', action(a), fields, {name: value}, WEB, basic).status == 403
    assert not web.next_ui_policy() and not list(config.parent.glob('*backup*'))
