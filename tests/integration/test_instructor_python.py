"""Instructor Python authoring over the real course, CSRF and ZIP boundaries."""
from html import unescape
import io
import json
import shutil
from urllib.parse import urlencode
import zipfile

import pytest

from autograde import python_workshop
from autograde.assignment_admin import AssignmentAdminService, RunnerImageAvailabilityChecker
from test_course_portal import cookie, request as http_request
from test_instructor_browser_auth import browser_http, login
from test_instructor_draft_save import recovery, save
from test_instructor_ux import Fields
from test_instructor_upload_http import download, http_setup, multipart, send
from test_instructor_web import BASE, WEB, Forms, setup


@pytest.fixture
def isolated(http_setup, monkeypatch):
    server, browser, state, courses, _, local = http_setup
    # Simulate an installed image. Authoring must not run the submitted code.
    monkeypatch.setattr(RunnerImageAvailabilityChecker, 'check', lambda self, image: None)
    browser.web.assignments = AssignmentAdminService(
        state, local.paths, course_status=courses.get_course, grading_runtime='docker',
        runner_image='registry.example.edu/autograde/fixed-stdio@sha256:' + 'a' * 64)
    return server, browser, browser.web.assignments


def unzip(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {path: archive.read(path) for path in archive.namelist()}


def set_languages(browser, selected):
    previous = browser.web.assignments
    browser.web.assignments = AssignmentAdminService(
        previous.state, previous.paths, course_status=previous.course_status,
        grading_runtime=previous.grading_runtime, runner_image=previous.runner_image, languages=selected)
    return browser.web.assignments


def test_practice_examples_need_individual_consent_and_survive_draft_recovery(isolated):
    server, browser, service = isolated
    draft = service.create_draft('come2201', language='python', mode='direct', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    page = browser.get(path).body
    assert '제출 전 연습 예제 0개' in page and 'data-practice-guide' in page
    assert 'checked' not in Fields(page).inputs['test_0_practice']
    form = dict(tests_present='yes', negative_score='0',
                test_0_title='경계 <31>', test_0_weight='10', test_0_input='\r\n31\r\n', test_0_output='500\n',
                test_0_public='yes', test_0_practice='yes', test_0_hint='hint-only',
                test_1_title='not-for-practice', test_1_public='yes', test_1_weight='10',
                test_2_title='private-title', test_2_input='private-input', test_2_weight='10',
                test_3_title='빈 값', test_3_public='yes', test_3_practice='yes', test_3_weight='10')
    token = 'b' * 32
    status, _, raw = save(server, browser, path, revision='1', save_request=token, **form)
    assert status == 200
    receipt = json.loads(raw)
    stored = service.get_draft('come2201', draft['draft_id'])
    tests = stored['tests']
    assert tests[0]['input'] == '\n31\n' and tests[0]['output'] == '500\n'
    assert tests[3]['input'] == tests[3]['output'] == ''
    assert [i for i, test in enumerate(tests) if 'practice' in test] == [0, 3]
    assert receipt['values']['test_0_practice'] is True
    assert receipt['values']['test_1_practice'] is False
    preview = receipt['practice_preview']
    assert '제출 전 연습 예제 2개' in preview['summary'] and 'README와 IDE' in preview['summary']
    assert '경계 <31>' in preview['text'] and '500\n' in preview['text'] and '비어 있음' in preview['text']
    assert all(word not in preview['text'] for word in ('private', 'hint-only', 'not-for-practice'))
    status, _, raw = recovery(server, browser, path, 1, token, 'tests')
    assert status == 200 and json.loads(raw)['receipt']['practice_preview'] == preview
    page = browser.get(path).body
    assert 'checked' in Fields(page).inputs['test_0_practice']
    assert 'checked' not in Fields(page).inputs['test_1_practice']
    assert '경계 &lt;31&gt;' in page.split('id="draft-validation"', 1)[1]
    confirmation = browser.web._publish_section(
        {'course_key': 'come2201', 'status': 'active'}, stored, {}, {'csrf': 'test'}, '', path, True)
    assert '제출 전 연습 예제 2개' in confirmation and 'private-input' not in confirmation
    del form['test_0_practice']
    failed = browser.post(path, revision='2', **(form | {'negative_score': 'bad'}))
    assert failed.status == 400 and 'data-recovered' in failed.body
    assert 'checked' not in Fields(failed.body).inputs['test_0_practice']
    assert 'checked' in Fields(failed.body).inputs['test_3_practice']
    assert browser.post(path, revision='2', **form).status == 303
    assert '제출 전 연습 예제 1개' in browser.get(path).body


def test_practice_form_checks_full_case_count_private_cases_and_exact_utf8_bytes(isolated):
    server, browser, service = isolated
    draft = service.create_draft('come2201', language='python', mode='direct', negative_score=0)
    path = BASE + '/drafts/' + draft['draft_id']
    fields = dict(tests_present='yes', negative_score='0')
    for index in range(50):
        for key in ('title', 'input', 'output', 'weight', 'evaluation', 'hint', 'public'):
            fields[f'test_{index}_{key}'] = 'yes' if key == 'public' else '1'
        if index < 5:
            fields[f'test_{index}_practice'] = 'yes'
    fields['test_0_input'] = '가' * 1365 + '\n'
    for patch in ({'test_5_practice': 'yes'}, {'test_0_public': ''}, {'test_1_practice': 'true'},
                  {'test_1_output': 'a\rb'}, {'test_1_output': '가' * 1366}, {'test_1_input': '\x00'}):
        assert save(server, browser, path, revision='1', **(fields | patch))[0] == 400
    assert service.get_draft('come2201', draft['draft_id'])['revision'] == 1
    status, _, raw = save(server, browser, path, revision='1', **fields)
    assert status == 200 and '제출 전 연습 예제 5개' in json.loads(raw)['practice_preview']['summary']
    native = service.create_draft('come2201', language='c', mode='direct', negative_score=0)
    native_path = BASE + '/drafts/' + native['draft_id']
    assert 'test_0_practice' not in Fields(browser.get(native_path).body).inputs
    assert save(server, browser, native_path, revision='1', **fields)[0] == 400


def test_python_only_new_problem_never_inherits_fixed_example_grading(isolated):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    status, _, content = download(server, BASE + '/assignments/new', browser=browser)
    assert status == 200
    page = content.decode()

    def creation_forms(body):
        forms = [f for f in Forms(body).forms if f['action'] == BASE + '/drafts']
        assert len({f['fields']['creation_key'] for f in forms}) == len(forms) == 8 + len(CAFE)
        return {f['fields'].get('mode', 'workshop'): f for f in forms}

    def submit(form, **fields):
        return send(server, BASE + '/drafts', urlencode(form['fields'] | fields).encode(),
                    'application/x-www-form-urlencoded', browser=browser)

    forms = creation_forms(page)
    assert 'data-dirty-guard' in forms['direct'] and 'data-dirty-guard' not in forms['template']
    assert 'Python 과제 직접 만들기' in page and 'value="Hello World"' not in page and 'Hello, World!' not in page
    title, description = '정수 더하기', '두 정수의 합을 출력하세요.'
    status, _, recovered = submit(forms['direct'], language='python', title=title, description=description, due_at='')
    assert status == 400 and not service.list_drafts('come2201')
    controls = creation_forms(recovered.decode())
    assert 'data-recovered' in controls['direct'] and 'data-recovered' not in controls['template']
    assert controls['direct']['fields']['creation_key'] == forms['direct']['fields']['creation_key']
    assert title in recovered.decode() and description in recovered.decode()
    status, headers, _ = submit(controls['direct'], language='python', title=title,
                                description=description, no_deadline='yes')
    assert status == 303
    custom = service.get_draft('come2201', headers['Location'].split('/')[-1])
    assert (custom['mode'], custom['title'], custom['description']) == ('direct', title, description)
    assert custom['negative_score'] == 0 and not custom['tests']
    assert 'data-python-editor="grading"' in browser.get(headers['Location']).body
    status, headers, _ = submit(controls['template'])
    assert status == 303 and submit(controls['template'])[1]['Location'] == headers['Location']
    example = service.get_draft('come2201', headers['Location'].split('/')[-1])
    assert (example['mode'], example['language'], example['title']) == ('template', 'python', 'Hello World')
    assert not example['published_assignment_id'] and example['max_score'] == 10


def test_python_only_new_problem_and_templates_match_the_installed_grader(isolated):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    page = browser.get(BASE + '/assignments/new').body
    assert '예제 초안 만들기' in page
    assert '<option value="python" selected>Python 3.12' in page
    assert 'Windows, Linux, macOS에서 Autograde IDE' in page
    assert '<input type="hidden" name="platform" value="linux">' in page
    for item in ('<option value="c"', '<option value="cpp"', '<option value="windows"',
                 'Visual Studio', 'Windows 전용 API', 'WSL2', 'C++17'):
        assert item not in page
    for kind in ('assignment', 'grading'):
        for language in ('python', 'c', 'cpp'):
            for platform in ('linux', 'windows'):
                url = f'{BASE}/{kind}-templates/{language}/{platform}.zip'
                enabled = language == 'python' and platform == 'linux'
                assert (url in page) == enabled
                status, _, data = download(server, url, browser=browser)
                assert status == (200 if enabled else 404)
                if enabled:
                    assert ('main.py' if kind == 'assignment' else 'solution/main.py') in unzip(data)
    for lang in ('c', 'cpp'):
        assert browser.post(BASE + '/drafts', language=lang, mode='direct').status == 400
    created = browser.post(BASE + '/drafts', mode='direct', title='합계')
    assert created.status == 303
    path = created.headers['Location']
    record = service.get_draft('come2201', path.split('/')[-1])
    assert (record['language'], record['platform']) == ('python', 'linux')
    page = browser.get(path).body
    assert 'data-language-warning>' not in page and 'Windows 전용 API' not in page
    assert path + '/python-code/starter' in page and path + '/python-code/grading' in page
    assert 'solution/main.py' in page and 'negative/main.py' in page
    assert browser.post(path, revision='1', language='cpp').status == 400
    assert service.get_draft('come2201', record['draft_id'])['revision'] == 1
    assert browser.post(BASE + '/drafts', preset='python-bicycle', creation_key='p' * 32).status == 303


def test_unavailable_native_draft_is_read_only_with_registered_files_preserved(isolated):
    server, browser, _ = isolated
    created = browser.post(BASE + '/drafts', language='cpp', mode='direct', title='기존 C++ 과제')
    path = created.headers['Location']
    assert browser.post(path + '/starter-template', revision='1', template_confirm='yes').status == 303
    status, _, registered = download(server, path + '/downloads/starter.zip', browser=browser)
    assert status == 200 and 'main.cpp' in unzip(registered)
    service = set_languages(browser, ('python',))
    page = browser.get(path).body
    assert '기존 C++ 과제' in page and '기존 자료와 검증 이력' in page
    assert '현재 저장 버전 검증 시작' not in page and '문제·일정 저장' not in page
    assert '새 버전 초안으로 복제' not in page and '학생에게 과제 공개</button>' not in page
    assert '초안 삭제</button>' not in page and path + '/python-code/' not in page
    for suffix in ('/starter-template.zip', '/grading-template.zip', '/python-code/starter'):
        assert path + suffix not in page
        assert download(server, path + suffix, browser=browser)[0] == 404
    assert browser.post(path, revision='2', language='python').status == 400
    assert browser.post(path + '/delete', delete_revision='2', confirm='yes').status == 400
    assert service.get_draft('come2201', path.split('/')[-1])['revision'] == 2
    assert download(server, path + '/downloads/starter.zip', browser=browser)[2] == registered


def test_native_only_isolated_authoring_omits_unrelated_python_setup(isolated):
    server, browser, _ = isolated
    set_languages(browser, ('c', 'cpp'))
    page = browser.get(BASE + '/assignments/new').body
    assert '<option value="cpp" selected>C++17' in page and 'Visual Studio' in page
    assert 'instructor_runner_image' not in page and '예제 초안 만들기' not in page
    assert '<option value="python"' not in page
    for kind in ('assignment', 'grading'):
        assert download(server, f'{BASE}/{kind}-templates/python/linux.zip', browser=browser)[0] == 404
        assert download(server, f'{BASE}/{kind}-templates/c/windows.zip', browser=browser)[0] == 200


def test_local_authoring_explains_configuration_and_rejects_python(setup):
    browser, _, _, _, assignments = setup
    page = browser.get(BASE + '/assignments/new').body
    assert 'instructor_runner_image' in page and 'Docker 또는 Podman' in page
    assert '<option value="python"' not in page and '예제 초안 만들기' not in page
    for prefix in ('assignment', 'grading'):
        path = f'{BASE}/{prefix}-templates/python/linux.zip'
        assert path not in page and browser.get(path).status == 404
    assert browser.post(BASE + '/drafts', language='python', mode='direct').status == 400
    assert browser.post(BASE + '/drafts', preset='python-bicycle', creation_key='a' * 32).status == 400
    assert not assignments.list_drafts('come2201')


CAFE = ('python-cafe-01-functions', 'python-cafe-02-validation', 'python-cafe-03-receipt')
LESSONS = {
    'python-01-studio': ('녹음실 예약 판정', '8 4 45', 'OK', 80),
    'python-02-signal': ('가장 긴 연속 수신 기록', '5\n75 70 99 62 35', '3', 60),
    'python-03-route': ('셔틀 정류장 기록 정리', '6\n12 12 4 7 7 7', '12 4 7', 60),
    'python-04-votes': ('사진전 관객 투표 집계', '3\nB 4\nM 9\nD 2', 'M 9', 40),
}


def workshop_forms(server, browser):
    status, _, content = download(server, BASE + '/assignments/new?q=practice&visibility=draft&page=2',
                                  browser=browser)
    assert status == 200
    page = content.decode()
    forms = [f['fields'] for f in Forms(page).forms if f['action'] == BASE + '/drafts' and 'preset' in f['fields']]
    assert [f['preset'] for f in forms] == ['python-addition', *CAFE, 'python-bicycle', *LESSONS]
    assert len({f['creation_key'] for f in forms}) == len(forms)
    return page, {f['preset']: f for f in forms}


def submit_workshop(server, browser, fields):
    return send(server, BASE + '/drafts', urlencode(fields).encode(),
                'application/x-www-form-urlencoded', browser=browser)


def test_cafe_cards_create_independent_private_drafts_without_leaking_grading_data(isolated):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    page, forms = workshop_forms(server, browser)
    assert page.count('id="campus-cafe"') == 1 and page.count('data-cafe-preset="') == len(CAFE)
    section = page.split('id="campus-cafe"', 1)[1].split('</section>', 1)[0]
    for entry in python_workshop.cafe_catalog():
        preset = entry['preset']
        card = section.split(f'data-cafe-preset="{preset}"', 1)[1].split('</article>', 1)[0]
        assert entry['title'].split(' · ')[1] in card and entry['topic'] in card
        example, actions = card.split('</details>', 1)
        assert entry['example_input'] in example and entry['example_output'] in example
        assert '<button' in actions
        form, = Forms(card).forms
        assert form['fields'] == forms[preset] and 'data-dirty-guard' not in form
        assert form['method'] == 'post' and form['data-form-kind'] == 'workshop'
        assert submit_workshop(server, browser, forms[preset] | {'csrf': 'expired'})[0] == 403
        assert submit_workshop(server, browser, forms[preset] | {'solution': 'pass'})[0] == 400
        status, headers, _ = submit_workshop(server, browser, forms[preset])
        assert status == 303
        path, query = headers['Location'].split('?')
        assert query == 'q=practice&visibility=draft&page=2'
        draft = service.get_draft('come2201', path.split('/')[-1])
        assert draft['title'] == entry['title'] and draft['negative_score'] == 60 and draft['max_score'] == 100
        assert (draft['visibility'], draft['revision'], draft['language']) == ('draft', 1, 'python')
        assert not draft['published_assignment_id'] and not draft['latest_check']
        assert draft['opens_at'] is draft['due_at'] is None
        assert {item['role'] for item in draft['uploads']} == {'starter', 'solution', 'negative'}
        assert submit_workshop(server, browser, forms[preset])[1]['Location'] == headers['Location']
        assert submit_workshop(server, browser, forms[preset] | {'preset': 'python-addition'})[0] == 409
        starter = unzip(download(server, path + '/downloads/starter.zip', browser=browser)[2])
        grading = unzip(download(server, path + '/downloads/grading.zip', browser=browser)[2])
        assert set(starter) == {'README.md', 'main.py'}
        assert json.loads(grading['tests.json'])['tests'] == draft['tests']
        public = unescape(page) + '\n' + starter['README.md'].decode() + '\n' + starter['main.py'].decode()
        for role in ('negative', 'solution'):
            assert grading[role + '/main.py'].decode().strip() not in public
        for case in draft['tests'][2:]:
            assert not case['public'] and not case.get('practice')
            assert all(case[k] not in public for k in ('title', 'hint', 'evaluation'))
            assert '\n' + case['input'] not in public
        assert download(server, path + '/downloads/grading.zip', browser=browser, authorization=None)[0] == 401
    assert len(service.list_drafts('come2201')) == len(CAFE)


def test_read_only_assistant_cannot_create_cafe_drafts(isolated, browser_http):
    _, _, service = isolated
    server, _, _ = browser_http
    _, headers, _ = login(server, 'teacher')
    status, _, page = http_request(server, BASE + '/assignments/new', cookie=cookie(headers))
    assert status == 200
    form, = [f['fields'] for f in Forms(page.decode()).forms if f['fields'].get('preset') == CAFE[0]]
    _, headers, _ = login(server, 'reader')
    session = cookie(headers)
    status, _, page = http_request(server, BASE + '/assignments/new', cookie=session)
    assert status in (200, 403) and b'data-cafe-preset=' not in page
    status, _, body = http_request(server, '/instructor/api/v1/classroom/bootstrap', cookie=session)
    assert status == 200
    form['csrf'] = json.loads(body)['csrf']
    assert http_request(server, BASE + '/drafts', method='POST', data=form, cookie=session, origin=WEB)[0] == 403
    assert not service.list_drafts('come2201')


@pytest.mark.parametrize('fault', ['missing', 'corrupt'])
def test_unavailable_cafe_disables_only_cafe_and_rejects_stale_form(isolated, monkeypatch, tmp_path, fault):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    _, stale = workshop_forms(server, browser)
    resources = tmp_path / 'workshops'
    shutil.copytree(python_workshop.files('autograde').joinpath('workshops'), resources,
                    ignore=shutil.ignore_patterns('python_cafe.json', 'semester', 'faculty', '__pycache__'))
    if fault == 'corrupt':
        (resources / 'python_cafe.json').write_bytes(b'{"unexpected":"secret-cafe-fixture"}')
    monkeypatch.setattr(python_workshop, 'files', lambda _: tmp_path)
    status, _, raw = download(server, BASE + '/assignments/new', browser=browser)
    page = raw.decode()
    assert status == 200 and 'data-cafe-preset=' not in page and 'secret-cafe-fixture' not in page
    assert '캠퍼스 카페 자료를 불러오지 못했습니다' in page
    assert 'id="assignment-author"' in page and 'id="semester-lessons"' in page
    status, _, raw = submit_workshop(server, browser, stale[CAFE[0]])
    assert status == 400 and b'secret-cafe-fixture' not in raw and not service.list_drafts('come2201')
    presets = {f['fields']['preset']: f['fields'] for f in Forms(page).forms if 'preset' in f['fields']}
    assert set(presets) == {'python-addition', 'python-bicycle', *LESSONS}
    assert submit_workshop(server, browser, presets['python-02-signal'])[0] == 303
    draft, = service.list_drafts('come2201')
    assert draft['title'] == LESSONS['python-02-signal'][0]


def test_addition_quick_start_is_one_private_editable_draft(isolated):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    page, forms = workshop_forms(server, browser)
    quick = forms['python-addition']
    assert 'data-python-quick-start' in page and '덧셈 초안 만들기' in page
    assert all(value not in page for value in ('-10 1', '부호 확인', 'print(abs(x + y))', 'print(x + y)'))
    assert submit_workshop(server, browser, quick | {'csrf': 'expired'})[0] == 403
    assert submit_workshop(server, browser, quick | {'solution': 'print(0)'})[0] == 400
    assert not service.list_drafts('come2201')
    status, headers, _ = submit_workshop(server, browser, quick)
    assert status == 303 and headers['Location'].endswith('?q=practice&visibility=draft&page=2')
    path = headers['Location'].split('?')[0]
    [draft] = service.list_drafts('come2201')
    assert draft['revision'] == 1 and draft['mode'] == 'direct' and draft['language'] == 'python'
    assert draft['visibility'] == 'draft' and not draft['latest_check'] and not draft['published_assignment_id']
    assert draft['negative_score'] == 60 and draft['max_score'] == 100
    public, private = draft['tests']
    assert public['public'] and public['practice'] and public['weight'] == 60
    assert not private['public'] and not private.get('practice') and private['weight'] == 40
    starter = unzip(download(server, path + '/downloads/starter.zip', browser=browser)[2])
    grading = unzip(download(server, path + '/downloads/grading.zip', browser=browser)[2])
    assert '기본 덧셈' in starter['README.md'].decode()
    for secret in (private['input'].encode(), private['title'].encode(), b'print(x + y)', b'print(abs(x + y))'):
        assert all(secret not in data for data in starter.values())
    assert json.loads(grading['tests.json'])['tests'] == draft['tests']
    edited = service.save_python_sources('come2201', draft['draft_id'], 1, 'starter',
                                         {'starter': '# 다른 시작 코드\n'})
    assert edited['revision'] == 2
    assert submit_workshop(server, browser, quick)[1]['Location'] == headers['Location']
    assert submit_workshop(server, browser, quick | {'preset': 'python-02-signal'})[0] == 409
    [same] = service.list_drafts('come2201')
    assert same['revision'] == 2 and same['tests'] == draft['tests']
    assert unzip(download(server, path + '/downloads/starter.zip', browser=browser)[2])['main.py'].decode() == '# 다른 시작 코드\n'


def test_lesson_cards_post_their_own_private_draft_and_preserve_search(isolated):
    server, browser, _ = isolated
    service = set_languages(browser, ('python',))
    page, forms = workshop_forms(server, browser)
    for preset, (title, stdin, expected, score) in LESSONS.items():
        card = page.split(f'data-workshop="{preset}"', 1)[1].split('</details>', 1)[0]
        assert title in card and f'<code>{stdin}</code>' in card and f'<code>{expected}</code>' in card
        assert '제출 전 연습 2개' in card and '채점 테스트 5개' in card
        assert [f['fields'] for f in Forms(card).forms] == [forms[preset]]
        status, headers, _ = submit_workshop(server, browser, forms[preset])
        assert status == 303
        path, query = headers['Location'].split('?')
        assert query == 'q=practice&visibility=draft&page=2'
        draft = service.get_draft('come2201', path.split('/')[-1])
        assert path == BASE + '/drafts/' + draft['draft_id']
        assert (draft['title'], draft['negative_score'], draft['max_score']) == (title, score, 100)
        assert (draft['visibility'], draft['revision'], draft['mode']) == ('draft', 1, 'direct')
        assert not draft['published_assignment_id'] and not draft['latest_check']
        assert all(case['title'] not in page for case in draft['tests'] if not case['public'])
        starter = unzip(download(server, path + '/downloads/starter.zip', browser=browser)[2])
        assert set(starter) == {'README.md', 'main.py'} and title in starter['README.md'].decode()
        assert submit_workshop(server, browser, forms[preset])[1]['Location'] == headers['Location']
    assert len(service.list_drafts('come2201')) == 4


def test_lesson_form_rejects_mixed_payloads_and_reused_key_for_different_preset(isolated):
    server, browser, service = isolated
    _, forms = workshop_forms(server, browser)
    original = forms['python-02-signal']
    for change in ({'title': '다른 제목'}, {'mode': 'direct'}, {'language': 'python'}, {'negative_score': '0'},
                   {'test_0_input': 'other'}, {'preset': '../python-02-signal'}, {'creation_key': ''}):
        assert submit_workshop(server, browser, original | change)[0] == 400
    assert submit_workshop(server, browser, [*original.items(), ('preset', 'python-04-votes')])[0] == 400
    assert submit_workshop(server, browser, original | {'csrf': 'invalid'})[0] == 403
    assert not service.list_drafts('come2201')
    status, headers, _ = submit_workshop(server, browser, original)
    assert status == 303
    assert submit_workshop(server, browser, original | {'preset': 'python-04-votes'})[0] == 409
    assert submit_workshop(server, browser, original)[1]['Location'] == headers['Location']
    [only] = service.list_drafts('come2201')
    assert only['title'] == LESSONS['python-02-signal'][0] and only['revision'] == 1


def test_disabling_python_rejects_already_open_lesson_forms(isolated):
    server, browser, _ = isolated
    _, forms = workshop_forms(server, browser)
    service = set_languages(browser, ('c', 'cpp'))
    page = browser.get(BASE + '/assignments/new').body
    assert 'data-workshop=' not in page and 'Python 실습 선택' not in page
    assert 'data-cafe-preset=' not in page and 'id="campus-cafe"' not in page
    for form in forms.values():
        assert submit_workshop(server, browser, form)[0] == 400
    assert not service.list_drafts('come2201')


def test_private_workshop_is_idempotent_and_reviewable_before_validation(isolated):
    server, browser, assignments = isolated
    status, _, page = download(server, BASE + '/assignments/new?q=practice&visibility=draft', browser=browser)
    assert status == 200 and '예제 초안 만들기'.encode() in page
    forms = [f for f in Forms(page.decode()).forms if f['action'] == BASE + '/drafts']
    preset = next(f['fields'] for f in forms if f['fields'].get('preset') == 'python-bicycle')
    assert len({f['fields']['creation_key'] for f in forms}) == len(forms) == 7 + len(CAFE)
    assert preset['q'] == 'practice' and preset['visibility'] == 'draft'

    def submit(**changes):
        return send(server, BASE + '/drafts', urlencode(preset | changes).encode(),
                    'application/x-www-form-urlencoded', browser=browser)

    assert submit(csrf='wrong')[0] == 403
    assert submit(language='cpp')[0] == submit(preset='other')[0] == submit(creation_key='')[0] == 400
    assert not assignments.list_drafts('come2201')
    status, headers, _ = submit()
    assert status == 303 and submit()[1]['Location'] == headers['Location']
    [draft] = assignments.list_drafts('come2201')
    path = BASE + '/drafts/' + draft['draft_id']
    assert headers['Location'] == path + '?q=practice&visibility=draft'
    assert draft['mode'] == 'direct' and draft['language'] == 'python' and draft['max_score'] == 100
    assert len(draft['tests']) == 5 and not draft['published_assignment_id'] and not draft['latest_check']
    page = browser.get(path).body
    assert draft['title'] in page and 'Python 3.12' in page and '테스트 5개' in page
    assert '현재 저장 버전 검증 시작' in page and '학생에게 과제 공개</button>' not in page
    assert '웹 등록 · Python 3.12' in browser.get(BASE + '/assignments').body
    assert path + '/downloads/grading.zip' in page and path + '/downloads/starter.zip' in page
    starter = unzip(download(server, path + '/downloads/starter.zip', browser=browser)[2])
    grading = unzip(download(server, path + '/downloads/grading.zip', browser=browser)[2])
    assert set(starter) == {'README.md', 'main.py'}
    assert set(grading) == {'solution/main.py', 'negative/main.py', 'tests.json'}
    assert json.loads(grading['tests.json'])['tests'] == draft['tests']
    assert starter['main.py'] != grading['solution/main.py']
    assert download(server, path + '/downloads/grading.zip', browser=browser, authorization=None)[0] == 401
    assert download(server, path.replace('come2201', 'come3105') + '/downloads/grading.zip', browser=browser)[0] == 404


def test_python_template_download_upload_and_registered_archive_round_trip(isolated):
    server, browser, assignments = isolated
    page = browser.get(BASE + '/assignments/new').body
    assert '<option value="python"' in page
    for kind in ('assignment', 'grading'):
        path = f'{BASE}/{kind}-templates/python/linux.zip'
        assert path in page
        assert download(server, path, browser=browser)[0] == 200
        assert download(server, path.replace('linux', 'windows'), browser=browser)[0] == 404
    created = browser.post(BASE + '/drafts', mode='direct', language='python', platform='linux',
                           title='출력 연습', description='한 줄을 출력하세요.')
    path = created.headers['Location']
    page = browser.get(path).body
    assert 'solution/main.py' in page and 'negative/main.py' in page and 'main.cpp' not in page
    starter = download(server, path + '/starter-template.zip', browser=browser)[2]
    assert unzip(starter)['README.md'].decode() == '한 줄을 출력하세요.\n'
    grading = download(server, path + '/grading-template.zip', browser=browser)[2]
    files = unzip(grading)
    assert json.loads(files['tests.json'])['negative_score'] == 0
    for revision, action, confirmation, content in (
        (1, '/uploads/starter', 'starter_confirm', starter), (2, '/grading-template', 'grading_confirm', grading),
    ):
        mime, body = multipart([('csrf', browser.csrf), ('revision', str(revision)), ('inline_save', 'yes'),
                                (confirmation, 'yes'), ('file', content)])
        status, _, raw = send(server, path + action, body, mime, browser=browser)
        receipt = json.loads(raw)
        assert status == 200 and receipt['revision'] == revision + 1
        assert receipt['source_filename'] == 'main.py' and receipt['language_label'] == 'Python 3.12'
        assert receipt['can_check'] == receipt['has_grading_zip'] == (revision == 2)

    assert download(server, path + '/downloads/starter.zip', browser=browser)[2] == starter
    exported = download(server, path + '/downloads/grading.zip', browser=browser)[2]
    assert unzip(exported)['solution/main.py'] == files['solution/main.py']
    assert browser.post(path + '/grading-template', revision='3', file=exported, grading_confirm='yes').status == 303
    assert not assignments.get_draft('come2201', path.split('/')[-1])['latest_check']
    # If a server returns to local mode, keep registered archives accessible but
    # hide authoring and validation actions for existing Python drafts.
    assignments.grading_runtime = 'pilot-local'
    page = browser.get(path).body
    assert 'instructor_runner_image' in page and '현재 저장 버전 검증 시작' not in page
    assert path + '/starter-template.zip' not in page and path + '/grading-template.zip' not in page
    assert browser.post(path + '/grading-template', revision='4', file=exported, grading_confirm='yes').status == 400
    assert download(server, path + '/downloads/grading.zip', browser=browser)[2] == exported
