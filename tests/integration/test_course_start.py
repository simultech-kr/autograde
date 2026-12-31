"""Opening a course must follow the actual institution and section enrollment rules."""
from base64 import b64encode
from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlsplit

import pytest
from test_course_portal import SECRET, portal
from test_course_portal import request as http_request
from test_google_classroom_web import CONTENT, STUDENT, Classroom
from test_instructor_submission_review import AUTH as PORTAL_AUTH
from test_instructor_ux import release
from test_instructor_web import AUTH, WEB, setup
from test_preparation_roster_web import confirm_form, create
from test_submission_timeline import scenario

from autograde.assignment_admin import (
    AssignmentAdminService,
    initialize_assignment_admin,
)
from autograde.course_admin import (
    CourseAdminService,
    EnrollmentAdminService,
    initialize_course_admin,
)
from autograde.google_membership import GoogleMembership
from autograde.institution_plugins import InstitutionPlugins
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_web import InstructorWeb
from autograde.settings import AppPaths
from autograde.student_registration import StudentRegistration

# Pytest discovers these shared service fixtures in this module.
__all__ = ['portal', 'setup']


class StartActions(HTMLParser):
    """Check action priority without depending on a particular attribute order."""

    def __init__(self, body):
        super().__init__()
        self.primary = []
        self.invitation = None
        self.current = 0
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'details' and 'data-course-invitation' in attrs:
            self.invitation = 'open' in attrs
        if attrs.get('aria-current') == 'step':
            self.current += 1
        if tag in ('a', 'button') and 'primary' in attrs.get('class', '').split():
            if 'data-copy-notice' in attrs:
                # The handoff script reveals the copy button when JS is available.
                assert self.invitation is True
                self.primary.append('copy-invite')
            else:
                assert 'hidden' not in attrs
                self.primary.append(attrs['href'])


def expect_action(body, target, *, invitation=None, step=None):
    actions = StartActions(body)
    assert actions.invitation is invitation
    assert actions.primary == [target]
    assert actions.current == int(step is not None)
    if step is not None:
        assert '다음 할 일 · ' + step in body
    else:
        assert '수업 운영 현황' in body and '다음 할 일' not in body


def panel(browser, base):
    response = browser.get(base)
    assert response.status == 200
    return response.body.split('data-testid="course-start">')[1].split('</section>')[0]


def students(browser, base, status='all', **query):
    result = browser.web.request('GET', base + '/students', dict(query, status=status),
                                 browser.cookies, authorization=AUTH)
    assert result.status == 200
    return result.body


def apply(browser, path, content):
    review = confirm_form(browser.post(path, file=content).body)
    return browser.post(review['action'], change_id=review['fields']['change_id'], confirm='yes')


def test_invite_only_after_matching_roster_and_opening(setup):
    browser, state, *_ = setup
    store = StudentRegistration(state)
    base, key = create(browser)
    csv = b'student_key\n000123\n000456\n'
    stage = panel(browser, base)
    assert '등록 0명' in stage and 'data-course-invitation' not in stage
    expect_action(stage, base + '/registrations#roster-management', step='수강 명단')
    path = base + '/registrations/roster'
    review = confirm_form(browser.post(path, file=csv).body)
    assert browser.open_course(base).status == 303
    response = browser.post(review['action'], change_id=review['fields']['change_id'], confirm='yes')
    assert response.status == 409 and '명단 다시 확인' in response.body and not store.eligibility(key)
    assert 'data-course-invitation' not in panel(browser, base)
    assert apply(browser, path, csv).status == 200
    stage = panel(browser, base)
    assert '등록 2명' in stage and '이용 가능 0명' in stage and '000123' not in stage
    expect_action(stage, 'copy-invite', invitation=True, step='수강 연결')
    assert WEB + '/app/student?course_key=' + key in stage and '현재 컴퓨터에서만' not in stage
    assert '학번과 개인 비밀번호' in stage and '01분반' in stage and 'data-copy-notice' in stage
    assert 'value="preparation"' not in browser.get(base+'/settings').body


def test_verification_overview_follows_application_and_activation_without_roster_details(setup, monkeypatch):
    browser, state, *_ = setup
    store = StudentRegistration(state)
    base, key = create(browser)
    number = '001234567'
    assert apply(browser, base + '/registrations/roster', f'student_key\n{number}\n'.encode()).status == 200
    prepared = panel(browser, base)
    assert 'course-verification' not in prepared
    expect_action(prepared, base + '/settings#course-status', step='수업 운영')
    assert browser.open_course(base).status == 303
    # An overview read must not load student rows even for a busy section.
    monkeypatch.setattr(StudentRegistration, 'roster_overview', lambda *a, **kw: pytest.fail('loaded roster'))
    waiting = panel(browser, base)
    expect_action(waiting, 'copy-invite', invitation=True, step='수강 연결')
    assert '발급 대기 0명' in waiting and '입력 대기 0명' in waiting
    assert f'href="{base}">수강 상태 새로고침' in waiting
    assert 'status=issue_needed' not in waiting and 'status=awaiting_entry' not in waiting
    account = store.register(number, 'synthetic student password', course=key)
    requested = panel(browser, base)
    expect_action(requested, base + '/students?status=issue_needed', invitation=False, step='수강 연결')
    assert '발급 대기 1명' in requested and '화면 공유를 멈추고' in requested
    assert f'href="{base}/students?status=issue_needed"' in requested
    assert 'status=awaiting_entry' not in requested
    token = store.issue_token(key, number, 'activate', actor='test', reason='synthetic reason')['token']
    issued = panel(browser, base)
    expect_action(issued, base + '/students?status=awaiting_entry', invitation=False, step='수강 연결')
    assert '발급 대기 0명' in issued and '입력 대기 1명' in issued and '15분 안에' in issued
    assert f'href="{base}/students?status=awaiting_entry"' in issued
    assert 'status=issue_needed' not in issued
    store.activate_token(account, token)
    complete = panel(browser, base)
    assert '이용 가능 1명' in complete and 'course-verification' not in complete
    expect_action(complete, base + '/assignments', invitation=False, step='과제 공개')
    for view in (waiting, requested, issued, complete):
        assert all(value not in view for value in (number, token, 'synthetic reason', account['password_hash']))


def test_read_only_no_management_steps(setup, tmp_path, monkeypatch):
    browser, state, *_ = setup
    StudentRegistration(state)
    base, key = create(browser)
    assert browser.open_course(base).status == 303
    release(state, course=key)
    monkeypatch.setattr(browser.web.catalog, '_open_progress', lambda *_: pytest.fail('read-only progress query'))
    ids = InstructorIdentityStore(tmp_path/'faculty.sqlite3')
    ids.initialize()
    password = 'synthetic assistant password'
    ids.create('assistant', 'test', 'assistant', password)
    ids.set_grant('assistant', key, allowed=True)
    browser.web.identities = ids
    auth = 'Basic ' + b64encode(f'assistant:{password}'.encode()).decode()
    response = browser.web.request('GET', base, {}, {}, authorization=auth)
    assert response.status == 200 and 'data-testid="course-start"' not in response.body
    assert '진행 중인 과제 1개' in response.body and 'data-testid="next-assignment"' not in response.body
    assert StartActions(response.body).invitation is None


def test_verification_has_priority_over_an_open_assignment_and_does_not_expose_student_identity(setup):
    browser, state, courses, *_ = setup
    base, key = create(browser)
    courses.update_course(key, name='Python <실습> & 실험', section='03')
    registration = StudentRegistration(state)
    numbers = ['20261234', '20269876']
    registration.upload_eligibility(key, ('student_key\n' + '\n'.join(numbers) + '\n').encode())
    assert browser.open_course(base).status == 303
    release(state, course=key)
    page = browser.get(base).body
    section = page.split('data-testid="overview-section">')[1].split('</div>')[0]
    assert 'Python &lt;실습&gt; &amp; 실험 · 2026학년도 2학기 · 03분반' in section
    assert '운영' in section and 'Python <실습>' not in page
    waiting = panel(browser, base)
    expect_action(waiting, 'copy-invite', invitation=True, step='수강 연결')
    assert '03분반' in waiting and 'Python &lt;실습&gt; &amp; 실험' in waiting
    accounts = [registration.register(number, 'synthetic student password', course=key) for number in numbers]
    token = registration.issue_token(key, numbers[0], 'activate', actor='test', reason='verify student')['token']
    mixed = panel(browser, base)
    assert '발급 대기 1명' in mixed and '입력 대기 1명' in mixed
    expect_action(mixed, base + '/students?status=issue_needed', invitation=False, step='수강 연결')
    registration.activate_token(accounts[0], token)
    partial = panel(browser, base)
    expect_action(partial, base + '/students?status=issue_needed', invitation=False, step='수강 연결')
    assert '현재 명단 2명 중 1명 이용 가능' in partial
    for stage in (waiting, mixed, partial):
        assert '진행 중 1개' in stage and 'data-testid="next-assignment"' not in stage
        assert not any(secret in stage for secret in (*numbers, token, 'verify student', accounts[0]['password_hash']))


def test_first_submission_changes_target_and_resubmission_stays_one_per_assignment(portal, tmp_path):
    server, _, services, facade, _ = portal
    service, _, first, retry, submit, _ = scenario(portal, tmp_path)
    state = service.state
    initialize_course_admin(state)
    initialize_assignment_admin(state)
    courses = CourseAdminService(state)
    assignments = AssignmentAdminService(state, AppPaths.from_value(tmp_path / 'data').ensure(),
                                         course_status=courses.get_course)
    web = facade.instructor = InstructorWeb(
        courses, EnrollmentAdminService(state, SECRET), assignments,
        authorize=service._authorize_instructor, secret=SECRET, web_url=WEB, dashboard_service=services.__getitem__)
    base = '/courses/come3105/instructor'

    def overview(course='come3105'):
        status, _, raw = http_request(server, f'/courses/{course}/instructor', authorization=PORTAL_AUTH)
        assert status == 200
        return raw.decode().split('data-testid="course-start">')[1].split('</section>')[0]

    # The scenario has already accepted the assignment. Acceptance is not a formal submission.
    # The nearer deadline belongs to a different assignment than the one being submitted.
    release(state, course='come3105', assignment_id='due_first', due_at=service._now() + timedelta(hours=1))
    opened = overview()
    expect_action(opened, base + '/assignments/due_first#student-handoff', invitation=False, step='공식 제출')
    assert '진행 중 2개' in opened and '접수 0건' in opened and '먼저 안내할 과제' in opened
    assert 'CLI &lt;Lab&gt;' in opened and 'CLI <Lab>' not in opened
    assert base + '/submissions?assignment_id=due_first' in opened
    result = base + '/submissions?assignment_id=asn_come3105'
    original_id = submit(first, 'first-answer')['submission']['submission_id']
    received = overview()
    retry_id = submit(retry, 'revised-answer')['submission']['submission_id']
    assert original_id != retry_id
    revised = overview()
    for stage in (received, revised):
        expect_action(stage, result, invitation=False)
        assert '최근 제출이 있는 과제' in stage and 'come3105 실습' in stage
        assert '접수 1건' in stage and '최근 제출 결과 확인' in stage
        assert base + '/assignments/asn_come3105#student-handoff' in stage
    for stage in (opened, received, revised):
        assert not any(value in stage for value in ('20260001', original_id, retry_id, 'asn_come2201'))
    other = overview('come2201')
    assert '접수 0건' in other and 'asn_come3105' not in other

    # Follow the same scoped URL on a legacy installation and after enabling Next.js for this course.
    status, _, body = http_request(server, result, authorization=PORTAL_AUTH)
    assert status == 200 and retry_id.encode() in body and original_id.encode() not in body
    web.next_ui_policy = lambda: frozenset({'come3105'})
    expect_action(overview(), result, invitation=False)
    status, headers, _ = http_request(server, result, authorization=PORTAL_AUTH)
    assert status == 303
    target = urlsplit(headers['Location'])
    assert not target.scheme and not target.netloc and target.path == '/app'
    assert sorted(parse_qsl(target.query)) == [('assignment_id', 'asn_come3105'), ('course_key', 'come3105')]


@pytest.mark.parametrize('linked', [True, False])
def test_pause_only_required_plugin_and_preserve_roster(setup, linked):
    browser, state, *_ = setup
    base, key = create(browser)
    browser.web.google = Classroom()
    policy = browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True, default_classroom=True)
    path = base + '/registrations/google'
    if linked:
        assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert apply(browser, path + '-roster', CONTENT).status == 200
    assert browser.open_course(base).status == 303
    stage = panel(browser, base)
    assert 'Google 명단·연결 상태' in stage and 'Google 계정으로 로그인' in stage
    expect_action(stage, 'copy-invite', invitation=True, step='수강 연결')
    assert 'course-verification' not in stage
    assert '등록 2명' in stage and STUDENT not in stage
    waiting = students(browser, base, 'listed_waiting')
    assert '검색 결과 2명' in waiting and 'Google 로그인 대기' in waiting and STUDENT not in waiting
    assert ('Classroom 명단 불일치' in waiting) == linked
    if linked:
        assert '1명의 이메일이 Classroom' in stage
    GoogleMembership(state).authenticate(sub='synthetic-0001', email=STUDENT, email_verified=True)
    assert '이용 가능 1명' in panel(browser, base)
    person = StudentRegistration(state).roster_overview(key)[0]
    entry = base + '/students/entry/' + str(person['enrollment_id'])
    assert '검색 결과 1명' in students(browser, base, 'ready')
    policy.update(google_login=linked, classroom=not linked, revision=0, actor='tester', reauthorize=lambda: None)
    stage = panel(browser, base)
    assert '외부 명단 연동이 중지' in stage and 'data-course-invitation' not in stage
    expect_action(stage, base + '/students', step='수강 명단')
    assert 'course-verification' not in stage
    assert '등록 2명' in stage and 'registrations#roster-management' not in stage
    assert ('이용 가능 1명' if linked else '이용 가능 0명') in stage
    assert ('검색 결과 1명' if linked else '검색 결과 0명') in students(browser, base, 'ready')
    assert ('회원 수령 준비됨' if linked else 'Google 로그인 중지') in browser.get(entry).body
    policy.update(google_login=not linked, classroom=linked, revision=1, actor='tester', reauthorize=lambda: None)
    stage = panel(browser, base)
    if linked:
        # With only Classroom enabled, the sole matching ID already requires
        # Google sign-in. Sending a password sign-up link would strand them.
        assert 'data-course-invitation' not in stage and '명단으로 참여할 수 있는 계정이 없습니다' in stage
        assert 'Google 로그인 중지' in browser.get(entry).body
        assert '검색 결과 0명' in students(browser, base, 'ready')
        browser.web.google.roster.append({'id': '11', 'email': 'other2026@gmail.com'})
        google = GoogleMembership(state)
        before = google.overview(key)
        assert browser.post(path + '/sync', synced_at=before['synced_at']).status == 200
        stage = panel(browser, base)
        assert 'data-course-invitation' in stage and '학번과 개인 비밀번호' in stage
        assert 'Google 로그인 중지' in students(browser, base, 'listed_waiting', q='0001')
        assert '회원 가입 필요' in students(browser, base, 'listed_waiting', q='0002')
        google.members.register('0002', 'synthetic local account', course=key)
        assert '발급 대기 1명' in panel(browser, base)
        assert '검색 결과 1명' in students(browser, base, 'issue_needed')
        policy.update(google_login=True, classroom=True, revision=2, actor='tester', reauthorize=lambda: None)
        assert 'course-verification' not in panel(browser, base)
    else:
        assert 'data-course-invitation' in stage and 'Google 계정으로 로그인' in stage
        assert '검색 결과 1명' in students(browser, base, 'ready')


def test_no_matching_classroom_email_does_not_offer_invite(setup):
    browser, state, *_ = setup
    base, _ = create(browser)
    browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=False, default_classroom=True)
    path = base + '/registrations/google'
    assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert apply(browser, path + '-roster', CONTENT.replace(STUDENT.encode(), b'missing2026@gmail.com')).status == 200
    assert browser.open_course(base).status == 303
    stage = panel(browser, base)
    assert '일치하는 이메일이 없습니다' in stage and 'data-course-invitation' not in stage
    assert path in stage and '등록 2명' in stage


def test_external_roster_is_scoped_before_login_and_never_uses_old_local_list(setup, tmp_path):
    browser, state, _, enrollment, _ = setup
    browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True, default_classroom=True)
    base, key = create(browser)
    assert apply(browser, base + '/registrations/roster', b'student_key\n009999\n').status == 200
    enrollment.add_student('come3105', student_key='0002', name='Other section private name', password='654321')
    assert apply(browser, base + '/registrations/google-roster', CONTENT).status == 200
    assert browser.open_course(base).status == 303
    page = students(browser, base, 'listed_waiting')
    assert '검색 결과 2명' in page and 'Google 로그인 대기' in page and '외부 명단 확인 필요' in page
    assert '009999' not in page and 'Other section private name' not in page and STUDENT not in page
    assert '회원 가입 필요' not in page and '본인 확인 코드 발급' not in page
    identities = InstructorIdentityStore(tmp_path / 'assistant.sqlite3')
    identities.initialize()
    password = 'synthetic teaching assistant'
    identities.create('reader', '조교', 'assistant', password)
    identities.set_grant('reader', key, allowed=True)
    browser.web.identities = identities
    auth = 'Basic ' + b64encode(f'reader:{password}'.encode()).decode()
    response = browser.web.request('GET', base + '/students', {}, {}, authorization=auth)
    assert response.status == 200
    assert all(value not in response.body for value in ('<strong>0001</strong>', '<strong>0002</strong>', STUDENT))


def test_google_student_already_linked_elsewhere_needs_login_after_opening(setup):
    browser, state, *_ = setup
    browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True)
    google = GoogleMembership(state)
    first = google.preview_csv('come2201', CONTENT, actor='teacher')
    google.apply_csv('come2201', first['change_id'], actor='teacher')
    identity = {'sub': 'synthetic-student-1', 'email': STUDENT, 'email_verified': True}
    google.authenticate(**identity)
    base, _ = create(browser)
    assert apply(browser, base + '/registrations/google-roster', CONTENT).status == 200
    assert browser.open_course(base).status == 303
    waiting = students(browser, base, 'listed_waiting', q='0001')
    assert 'Google 로그인 대기' in waiting and '수업 선택 필요' not in waiting
    assert '현재 명단 2명 중 0명 이용 가능' in panel(browser, base)
    google.authenticate(**identity)
    assert '현재 명단 2명 중 1명 이용 가능' in panel(browser, base)
    assert '검색 결과 0명' in students(browser, base, 'listed_waiting', q='0001')
    assert '검색 결과 1명' in students(browser, base, 'ready', q='0001')
