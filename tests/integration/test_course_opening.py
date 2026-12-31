"""Reviewed course opening, using synthetic registrations and the actual instructor HTTP forms."""
from base64 import b64encode
from http.client import HTTPConnection
import re
from urllib.parse import urlencode

import pytest

from autograde.google_membership import GoogleMembership
from autograde.institution_plugins import InstitutionPlugins
from autograde.instructor_identity import InstructorIdentityStore
from autograde.platform_state import PlatformConflict
from autograde.student_registration import StudentRegistration
from test_course_start import apply, panel
from test_course_portal import cookie, request
from test_google_classroom_web import Classroom, CONTENT, STUDENT
from test_instructor_browser_auth import browser_http, login
from test_instructor_web import Browser, Forms, WEB, setup
from test_preparation_roster_web import create

__all__ = ['setup', 'browser_http']


def review(browser, base):
    page = browser.get(base + '/settings')
    assert page.status == 200
    body = page.body.split('data-testid="course-opening-review">')[1].split('</section>')[0]
    token = next(item['fields']['opening_review'] for item in Forms(body).forms if item['action'] == base + '/status')
    assert re.fullmatch('[0-9a-f]{64}', token)
    return body, token


def start(browser, base, token):
    return browser.post(base + '/status', status='active', confirm='yes', opening_review=token)


def denied(reply, courses, base):
    assert reply.status == 409 and 'role="alert"' in reply.body
    assert f'href="{base}/settings#course-status"' in reply.body
    assert courses.get_course(base.split('/')[2])['status'] == 'preparation'


def test_presentation_escapes_and_never_discloses_roster_in_receipt(setup):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    courses.update_course(key, name='<em>시험용</em>')
    store = StudentRegistration(state)
    empty, before = review(browser, base)
    assert '명단이 비어' in empty and '등록 0명' in empty
    store.upload_eligibility(key, b'student_key\n0000173265\n')
    shown, now = review(browser, base)
    assert '학번·비밀번호' in shown and '등록 1명' in shown and '0000173265' not in shown
    assert '&lt;em&gt;시험용&lt;/em&gt;' in shown and '<em>' not in shown
    assert f'href="{base}/students"' in shown and '준비 상태로 되돌릴 수 없습니다.' in shown
    assert before != now
    denied(start(browser, base, before), courses, base)
    assert start(browser, base, now).status == 303
    assert start(browser, base, now).status == 409
    assert courses.get_course(key)['status'] == 'active'


@pytest.mark.parametrize('condition', ['legacy', 'malformed', 'unicode', 'tampered', 'other_session',
                                       'other_section', 'section_change', 'missing_confirmation'])
def test_old_form_wrong_tab_and_section_never_prepare_runtime(setup, condition):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    calls = []
    courses.before_activate = calls.append
    fields = dict(status='active', confirm='yes', opening_review=review(browser, base)[1])
    if condition == 'legacy':
        del fields['opening_review']
    elif condition == 'malformed':
        fields['opening_review'] = None
    elif condition == 'unicode':
        fields['opening_review'] = '가' * 64
    elif condition == 'tampered':
        fields['opening_review'] = '0' * 64
    elif condition == 'other_session':
        other = Browser(browser.web)
        fields['opening_review'] = review(other, base)[1]
    elif condition == 'other_section':
        new = browser.post('/instructor/courses', code='python', name='Python 입문',
                           year='2026', semester='2', section='02', description='')
        fields['opening_review'] = review(browser, new.headers['Location'])[1]
    elif condition == 'section_change':
        courses.update_course(key, section='03')
    else:
        del fields['confirm']
    reply = browser.post(base + '/status', **fields)
    if condition == 'missing_confirmation':
        assert reply.status == 400
    else:
        denied(reply, courses, base)
    assert not calls and courses.get_course(key)['status'] == 'preparation'


def test_other_course_edit_does_not_invalidate_current_roster(setup):
    browser, state, courses, *_ = setup
    base, _ = create(browser)
    store = StudentRegistration(state)
    _, token = review(browser, base)
    store.upload_eligibility('come3105', b'student_key\n00123456\n')
    assert start(browser, base, token).status == 303


def test_last_second_swap_not_hidden_by_equal_counts(setup):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    store = StudentRegistration(state)
    store.upload_eligibility(key, b'student_key\n0001\n0002\n')
    before, token = review(browser, base)
    new = store.preview_eligibility(key, b'student_key\n0001\n0003\n', 'replace', actor='teacher')
    courses.before_activate = lambda k: store.apply_eligibility(k, new['change_id'], actor='teacher')
    denied(start(browser, base, token), courses, base)
    assert store.eligibility(key) == ['0001', '0003']
    after, changed = review(browser, base)
    assert '등록 2명' in before and '등록 2명' in after and token != changed
    courses.before_activate = None
    assert start(browser, base, changed).status == 303


@pytest.mark.parametrize('login,linked', [(True, False), (True, True), (False, True)])
def test_google_and_classroom_admission_modes_and_policy_switch(setup, login, linked):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    browser.web.google = Classroom()
    policy = browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=login,
                                                       default_classroom=linked)
    GoogleMembership(state)
    path = base + '/registrations/google'
    overview = panel(browser, base)
    assert f'href="{path}"' in overview and '학번·이메일 CSV' in overview
    if linked:
        assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert apply(browser, path + '-roster', CONTENT).status == 200
    shown, token = review(browser, base)
    assert '등록 2명' in shown and '학번·이메일' in shown and STUDENT not in shown
    assert ('Classroom 일치 1명' in shown) == linked
    assert ('마지막으로 동기화한 Classroom 명단' in shown) == linked
    if login:
        for screen in (panel(browser, base), browser.get(base + '/students').body):
            assert ('마지막으로 동기화한 Classroom 명단' in screen) == linked
    assert 'Classroom 미연결' not in shown
    assert ('명단 확인 필요 1명' in shown) == linked
    assert ('학번·비밀번호' in shown) != login
    assert ('Google 계정' in shown) == login
    assert ('활성화 코드는 필요 없습니다' in shown) == login
    assert ('수강 신청할 수 있습니다.' in shown) != login
    if login and not linked:
        policy.update(google_login=True, classroom=True, revision=policy.flags().revision,
                      actor='admin', reauthorize=lambda: None)
        no_link, _ = review(browser, base)
        assert 'Classroom 미연결' in no_link and 'CSV만으로 수강이 승인될 수 있습니다' in no_link
    policy.update(google_login=False, classroom=False, revision=policy.flags().revision,
                  actor='admin', reauthorize=lambda: None)
    denied(start(browser, base, token), courses, base)
    paused, _ = review(browser, base)
    assert '외부 명단 연동 중지' in paused and '학번·비밀번호' not in paused
    if login and linked:
        policy.update(google_login=True, classroom=False, revision=policy.flags().revision,
                      actor='admin', reauthorize=lambda: None)
        roster = browser.get(base + '/students').body
        assert '기관에서 외부 명단 연결을 중지했습니다' in roster
        assert '로그인하면 수업에 연결됩니다' not in roster


@pytest.mark.parametrize('login', [True, False])
def test_no_classroom_matches_does_not_suggest_students_can_join(setup, login):
    browser, state, *_ = setup
    base, _ = create(browser)
    browser.web.google = Classroom()
    browser.web.google.roster = []
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=login, default_classroom=True)
    path = base + '/registrations/google'
    assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert apply(browser, path + '-roster', CONTENT).status == 200
    shown, _ = review(browser, base)
    assert 'Classroom 일치 0명' in shown and '명단 확인 필요 2명' in shown
    assert '새로 참여할 수 있는 학생이 없습니다' in shown
    assert '수강 신청할 수 있습니다.' not in shown and '활성화 코드는 필요 없습니다' not in shown
    assert '현재 명단으로 참여할 수 있는 학생이 없습니다' in browser.get(base + '/students').body
    assert '일치하는 이메일이 없습니다' in panel(browser, base)


def test_classroom_same_match_count_different_students_requires_review(setup):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True, default_classroom=True)
    path = base + '/registrations/google'
    assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert apply(browser, path + '-roster', CONTENT).status == 200
    store = GoogleMembership(state)
    _, token = review(browser, base)
    for address in (STUDENT, 'other2026@gmail.com'):
        browser.web.google.roster = [dict(id='1', email=address)]
        assert browser.post(path + '/sync', synced_at=store.overview(key)['synced_at']).status == 200
        shown, updated = review(browser, base)
        assert 'Classroom 일치 1명' in shown and address not in shown
        assert (token == updated) == (address == STUDENT)
    denied(start(browser, base, token), courses, base)


def test_runtime_setup_errors_are_not_relabelled_as_old_reviews(setup):
    browser, _, courses, *_ = setup
    base, _ = create(browser)

    def fail(_):
        raise PlatformConflict('실행 환경 확인 필요')

    courses.before_activate = fail
    response = browser.open_course(base)
    assert response.status == 409 and '실행 환경 확인 필요' in response.body


@pytest.mark.parametrize('revoke', [True, False])
def test_teacher_grants_rechecked_after_initialization(setup, tmp_path, revoke):
    browser, _, courses, *_ = setup
    base, key = create(browser)
    web = browser.web
    identities = web.identities = InstructorIdentityStore(tmp_path / 'instructors.sqlite3')
    identities.initialize()
    password = 'synthetic test teacher secret'
    identities.create('teacher', '담당교수', 'instructor', password)
    identities.set_grant('teacher', key, allowed=True)
    auth = 'Basic ' + b64encode(f'teacher:{password}'.encode()).decode()
    page = web.request('GET', base + '/settings', {}, {}, authorization=auth)
    cookie = page.headers['Set-Cookie'].split(';', 1)[0].split('=', 1)
    fields, = [item['fields'] for item in Forms(page.body).forms if item['action'] == base + '/status']
    if revoke:
        courses.before_activate = lambda k: identities.set_grant('teacher', k, allowed=False)
    result = web.request('POST', base + '/status', dict(fields, confirm='yes'), dict([cookie]), WEB, auth)
    assert result.status == (403 if revoke else 303)
    assert courses.get_course(key)['status'] == ('preparation' if revoke else 'active')


@pytest.mark.parametrize('in_flight', [False, True])
def test_browser_grant_revocation_returns_standalone_sign_in_without_course_context(browser_http, in_flight):
    server, web, identities = browser_http
    course = web.courses.create_course(code='cs215', name='비공개 분반', year=2027, semester='1')
    key, base = course['course_key'], web._base(course)
    identities.set_grant('teacher', key, allowed=True)
    status, headers, _ = login(server)
    assert status == 303
    session = cookie(headers)
    status, _, settings = request(server, base + '/settings', cookie=session)
    assert status == 200
    fields, = [f['fields'] for f in Forms(settings.decode()).forms if f['action'] == base + '/status']
    if in_flight:
        web.courses.before_activate = lambda k: identities.set_grant('teacher', k, allowed=False)
    else:
        identities.set_grant('teacher', key, allowed=False)

    def submit(accept, origin):
        client = HTTPConnection(*server.server_address[:2], timeout=5)
        try:
            client.request('POST', base + '/status', urlencode(dict(fields, confirm='yes')),
                           {'Cookie': session, 'Origin': origin, 'Accept': accept,
                            'Content-Type': 'application/x-www-form-urlencoded'})
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    status, headers, body = submit('text/html,application/xhtml+xml', WEB)
    assert status == 401 and headers['Content-Type'].startswith('text/html')
    assert headers['Cache-Control'] == 'no-store' and 'Set-Cookie' not in headers
    text = body.decode()
    assert '이번 요청으로 운영 상태를 변경하지 않았습니다' in text and 'href="/instructor/login"' in text
    assert not any(s in text for s in (course['name'], base, '담당 교수자', fields['opening_review'], fields['csrf']))
    assert web.courses.get_course(key)['status'] == 'preparation'
    for accept, origin in (('application/json', WEB), ('text/html', 'https://foreign.invalid')):
        status, headers, _ = submit(accept, origin)
        assert status == 401 and headers.get_content_type() == 'application/json'
    status, headers, _ = request(server, '/instructor/api/v1/bootstrap', cookie=session)
    assert status == 401 and headers['Content-Type'].startswith('application/json')
