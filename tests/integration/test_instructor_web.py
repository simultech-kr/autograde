"""Rendered instructor workflows with real services and synthetic data only."""
import base64
from html.parser import HTMLParser
import io
import re
import zipfile

import pytest

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.course_admin import CourseAdminService, EnrollmentAdminService, initialize_course_admin
from autograde.instructor_web import InstructorWeb
from autograde.platform_service import PlatformAPIError, StudentPlatformService
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


WEB = 'https://grade.example.edu:20010'
AUTH = 'Basic ' + base64.b64encode(b'instructor:synthetic-instructor-token-1234567890').decode()
BASE = '/courses/come2201/instructor'


class Forms(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.forms = []
        self.form = None
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'form':
            self.form = dict(values, fields={})
            self.forms.append(self.form)
        elif tag == 'input' and self.form is not None and values.get('type') == 'hidden':
            self.form['fields'][values['name']] = values['value']

    def handle_endtag(self, tag):
        if tag == 'form':
            self.form = None


class Browser:
    def __init__(self, web):
        self.web = web
        self.cookies = {}
        self.csrf = ''

    def get(self, path):
        response = self.web.request('GET', path, {}, self.cookies, authorization=AUTH)
        if response.headers.get('Set-Cookie'):
            key, value = response.headers['Set-Cookie'].split(';', 1)[0].split('=', 1)
            self.cookies[key] = value
        if isinstance(response.body, str):
            match = re.search('name="csrf" value="([^"]+)"', response.body)
            if match:
                self.csrf = match[1]
        return response

    def post(self, path, **form):
        return self.web.request('POST', path, dict(csrf=self.csrf, **form), self.cookies, WEB, AUTH)

    def open_course(self, base):
        settings = self.get(base + '/settings')
        assert settings.status == 200
        fields, = [item['fields'] for item in Forms(settings.body).forms if item['action'] == base + '/status']
        assert fields['status'] == 'active' and fields['opening_review']
        assert fields.pop('csrf') == self.csrf
        return self.post(base + '/status', **fields, confirm='yes')


@pytest.fixture
def setup(tmp_path):
    paths = AppPaths.from_value(tmp_path / 'data').ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    initialize_assignment_admin(state)
    courses = CourseAdminService(state)
    students = EnrollmentAdminService(state, b'w' * 32)
    assignments = AssignmentAdminService(state, paths, course_status=courses.get_course)
    # Reuse the actual Basic-auth implementation without additional service setup.
    auth_service = object.__new__(StudentPlatformService)
    auth_service._instructor_token = 'synthetic-instructor-token-1234567890'
    web = InstructorWeb(courses, students, assignments, authorize=auth_service._authorize_instructor,
                        secret=b'w' * 32, web_url=WEB)
    browser = Browser(web)
    browser.get('/instructor/admin')  # Obtain CSRF from the actual course registration form.
    return browser, state, courses, students, assignments


@pytest.mark.parametrize('authorization', [None, '', 'Bearer student-token', 'Basic invalid'])
def test_authentication_before_controller_reads(setup, authorization):
    browser, *_ = setup
    with pytest.raises(PlatformAPIError) as error:
        browser.web.request('GET', '/instructor', {}, {}, authorization=authorization)
    assert error.value.status == 401


@pytest.mark.parametrize('origin', [None, 'null', 'https://attacker.example', 'https://grade.example.edu'])
def test_exact_origin_and_cookie_required_before_upload(setup, origin):
    browser, *_ = setup
    with pytest.raises(PlatformAPIError) as error:
        browser.web.authorize_upload(BASE + '/registrations/roster', browser.cookies, origin, AUTH)
    assert error.value.status == 403


def test_signed_cookie_csrf_expiry_tamper_and_no_student_cookie(setup):
    browser, *_ = setup
    headers = browser.get('/instructor').headers
    assert 'Secure' in headers['Set-Cookie'] and 'HttpOnly' in headers['Set-Cookie']
    assert 'SameSite=Strict' in headers['Set-Cookie']
    assert 'Cache-Control' not in headers and 'Referrer-Policy' not in headers  # HTTP-owned protection.
    for cookies, csrf in [({}, browser.csrf), ({'autograde_portal_come2201': 'student'}, browser.csrf),
                          ({'autograde_instructor_web': 'tampered'}, browser.csrf), (browser.cookies, 'wrong')]:
        with pytest.raises(PlatformAPIError) as error:
            browser.web.request('POST', BASE + '/students', {'csrf': csrf}, cookies, WEB, AUTH)
        assert error.value.status == 403


def test_create_dynamic_course_add_student_update_and_status(setup):
    browser, _, courses, students, _ = setup
    response = browser.post('/instructor/courses', code='cse100', name='<script>Course</script>', year='2026', semester='2', section='01', description='Practice')
    assert response.status == 303
    base = response.headers['Location']
    course_key = base.split('/')[2]
    page = browser.get(base)
    assert '&lt;script&gt;Course&lt;/script&gt;' in page.body and '<script>Course</script>' not in page.body
    course = courses.get_course(course_key)
    assert browser.post(base + '/update', name='Changed', code='cse100', year='2026', semester='2', section='01', description='', revision=str(course['revision'])).status == 303
    assert browser.open_course(base).status == 303
    assert f'/app/student?course_key={course_key}' in browser.get(base).body
    added = browser.post(base + '/students', student_key='00123')
    assert added.status == 200 and '추가 대상 학번 <strong>00123</strong>' in added.body
    form = next(f for f in Forms(added.body).forms if f['action'].endswith('/confirm'))
    result = browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes')
    assert result.status == 200 and '추가 1명' in result.body
    assert not students.list_students(course_key)
    listing = browser.get(base + '/students')
    assert '회원 가입 필요' in listing.body and '00123' in listing.body


def test_csv_preview_and_apply_are_separate_and_one_time(setup):
    browser, _, _, students, _ = setup
    response = browser.post(BASE + '/registrations/roster', file=b'student_key\n0001\n')
    assert response.status == 200 and not students.list_students('come2201')
    form = next(f for f in Forms(response.body).forms if f['action'].endswith('/confirm'))
    result = browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes')
    assert result.status == 200 and '추가 1명' in result.body
    assert '0001' in browser.get(BASE + '/students').body
    assert not students.list_students('come2201')
    replay = browser.post(form['action'], change_id=form['fields']['change_id'], confirm='yes')
    assert replay.status in {400, 409} and '명단 반영 완료' not in replay.body


def test_invalid_csv_no_apply_button_and_secret_not_reflected(setup):
    browser, *_ = setup
    data = b'student_key,active,password\n0001,true,123456\n0002,true,123456\n'
    response = browser.post(BASE + '/registrations/roster', file=data)
    assert response.status == 400 and '123456' not in response.body
    assert '/registrations/roster/confirm' not in response.body
    for path in ('/students/import/preview', '/students/import/apply'):
        assert browser.post(BASE + path, file=data).status == 404


def test_student_no_course_password_reset_and_deactivation_confirmation(setup):
    browser, _, _, students, _ = setup
    students.add_student('come2201', student_key='001', password='123456')
    assert browser.post(BASE + '/students/001/reset', password='654321', reason='test', confirm='yes').status == 404
    assert browser.post(BASE + '/students/001/status', active='false', reason='test').status == 400
    assert browser.post(BASE + '/students/001/status', active='false', reason='test', confirm='yes').status == 303
    assert not students.get_student('come2201', '001')['active']


def test_unified_template_validation_publish_real_grader(setup):
    browser, state, _, _, assignments = setup
    created = browser.post(BASE + '/drafts', mode='template', title='C Hello', description='Print Hello', language='c', platform='linux', opens_at='', due_at='', no_deadline='yes', result_policy='immediate')
    assert created.status == 303
    draft_path = created.headers['Location']
    page = browser.get(draft_path)
    assert page.status == 200
    assert '통합 과제·채점 작성' in page.body
    assert '1. 문제·일정' in page.body and '4. 서버 검증' in page.body and '5. 학생 공개' in page.body
    assert '학생에게 과제 공개</button>' not in page.body
    draft_id = draft_path.split('/')[-1]
    assert browser.post(draft_path + '/checks', revision='1').status == 400
    job_response = browser.post(draft_path + '/checks', revision='1', trusted_code='yes')
    assert job_response.status == 303
    assert job_response.headers['Location'] == draft_path
    assert '검증 대기' in browser.get(draft_path).body
    assert assignments.run_one()
    results = browser.get(draft_path)
    assert '검증 통과' in results.body and '<td>10.0</td>' in results.body
    assert '학생에게 과제 공개</button>' in results.body
    published = browser.post(draft_path + '/publish', revision='1', confirm='yes')
    assert published.status == 303
    draft = assignments.get_draft('come2201', draft_id)
    assert state.get_bundle_assignment(draft['published_assignment_id']).ready
    published_page = browser.get(published.headers['Location']).body
    assert '공개 완료' in published_page
    release = BASE + '/assignments/' + draft['published_assignment_id']
    share_url = WEB + '/app/student?course_key=come2201&amp;assignment=' + draft['published_assignment_id']
    for page in (published_page, browser.get(release).body):
        assert page.count('id="student-handoff"') == 1
        assert 'data-handoff-url readonly dir="ltr" value="' + share_url + '"' in page
        assert '<a href="' + share_url + '" target="_blank" rel="noopener noreferrer">' in page
    shortcut = release + '?q=&amp;visibility=all&amp;page=1#student-handoff'
    assert shortcut in browser.get(BASE + '/assignments').body
    hidden = browser.post(BASE + '/assignments/' + draft['published_assignment_id'] + '/hide', confirm='yes')
    assert hidden.status == 303
    assert '현재 숨김 상태입니다' in browser.get(published.headers['Location']).body
    assert share_url not in browser.get(release).body and share_url not in browser.get(draft_path).body
    assert '#student-handoff"' not in browser.get(BASE + '/assignments').body
    assert re.search(r'<span class="[^"]*ui-badge[^"]*"[^>]*>숨김</span>', browser.get(BASE + '/assignments').body)
    archived = browser.post(BASE + '/assignments/' + draft['published_assignment_id'] + '/archive', confirm='yes')
    assert archived.status == 303
    release = state.get_bundle_assignment(draft['published_assignment_id'])
    assert not release.active and not release.ready
    assert re.search(r'<span class="[^"]*ui-badge[^"]*"[^>]*>보관됨</span>', browser.get(BASE + '/assignments').body)


def test_direct_upload_roles_and_case_form_then_stale_revision(setup):
    browser, _, _, _, assignments = setup
    draft = assignments.create_draft('come2201', mode='direct', language='c')
    path = BASE + '/drafts/' + draft['draft_id']
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as archive:
        archive.writestr('main.c', 'int main(void){return 0;}')
    assert browser.post(path + '/uploads/starter', revision='1', file=data.getvalue()).status == 400
    assert browser.post(path + '/uploads/starter', revision='1', file=data.getvalue(), starter_confirm='yes').status == 303
    assert 'main.c' in browser.get(path).body
    saved = browser.post(path, revision='2', tests_present='yes', test_0_title='Test', test_0_input='', test_0_output='hello\n', test_0_weight='10', negative_score='0')
    assert saved.status == 303
    assert assignments.get_draft('come2201', draft['draft_id'])['tests'][0]['output'] == 'hello\n'
    assert browser.post(path, revision='2', title='stale').status == 409


def test_assignment_draft_crud_delete_from_web(setup):
    browser, _, _, _, assignments = setup
    created = browser.post(BASE + '/drafts', mode='template', title='CRUD', description='before', language='c',
        platform='linux', opens_at='', due_at='', no_deadline='yes', result_policy='immediate')
    path = created.headers['Location']
    draft = assignments.get_draft('come2201', path.rsplit('/', 1)[1])
    updated = browser.post(path, revision=str(draft['revision']), title='CRUD updated', description='after',
        language='c', mode='template', platform='linux', opens_at='', due_at='', no_deadline='yes', result_policy='immediate')
    assert updated.status == 303
    draft = assignments.get_draft('come2201', draft['draft_id'])
    page = browser.get(path)
    assert 'CRUD updated' in page.body and '미공개 초안 삭제' in page.body
    assert browser.post(path + '/delete', delete_revision=str(draft['revision'])).status == 400
    deleted = browser.post(path + '/delete', delete_revision=str(draft['revision']), confirm='yes')
    assert deleted.status == 303 and deleted.headers['Location'] == BASE + '/assignments'
    assert browser.get(path).status == 404
    assert 'CRUD updated' not in browser.get(BASE + '/assignments').body


def test_stale_draft_delete_does_not_upgrade_revision(setup):
    browser, _, _, _, assignments = setup
    draft = assignments.create_draft('come2201', title='Keep me')
    path = BASE + '/drafts/' + draft['draft_id']
    assignments.update_draft('come2201', draft['draft_id'], draft['revision'], title='Changed elsewhere')
    response = browser.post(path + '/delete', delete_revision='1', confirm='yes')
    assert response.status == 409
    form = next(item for item in Forms(response.body).forms if item['action'] == path + '/delete')
    assert form['fields']['delete_revision'] == '1'
    assert assignments.get_draft('come2201', draft['draft_id'])['title'] == 'Changed elsewhere'


def test_course_scope_and_unknown_routes(setup):
    browser, _, _, _, assignments = setup
    draft = assignments.create_draft('come3105')
    assert browser.get(BASE + '/drafts/' + draft['draft_id']).status == 404
    own_draft = assignments.create_draft('come2201')
    assert browser.get(BASE + '/drafts/' + own_draft['draft_id'] + '/step/2').status == 404
    assert browser.get('/courses/unknown/instructor').status == 404
    assert browser.get('/instructor/nonexistent').status == 404
    assert browser.web.request('GET', '/courses/come2201/login', {}, {}, authorization=AUTH) is None


def test_schedule_kst_and_explicit_no_deadline(setup):
    browser, _, _, _, assignments = setup
    rejected = browser.post(BASE + '/drafts', title='No deadline?', due_at='')
    assert rejected.status == 400
    result = browser.post(BASE + '/drafts', title='KST', opens_at='2027-01-01T09:00', due_at='2027-01-02T09:00', result_policy='after_deadline')
    draft = assignments.get_draft('come2201', result.headers['Location'].split('/')[-1])
    assert draft['opens_at'].startswith('2027-01-01T00:00')
    assert draft['result_policy'] == 'after_deadline'


def test_arbitrary_legacy_student_key_uses_safe_enrollment_route(setup):
    browser, _, _, students, _ = setup
    student = students.add_student('come2201', student_key='학번/001', password='123456')
    path = BASE + '/students/entry/' + str(student['enrollment_id'])
    assert path in browser.get(BASE + '/students').body
    assert '학번/001' in browser.get(path).body
    assert browser.post(path + '/reset', password='654321', reason='test', confirm='yes').status == 404
    assert browser.get('/courses/come3105/instructor/students/entry/' + str(student['enrollment_id'])).status == 404


def test_archive_views_do_not_offer_unavailable_edits_or_dangerous_reset(setup):
    browser, _, courses, students, _ = setup
    students.add_student('come2201', student_key='001', password='123456')
    guide = browser.get(BASE + '/students/reset-guide')
    assert '현재 웹에서는 실행할 수 없으며' in guide.body
    assert not [form for form in Forms(guide.body).forms if form.get('method') == 'post']
    courses.set_status('come2201', 'archived')
    assert '학생 등록</button>' not in browser.get(BASE + '/students').body
    assert '비밀번호 초기화</button>' not in browser.get(BASE + '/students/001').body
    assert '수업 정보 저장</button>' not in browser.get(BASE).body


def test_template_file_preview_precedes_server_execution(setup):
    browser, _, _, _, assignments = setup
    draft = assignments.create_draft('come2201', mode='template', language='cpp', platform='windows')
    response = browser.get(BASE + '/drafts/' + draft['draft_id'])
    assert '템플릿 파일 미리보기' in response.body
    assert 'main.cpp' in response.body and 'README.md' in response.body and 'CMakeLists.txt' in response.body
    assert not draft['latest_check']


def test_assignment_template_actions_are_visible_and_save_direct_starter(setup):
    browser, _, _, _, assignments = setup
    create = browser.get(BASE + '/assignments/new')
    for suffix in ('c/linux.zip', 'cpp/linux.zip', 'c/windows.zip', 'cpp/windows.zip'):
        assert BASE + '/assignment-templates/' + suffix in create.body

    draft = assignments.create_draft('come2201', mode='direct', language='c', description='직접 문제', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    page = browser.get(path)
    assert path + '/starter-template.zip' in page.body
    assert '기본 템플릿을 서버에 저장' in page.body
    rejected = browser.post(path + '/starter-template', revision='1')
    assert rejected.status == 400
    saved = browser.post(path + '/starter-template', revision='1', template_confirm='yes')
    assert saved.status == 303
    current = assignments.get_draft('come2201', draft['draft_id'])
    assert current['revision'] == 2
    assert next(item for item in current['uploads'] if item['role'] == 'starter')['files'] == ['README.md', 'main.c']


def test_integrated_assignment_and_grading_editor(setup):
    browser, _, _, _, assignments = setup
    create = browser.get(BASE + '/assignments/new')
    assert '채점 기본 템플릿' in create.body
    assert BASE + '/grading-templates/cpp/windows.zip' in create.body
    draft = assignments.create_draft('come2201', mode='direct', language='cpp', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    page = browser.get(path)
    assert '통합 과제·채점 작성' in page.body
    assert '1. 문제·일정' in page.body
    assert '2. 학생 배포 자료' in page.body
    assert '3. 교수자 채점 자료' in page.body
    assert path + '/grading-template.zip' in page.body
    assert '채점 템플릿 한 번에 저장' in page.body
    assert '표준 입출력 테스트' in page.body
    assert '현재 저장 버전 검증 시작' in page.body


def test_name_edit_explicit_global_warning_and_concurrency(setup):
    browser, _, _, students, _ = setup
    student = students.add_student('come2201', student_key='001', name='Before', password='123456')
    students.add_student('come3105', student_key='001', name='Before', password='654321')
    path = BASE + '/students/entry/' + str(student['enrollment_id'])
    assert '다른 수업의 학생 이름에도 반영' in browser.get(path).body
    assert browser.post(path + '/name', name='After', expected_name='Before', reason='correct', confirm='yes').status == 303
    assert students.get_student('come3105', '001')['name'] == 'After'
    assert browser.post(path + '/name', name='Stale', expected_name='Before', reason='wrong', confirm='yes').status == 409


def test_create_form_replay_uses_durable_key_without_duplicate_draft(setup):
    browser, _, _, _, assignments = setup
    page = browser.get(BASE + '/assignments/new')
    fields = next(form['fields'] for form in Forms(page.body).forms if form['action'] == BASE + '/drafts')
    key = fields['creation_key']
    first = browser.post(BASE + '/drafts', creation_key=key, title='First')
    second = browser.post(BASE + '/drafts', creation_key=key, title='First')
    assert first.status == second.status == 303
    assert first.headers['Location'] == second.headers['Location']
    assert len(assignments.list_drafts('come2201')) == 1
    assert browser.post(BASE + '/drafts', creation_key=key, title='Different').status == 409
