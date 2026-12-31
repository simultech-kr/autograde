"""First-course onboarding must not give students early access."""
from base64 import b64encode
from urllib.parse import urlencode

import pytest

from autograde.google_membership import GoogleMembership
from autograde.institution_plugins import InstitutionPlugins
from autograde.instructor_identity import InstructorIdentityStore
from autograde.student_registration import StudentRegistration
from test_google_classroom_web import Classroom, CONTENT, STUDENT
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import AUTH, Forms, setup


def create(browser):
    response = browser.post('/instructor/courses', code='python', name='Python 입문',
                            year='2026', semester='2', section='01', description='')
    assert response.status == 303
    base = response.headers['Location']
    return base, base.split('/')[2]


def confirm_form(page):
    return next(item for item in Forms(page).forms if item['action'].endswith('/confirm'))


def test_upload_before_opening_first_class_then_activate(http_setup):
    server, browser, state, courses, students, _ = http_setup
    base, key = create(browser)
    enrollment = StudentRegistration(state)
    assert courses.get_course(key)['status'] == 'preparation'
    assert enrollment.eligibility(key) == []
    for path in ('/students', '/registrations'):
        status, headers, response = download(server, base + path, browser=browser)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        page = response.decode()
        assert '/settings#course-status' in page
        assert '본인 확인 코드 발급' not in page and '/registrations/code' not in page
        assert '#identity-code' not in page and '수령 준비 완료' not in page
    assert '/registrations/template.csv' in page and '텍스트 형식' in page
    assert 'id="course-status"' in browser.get(base + '/settings').body
    assert download(server, base + '/registrations/template.csv', browser=browser)[2].startswith(b'student_key')
    csv = '학번,이름\n00123,개인정보\n00456,임시 학생\n00456,임시 학생\n'.encode('utf-8-sig')
    mime, payload = multipart([('csrf', browser.csrf), ('mode', 'add'), ('file', csv)])
    status, _, result = send(server, base + '/registrations/roster', payload, mime, browser=browser)
    review = result.decode()
    assert status == 200 and '명단만 저장' in review and '00123' in review and '개인정보' not in review
    assert '파일 내 중복</dt><dd>1건' in review and not enrollment.eligibility(key)
    form = confirm_form(review)
    status, _, result = send(server, form['action'], urlencode(dict(form['fields'], confirm='yes')),
                             'application/x-www-form-urlencoded', browser=browser)
    assert status == 200 and '추가 2명' in result.decode() and '/settings#course-status' in result.decode()
    assert enrollment.eligibility(key) == ['00123', '00456']
    assert students.list_students(key) == []
    roster = browser.get(base + '/students').body
    assert '수강 명단에 등록한 학번 2명' in roster and '00123' in roster and '00456' in roster
    assert '회원 가입 필요' not in roster and '개인정보' not in roster
    denied = browser.post(base + '/registrations/code', student_key='00123', purpose='activate',
                          confirm='yes', reason='시험용 계정')
    assert denied.status == 409 and '수업 운영을 시작한 후' in denied.body and '한 번만 표시되는 코드' not in denied.body
    assert browser.open_course(base).status == 303
    assert '회원 가입 필요' in browser.get(base + '/students').body
    assert '/registrations/code' in browser.get(base + '/registrations').body
    assert students.list_students(key) == []


def test_single_registration_search_and_paging_during_preparation(setup):
    browser, state, _, students, _ = setup
    base, key = create(browser)
    store = StudentRegistration(state)
    review = browser.post(base + '/students', student_key='00001')
    assert review.status == 200 and '추가 대상 학번 <strong>00001</strong>' in review.body
    form = confirm_form(review.body)
    assert browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes').status == 200
    assert store.eligibility(key) == ['00001'] and not students.list_students(key)
    store.upload_eligibility(key, ('student_key\n' + '\n'.join(f'2026{i:04}' for i in range(51))).encode())
    def page(**values):
        return browser.web.request('GET', base + '/students', values, browser.cookies, authorization=AUTH)
    first = page(q='2026')
    assert '51명 · 1페이지' in first.body and '다음 페이지' in first.body
    assert '20260000' in first.body and '20260050' not in first.body and '00001</li>' not in first.body
    second = page(q='2026', page='2')
    assert '20260050' in second.body and '20260000' not in second.body and '이전 페이지' in second.body
    assert '<script>alert()' not in page(q='<script>alert()').body


def test_id_only_invitation_checks_account_method_before_and_after_external_login(setup):
    browser, state, _, students, _ = setup
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True, default_classroom=False)
    google = GoogleMembership(state)
    previous = google.preview_csv('come2201', CONTENT, actor='teacher')
    google.apply_csv('come2201', previous['change_id'], actor='teacher')
    base, key = create(browser)

    def panel():
        return browser.get(base).body.split('data-testid="course-start">')[1].split('</section>')[0]

    def filtered(status='account_method'):
        response = browser.web.request('GET', base + '/students', {'status': status},
                                       browser.cookies, authorization=AUTH)
        assert response.status == 200
        return response.body

    review = browser.post(base + '/registrations/roster', file=b'student_key\n0001\n')
    assert '계정 방식 확인 필요 1명' in review.body and STUDENT not in review.body
    form = confirm_form(review.body)
    assert browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes').status == 200
    assert '0001 · 계정 방식 확인 필요' in filtered()
    assert f'href="{base}/students?status=account_method"' in panel()
    assert browser.open_course(base).status == 303

    for signed_in in (False, True):
        if signed_in:
            google.authenticate(sub='private-binding', email=STUDENT, email_verified=True)
        start, page = panel(), filtered()
        assert '계정 방식 확인 필요 1명' in start and 'data-course-invitation' not in start
        assert '검색 결과 1명' in page and '<strong>0001</strong>' in page
        assert '기관 관리자와 로그인 방식 확인' in page and '회원 가입 필요' not in page
        assert '검색 결과 0명' in filtered('no_account') and '검색 결과 0명' in filtered('roster_missing')
        assert 'student_key=0001#identity-code' not in page
        assert all(private not in page + start for private in (STUDENT, 'private-binding', 'other2026@gmail.com'))
        blocked = browser.post(base + '/registrations/code', student_key='0001', purpose='activate',
                               reason='합성 데이터 확인', confirm='yes')
        assert blocked.status in (400, 409) and '계정 방식 확인' in blocked.body
        assert '한 번만 표시되는 코드' not in blocked.body
        with state._connection() as db:
            assert not db.execute('SELECT 1 FROM student_membership_tokens WHERE course_key=?', (key,)).fetchone()
        assert not students.list_students(key)

    # An unrelated, unreserved ID can still receive the ordinary course link.
    google.members.upload_eligibility(key, b'student_key\n00123\n')
    assert 'data-course-invitation' in panel() and '계정 방식 확인 필요 1명' in panel()
    assert '00123' not in filtered() and '00123' in filtered('no_account')


def test_read_only_preparation_cannot_offer_registration_or_activation(setup, tmp_path):
    browser, *_ = setup
    base, key = create(browser)
    identities = InstructorIdentityStore(tmp_path / 'identities.sqlite3')
    identities.initialize()
    password = 'synthetic read only password'
    identities.create('reader', 'reader', 'assistant', password)
    identities.set_grant('reader', key, allowed=True)
    browser.web.identities = identities
    auth = 'Basic ' + b64encode(f'reader:{password}'.encode()).decode()
    for path in ('/students', '/registrations'):
        response = browser.web.request('GET', base + path, {}, {}, authorization=auth)
        assert response.status == 200
        for control in ('/settings#course-status', '/registrations/code', '/registrations/roster', '학번 추가 미리보기'):
            assert control not in response.body


@pytest.mark.parametrize('change', ['open', 'change_section'])
def test_google_csv_preview_expires_when_prepared_course_changes(setup, change):
    browser, state, courses, students, _ = setup
    browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True)
    # A known Google identity would be enrolled immediately on an active course.
    google = GoogleMembership(state)
    previous = google.preview_csv('come2201', CONTENT, actor='teacher')
    google.apply_csv('come2201', previous['change_id'], actor='teacher')
    google.authenticate(sub='synthetic-0001', email=STUDENT, email_verified=True)
    base, key = create(browser)
    path = base + '/registrations/google-roster'
    form = confirm_form(browser.post(path, file=CONTENT).body)
    if change == 'open':
        assert browser.open_course(base).status == 303
    else:
        courses.update_course(key, section='02')

    rejected = browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes')
    assert rejected.status == 409 and '파일을 다시 검토하세요' in rejected.body
    assert google.overview(key)['total'] == 0 and not students.list_students(key)
    assert not google.members.requests(key)

    fresh = confirm_form(browser.post(path, file=CONTENT).body)
    assert browser.post(fresh['action'], change_id=fresh['fields']['change_id'], confirm='yes').status == 200
    assert google.overview(key)['total'] == 2
    assert len(students.list_students(key)) == (1 if change == 'open' else 0)


@pytest.mark.parametrize('login,classroom', [(False, True), (True, False), (True, True)])
def test_protected_google_preparation_never_shows_local_form(setup, login, classroom):
    browser, state, _, students, _ = setup
    base, key = create(browser)
    browser.web.google = Classroom()
    policy = browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=login,
                                                      default_classroom=classroom)
    path = base + '/registrations/google'
    if classroom:
        assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    preview = browser.post(path + '-roster', file=CONTENT)
    form = confirm_form(preview.body)
    assert browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes').status == 200
    assert students.list_students(key) == []
    for endpoint in ('/students', '/registrations', '/registrations/google'):
        response = browser.get(base + endpoint)
        assert response.status == 200 and '/settings#course-status' in response.body
        assert '#identity-code' not in response.body and '/registrations/code' not in response.body
        assert '학번 추가 미리보기' not in response.body and '/registrations/roster' not in response.body
    assert '학번·이메일 명단 2명' in browser.get(base + '/students').body
    assert browser.post(base + '/students', student_key='00333').status == 409
    policy.update(google_login=False, classroom=False, revision=0, actor='tester', reauthorize=lambda: None)
    frozen = browser.get(base + '/students').body
    assert '기관에서 외부 명단 연결을 중지' in frozen and '/registrations/google' not in frozen
    assert browser.post(base + '/registrations/roster', file=b'student_key\n00333\n').status == 409
