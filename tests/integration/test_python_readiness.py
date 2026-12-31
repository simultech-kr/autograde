"""The editable course overview reflects current student permissions without granting any."""
from contextlib import contextmanager
from dataclasses import asdict
import re
from types import SimpleNamespace

import pytest

from autograde import python_lab_browser, python_lab_sharing, python_web_policy
from autograde.instructor_identity import InstructorPrincipal
from autograde.instructor_python_readiness import render
from test_instructor_web import BASE
from test_python_publish_browser import prepared
from test_python_student_preview import COURSE, http_setup, isolated, lesson, setup


def overview(lesson):
    response = lesson.browser.get(BASE)
    assert response.status == 200
    return response.body


def panel(lesson):
    (_, body), = re.findall(r'<(section|p) [^>]*data-testid="python-readiness">(.*?)</\1>', overview(lesson), re.S)
    return body


def test_course_permissions_are_independent_and_reflect_current_runtime(lesson, monkeypatch):
    path, params, assignment, runtime = prepared(lesson, monkeypatch)
    assert 'data-testid="python-readiness"' not in overview(lesson)
    assert lesson.browser.post(path + '/publish', revision=params['revision'], confirm='yes').status == 303
    detail = f'{BASE}/assignments/{assignment}'
    with lesson.admin.state._connection() as observer:
        version = observer.execute('PRAGMA data_version').fetchone()[0]
        body = panel(lesson)
        assert observer.execute('PRAGMA data_version').fetchone()[0] == version
    assert '준비 완료 0개 · 설정 확인 1개' in body
    assert '문자열 &lt;확인&gt;' in body and 'IDE 제출만 가능' in body
    assert 'data-web-access-check' not in body
    assert '설정을 바꾸지 않아도 됩니다' in body
    assert f'href="{detail}#browser-setup"' in body
    assert not any(value in body for value in ('<form', 'PRIVATE_', 'public-in', 'starter()', lesson.browser.csrf))
    assert 'id="browser-setup"' in lesson.browser.get(detail).body
    enable = dict(state='on', revision='0', confirm='yes')
    python_lab_sharing.change(lesson.admin, lesson.browser.web.bundle_store, COURSE, assignment, enable)
    assert '연습 ZIP 배포 중 · 웹 공식 제출 확인' in panel(lesson)
    assert 'data-web-access-check' not in panel(lesson)
    python_web_policy.change(lesson.admin, COURSE, assignment, enable)
    ready = panel(lesson)
    assert '과제 1개에서 연습 ZIP 배포와 웹 공식 제출이 모두 허용' in ready and '#browser-setup' not in ready
    assert '웹 제출 권한과 학생 포털 연결은 별개' in ready and '시험 계정' in ready
    runtime.unlink()
    assert '웹 공식 제출 허용 중 · 연습 ZIP 배포 확인' in panel(lesson)
    assert '학생 포털 연결 점검' in panel(lesson)
    lesson.admin.runner_image = 'registry.example.edu/grading@sha256:' + 'b' * 64
    assert 'IDE 제출만 가능' in panel(lesson)
    assert 'data-web-access-check' not in panel(lesson)
    lesson.admin.hide_release(COURSE, assignment)
    assert 'data-testid="python-readiness"' not in overview(lesson)


def test_readiness_excludes_reservations_and_read_only_accounts(lesson, monkeypatch):
    path, params, assignment, _ = prepared(lesson, monkeypatch, future=True)
    assert lesson.browser.post(path + '/publish', **params).status == 303
    assert 'data-testid="python-readiness"' not in overview(lesson)
    draft, path = lesson.create()
    assert lesson.browser.post(path + '/publish', revision=str(draft['revision']), confirm='yes').status == 303
    assert assignment not in panel(lesson)
    web = lesson.browser.web
    for role in ('instructor', 'assistant', 'evaluator'):
        principal = InstructorPrincipal('teacher', 'teacher', 'Teacher', role, 1, frozenset({COURSE}))
        web.identities = SimpleNamespace(browser_auth=False, authenticate=lambda _: principal)
        assert ('data-testid="python-readiness"' in overview(lesson)) == (role == 'instructor')


def test_full_section_uses_bounded_reads_even_when_first_page_is_full(lesson, monkeypatch):
    path, params, assignment, _ = prepared(lesson, monkeypatch)
    assert lesson.browser.post(path + '/publish', **params).status == 303
    web, state = lesson.browser.web, lesson.admin.state
    template = asdict(state.get_bundle_assignment(assignment))
    del template['created_at'], template['updated_at']

    def copy_release(key, *, course=COURSE, language='python', **changes):
        state.register_bundle_assignment_release(**dict(template, assignment_id=key, assignment_key=key,
                                                        course_key=course, **changes))
        with state._write() as db:
            db.execute("""INSERT INTO instructor_assignment_drafts
                (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                SELECT ?,?,revision,json_set(document_json,'$.language',?),?,created_at,'2099-01-01T00:00:00Z'
                FROM instructor_assignment_drafts WHERE published_assignment_id=?""",
                (key, course, language, key, assignment))

    copy_release('different-section', course='another')
    copy_release('closed', due_at='2001-01-01T00:00:00Z')
    copy_release('native', language='c', environment_package=None)
    assert '과제 1개에서' in panel(lesson)
    for index in range(21):
        copy_release(f'exercise-{index:02}')
    course = web.courses.get_course(COURSE)
    catalog = web.catalog.list(COURSE, visibility='open')
    assert len(catalog['items']) == 20 and catalog['count'] == 23
    assert all(row['assignment_id'] != assignment for row in catalog['items'])

    statements = []
    connection = state._connection

    @contextmanager
    def observed():
        with connection() as db:
            db.execute('PRAGMA query_only=ON')
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(state, '_connection', observed)
    monkeypatch.setattr(python_lab_browser, 'availability_details', lambda *_: pytest.fail('opened a release ZIP'))
    body = render(web, course, catalog)
    assert len(statements) <= 3
    assert '준비 완료 1개 · 설정 확인 21개' in body
    assert body.count('#browser-setup') == 21 and '<details>' in body
    assert 'exercise-20#browser-setup' in body and f'{assignment}#browser-setup' not in body
    for status in ('preparation', 'archived'):
        assert render(web, dict(course, status=status), catalog) == ''
    web.principal = InstructorPrincipal('faculty', 'faculty', 'Faculty', 'instructor', 1, frozenset({'another'}))
    assert render(web, course, catalog) == ''
