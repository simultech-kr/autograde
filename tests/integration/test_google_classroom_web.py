"""Instructor controls run against SQLite and synthetic, session-bound Google data."""
from urllib.parse import parse_qs, urlsplit

import pytest

from autograde.google_membership import GoogleMembership
from autograde.platform_service import PlatformAPIError, PlatformResponse
from test_instructor_personal_auth import basic, get, personal, post, PASSWORD
from test_instructor_rubric import catalog_setup
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import AUTH, BASE, Forms, WEB, setup

HUB = '/instructor/google'
GOOGLE = BASE + '/registrations/google'
CSV = GOOGLE + '-roster'
STUDENT = 'student2026@gmail.com'
CONTENT = f'student_key,email\n0001,{STUDENT}\n0002,other2026@gmail.com\n'.encode()
FIELDS = dict(classroom_id='100', name='운영체제', code='os2026', year='2026', semester='2',
              section='01', description='첫 분반')


class Classroom:
    def __init__(self):
        self.active = [dict(id='100', name='<script>운영체제</script>', section='01'),
                       dict(id='200', name='프로그래밍', section='02')]
        self.roster = [dict(id='10', email=STUDENT)]
        self.reads = []
        self.connected = True

    def connect(self, session):
        assert session['sid']
        return PlatformResponse(303, None, {'Location': 'https://accounts.example.invalid/test'})

    def classroom_connection(self, session):
        assert session['sid']
        return dict(expires=1_800_000_000, reference="synthetic") if self.connected else None

    def courses(self, session):
        assert session['sid']
        return self.active if self.connected else None

    def classroom(self, session, course_id):
        if not self.connected:
            raise ValueError('Google 계정을 다시 연결하세요.')
        item = next((c for c in self.courses(session) if c['id'] == course_id), None)
        if not item:
            raise ValueError('담당 수업을 다시 선택하세요.')
        self.reads.append(course_id)
        return item, self.roster


def inputs(response, action):
    return next(f['fields'] for f in Forms(response.body).forms if f['action'] == action)


def test_missing_configuration_session_and_csrf(setup):
    browser, *_ = setup
    assert HUB not in browser.get('/instructor').body
    assert GOOGLE not in browser.get(BASE + '/registrations').body
    for path in (HUB, GOOGLE):
        response = browser.get(path)
        assert response.status == 503 and '설정되지 않았습니다' in response.body
    provider = browser.web.google = Classroom()
    provider.connected = False
    assert HUB in browser.get('/instructor').body
    assert GOOGLE in browser.get(BASE + '/students').body
    assert GOOGLE in browser.get(BASE + '/registrations').body
    assert HUB + '/connect' in browser.get(HUB).body
    assert browser.post(HUB + '/connect').status == 303
    for path in [HUB + '/connect', GOOGLE + '/link', CSV]:
        with pytest.raises(PlatformAPIError) as denied:
            browser.web.request('POST', path, {'csrf': 'wrong'}, browser.cookies, WEB, AUTH)
        assert denied.value.status == 403
    response = browser.post(GOOGLE + '/link', classroom_id='100', confirm='yes')
    assert response.status == 400 and '다시 연결' in response.body and not provider.reads


def test_import_requires_teacher_course_and_explicit_second_step(setup):
    browser, state, courses, *_ = setup
    provider = browser.web.google = Classroom()
    assert browser.post(HUB + '/import', **{**FIELDS, 'classroom_id': '999'}).status == 400
    assert len(courses.list_courses()) == 2
    selected = browser.web.request('GET', HUB, {'classroom_id': '100'}, browser.cookies, authorization=AUTH)
    assert HUB + '/import' in selected.body and GOOGLE + '?classroom_id=100' in selected.body
    assert '&lt;script&gt;운영체제' in selected.body and '<script>운영체제' not in selected.body
    response = browser.post(HUB + '/import', **FIELDS)
    assert response.status == 303
    location = urlsplit(response.headers['Location'])
    key = location.path.split('/')[2]
    assert location.path == GOOGLE.replace('come2201', key)
    assert parse_qs(location.query) == {'classroom_id': ['100']}
    assert courses.get_course(key)['status'] == 'preparation'
    page = browser.web.request('GET', location.path, {'classroom_id': '100'}, browser.cookies, authorization=AUTH)
    assert page.status == 200 and '두 수업이 같은 분반' in page.body
    assert not provider.reads
    link = location.path + '/link'
    assert browser.post(link, classroom_id='100').status == 400
    assert browser.post(link, classroom_id='100', confirm='yes').status == 200
    assert provider.reads == ['100']
    assert GoogleMembership(state).overview(key)['classroom_id'] == '100'
    assert GoogleMembership(state).overview('come2201')['classroom_id'] == ''
    repeated = browser.post(HUB + '/import', **{**FIELDS, 'section': '02'})
    assert repeated.status == 409 and location.path in repeated.body
    assert len(courses.list_courses()) == 3


def test_preview_confirm_replay_course_isolation_and_no_teacher_grant_needed_for_csv(setup):
    browser, state, *_ = setup
    provider = browser.web.google = Classroom()
    provider.connected = False
    assert browser.get(GOOGLE + '/template.csv').body.startswith('student_key,email\n')
    invalid = browser.post(CSV, file=b'student_key,email,password\n0001,a,badsecret\n')
    assert invalid.status == 400 and 'badsecret' not in invalid.body
    page = browser.post(CSV, file=CONTENT)
    assert page.status == 200 and STUDENT in page.body
    store = GoogleMembership(state)
    assert store.overview('come2201')['total'] == 0
    confirm = CSV + '/confirm'
    change = inputs(page, confirm)['change_id']
    assert browser.post(confirm, change_id=change).status == 400
    assert browser.post(confirm.replace('come2201', 'come3105'), change_id=change, confirm='yes').status == 409
    applied = browser.post(confirm, change_id=change, confirm='yes')
    assert applied.status == 200 and 'Google 로그인 대기' in applied.body
    assert store.overview('come2201')['total'] == 2 and not store.overview('come3105')['total']
    assert browser.post(confirm, change_id=change, confirm='yes').status == 409
    assert '학번 추가 미리보기' not in browser.get(BASE + '/students').body
    assert BASE + '/registrations/roster' not in browser.get(BASE + '/registrations').body
    assert browser.post(BASE + '/registrations/roster', file=b'student_key\n1234\n').status == 409
    assert browser.post(BASE + '/students', student_key='1234').status == 409
    assert not provider.reads


@pytest.mark.parametrize('preparing', [False, True])
def test_csv_review_identifies_the_section_and_warns_before_granting_without_classroom(setup, preparing):
    browser, state, *_ = setup
    provider = browser.web.google = Classroom()
    base = BASE
    if preparing:
        fields = {key: value for key, value in FIELDS.items() if key != 'classroom_id'}
        response = browser.post('/instructor/courses', **dict(fields, name='<b>자료구조</b>'))
        base = response.headers['Location']
    path = base + '/registrations/google'
    entry = browser.get(base + '/registrations').body.split('id="roster-management"', 1)[1]
    assert entry.index('CSV 반영 전에 분반을 먼저 연결하세요') < entry.index('학생 명단 CSV')
    assert path in entry
    review = browser.post(path + '-roster', file=CONTENT)
    assert review.status == 200
    assert '대상 분반' in review.body and 'Classroom 미연결' in review.body
    assert 'CSV만으로 수강이 승인될 수 있습니다' in review.body
    assert '나중에 Classroom을 연결해도 이미 승인된 권한은 유지됩니다' in review.body
    assert '활성화 코드 없이' in review.body
    if preparing:
        assert '&lt;b&gt;자료구조&lt;/b&gt;' in review.body and '<b>자료구조</b>' not in review.body
        assert '이대로 수업 운영을 시작하면' in review.body and '지금 반영하면' not in review.body
    else:
        assert '지금 반영하면' in review.body
    assert not provider.reads
    # The teacher follows the warning. The stale CSV-only review must no longer work.
    confirm = path + '-roster/confirm'
    change = inputs(review, confirm)['change_id']
    assert browser.post(path + '/link', classroom_id='100', confirm='yes').status == 200
    assert browser.post(confirm, change_id=change, confirm='yes').status == 409
    assert GoogleMembership(state).overview(base.split('/')[2])['total'] == 0


def test_link_and_sync_ignore_forged_teacher_class_and_preserve_last_complete_roster(setup):
    browser, state, *_ = setup
    provider = browser.web.google = Classroom()
    link = GOOGLE + '/link'
    assert browser.post(link, classroom_id='999', confirm='yes').status == 400
    assert not provider.reads
    assert browser.post(link, classroom_id='100', confirm='yes').status == 200
    assert browser.post(link, classroom_id='200', confirm='yes').status == 409
    change = inputs(browser.post(CSV, file=CONTENT), CSV + '/confirm')['change_id']
    response = browser.post(CSV + '/confirm', change_id=change, confirm='yes')
    assert 'Classroom 수강 명단과 불일치' in response.body
    sync = GOOGLE + '/sync'
    before = inputs(browser.get(GOOGLE), sync)['synced_at']
    assert browser.post(sync, classroom_id='200', synced_at=before).status == 400
    provider.roster.append(dict(id='20'))
    assert browser.post(sync, synced_at=before).status == 400
    assert GoogleMembership(state).overview('come2201')['classroom_count'] == 1
    provider.roster[1]['email'] = 'other2026@gmail.com'
    response = browser.post(sync, synced_at=before)
    assert response.status == 200 and 'Classroom 수강 명단과 불일치' not in response.body
    assert GoogleMembership(state).overview('come2201')['classroom_count'] == 2
    assert browser.post(sync, synced_at=before).status == 409
    provider.active.clear()
    current = inputs(browser.get(GOOGLE), sync)['synced_at']
    assert browser.post(sync, synced_at=current).status == 400


def test_removed_classroom_student_shows_retained_enrollment(setup):
    browser, state, *_ = setup
    provider = browser.web.google = Classroom()
    browser.post(GOOGLE + '/link', classroom_id='100', confirm='yes')
    change = inputs(browser.post(CSV, file=CONTENT), CSV + '/confirm')['change_id']
    browser.post(CSV + '/confirm', change_id=change, confirm='yes')
    GoogleMembership(state).authenticate(sub='sub-student', email=STUDENT, email_verified=True)
    sync = GOOGLE + '/sync'
    before = inputs(browser.get(GOOGLE), sync)['synced_at']
    provider.roster.clear()
    response = browser.post(sync, synced_at=before)
    assert response.status == 200 and 'Classroom 수강 명단과 불일치 · 기존 수강 유지' in response.body
    assert '기존 수강 유지' in browser.get(GOOGLE).body


def test_scoped_teacher_can_link_only_assigned_courses_and_readers_cannot_import(personal):
    web, identities, _ = personal
    provider = web.google = Classroom()
    hub, cookies = get(web, HUB)
    assert 'come3105' not in hub.body and HUB + '/import' not in hub.body
    page, cookies = get(web, GOOGLE)
    assert get(web, GOOGLE.replace('come2201', 'come3105'))[0].status == 404
    assert post(web, HUB + '/import', page, cookies, **FIELDS).status == 403
    assert post(web, GOOGLE + '/link', page, cookies, classroom_id='100', confirm='yes').status == 200
    identities.create('reader', 'Reader', 'assistant', PASSWORD)
    identities.set_grant('reader', 'come2201', allowed=True)
    assert get(web, GOOGLE, auth=basic('reader'))[0].status == 403
    assert get(web, HUB, auth=basic('reader'))[0].status == 403
    with pytest.raises(PlatformAPIError) as denied:
        post(web, GOOGLE + '/link', page, cookies, auth=basic('reader'), classroom_id='200', confirm='yes')
    assert denied.value.status == 403 and provider.reads == ['100']


def test_grant_revoked_while_classroom_roster_is_loading_prevents_commit(personal):
    web, identities, _ = personal

    class Revoked(Classroom):
        def classroom(self, session, course_id):
            result = super().classroom(session, course_id)
            identities.set_grant('teacher', 'come2201', allowed=False)
            return result

    web.google = Revoked()
    page, cookies = get(web, GOOGLE)
    result = post(web, GOOGLE + '/link', page, cookies, classroom_id='100', confirm='yes')
    assert result.status in {403, 404}
    assert not GoogleMembership(web.students.state).uses_google('come2201')


def test_http_routes_multipart_and_query_whitelist(http_setup):
    server, browser, *_ = http_setup
    browser.web.google = Classroom()
    for path in (HUB + '?classroom_id=100', GOOGLE + '?classroom_id=100', GOOGLE + '?page=1'):
        status, headers, html = download(server, path, browser=browser)
        assert status == 200, html
        assert headers['Cache-Control'] == 'no-store'
        if path.startswith(HUB):
            assert "form-action 'self' https://accounts.google.com" in headers['Content-Security-Policy']
    mime, payload = multipart([('csrf', browser.csrf), ('file', CONTENT)])
    status, headers, html = send(server, CSV, payload, mime, browser=browser)
    assert status == 200 and (CSV + '/confirm').encode() in html
    assert headers['Cache-Control'] == 'no-store'
    assert send(server, CSV, payload, mime, browser=browser, origin='https://example.invalid')[0] == 403


@pytest.mark.parametrize('student_login,classroom', [(False, False), (True, False), (False, True), (True, True)])
def test_only_selected_plugin_menus_and_routes_are_enabled(setup, student_login, classroom):
    from autograde.institution_plugins import InstitutionPlugins
    browser, state, *_ = setup
    provider = browser.web.google = Classroom()
    browser.web.plugins = InstitutionPlugins(state, configured=True,
        default_login=student_login, default_classroom=classroom)
    assert (HUB in browser.get('/instructor').body) == classroom
    assert (GOOGLE in browser.get(BASE + '/students').body) == (student_login or classroom)
    entry = browser.get(BASE + '/registrations').body
    assert (GOOGLE in entry) == (student_login or classroom)
    if classroom and not student_login:
        assert '먼저 Classroom 수업을 연결한 뒤 학번·이메일 CSV' in entry
        assert '활성화 코드는 필요 없습니다' not in entry
    assert browser.get(HUB).status == (200 if classroom else 403)
    assert browser.post(HUB + '/connect').status == (303 if classroom else 403)
    assert browser.post(HUB + '/import', **FIELDS).status == (303 if classroom else 403)
    before = browser.get(GOOGLE)
    assert before.status == (200 if student_login or classroom else 403)
    assert ('분반 전체 CSV' in before.body) == student_login
    if not classroom:
        assert 'Classroom 수업 연결' not in before.body and HUB + '/connect' not in before.body
        assert browser.post(GOOGLE + '/link', classroom_id='100', confirm='yes').status == 403
        assert browser.post(GOOGLE + '/sync', synced_at='not-current').status == 403
        assert not provider.reads
    if not student_login and not classroom:
        assert browser.post(CSV, file=CONTENT).status == 403
        return
    if classroom:
        if not student_login:
            assert browser.post(CSV, file=CONTENT).status == 403
        assert browser.post(GOOGLE + '/link', classroom_id='100', confirm='yes').status == 200
        assert '분반 전체 CSV' in browser.get(GOOGLE).body
    preview = browser.post(CSV, file=CONTENT)
    assert preview.status == 200
    assert 'Classroom 미연결' not in preview.body
    assert ('활성화 코드 없이' in preview.body) == student_login
    assert ('활성화 코드를 개별 전달' in preview.body) == (not student_login)
    if classroom:
        assert 'CSV와 마지막으로 동기화한 Classroom 명단' in preview.body
        assert '&lt;script&gt;운영체제' in preview.body and '<script>운영체제' not in preview.body
    else:
        assert 'Classroom 명단' not in preview.body
    change = inputs(preview, CSV + '/confirm')['change_id']
    response = browser.post(CSV + '/confirm', change_id=change, confirm='yes')
    assert response.status == 200, response.body
    assert ('Google 로그인 대기' in response.body) == student_login
    managed = browser.get(BASE + '/registrations').body
    assert ('CSV와 마지막으로 동기화한 Classroom 명단' in managed) == classroom
    assert ('활성화 코드 없이' in managed) == student_login
    assert ('활성화 코드를 개별 전달' in managed) == (not student_login)
    assert provider.reads == (['100'] if classroom else [])
    if classroom and not student_login:
        assert '포털 회원 가입 대기' in response.body and '본인 확인 코드 발급' in browser.get(GOOGLE).body
        assert '일회용 코드 없이' not in browser.get(BASE + '/registrations').body


def test_disabled_linked_classroom_freezes_enrollment_and_prevents_replay(setup):
    from autograde.institution_plugins import InstitutionPlugins
    browser, state, *_ = setup
    browser.web.google = Classroom()
    policy = browser.web.plugins = InstitutionPlugins(state, configured=True, default_login=True, default_classroom=True)
    assert browser.post(GOOGLE + '/link', classroom_id='100', confirm='yes').status == 200
    preview = browser.post(CSV, file=CONTENT)
    change = inputs(preview, CSV + '/confirm')['change_id']
    policy.update(google_login=True, classroom=False, revision=0, actor='demo', reauthorize=lambda: None)
    body = browser.get(GOOGLE).body
    assert '꺼져 있습니다' in body and '/sync' not in body and CSV not in body
    managed = browser.get(BASE + '/registrations').body
    assert 'Classroom 연동이 꺼져 있습니다' in managed and '자동으로 연결됩니다' not in managed
    assert browser.post(CSV + '/confirm', change_id=change, confirm='yes').status == 403
    policy.update(google_login=False, classroom=False, revision=1, actor='demo', reauthorize=lambda: None)
    assert browser.post(BASE + '/registrations/roster', file=b'student_key\n0001\n').status == 409
    assert browser.post(BASE + '/students', student_key='0001').status == 409
    assert GOOGLE not in browser.get(BASE + '/students').body
    assert GOOGLE not in browser.get(BASE + '/registrations').body
    assert browser.get(GOOGLE).status == 403
    assert GoogleMembership(state).overview('come2201')['total'] == 0
