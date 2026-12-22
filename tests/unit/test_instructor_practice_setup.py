"""An instructor can diagnose a missing practice ZIP without granting student access."""
import re

import pytest

from autograde import python_lab_browser as lab, python_lab_sharing as sharing
from autograde.instructor_assignment_handoff import student_handoff
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformNotFound
from test_python_lab_export import COURSE, RELEASE, publish  # noqa: F401
from test_python_lab_sharing import logged_in, permission, published  # noqa: F401


def _render(admin, store, **changes):
    course = dict(course_key=COURSE, code='PY101', name='Python 실습', status='active')
    release = dict(assignment_id=RELEASE, title='수업 자료', language='python',
                   active=True, ready=True, visibility='open') | changes
    page = student_handoff(
        course, release, 'https://course.example.edu', state=admin.state, admin=admin, store=store,
        sharing_form=lambda revision, granted, enabled: '배포 중단 가능' if granted else '배포 가능',
    )
    assert not any(secret in page for secret in ('hidden-answer', 'PRIVATE', 'after-answer', str(admin.paths.root)))
    return page


def _notice(page):
    return re.search(r'<textarea[^>]*data-handoff-notice[^>]*>(.*?)</textarea>', page, re.S)[1]


def test_missing_practice_example_explains_both_choices_and_does_not_reveal_private_cases(publish):
    admin, store, _ = publish(selected=False)
    page = _render(admin, store)
    assert '연습용 ZIP 준비' in page and '새 초안' in page
    assert '학생에게 이 케이스 공개' in page and '제출 전 연습 예제로 제공' in page
    assert 'practice-teach' not in page and 'practice-download' not in page and '배포 가능' not in page
    assert 'ZIP' not in _notice(page) and '새 초안' not in _notice(page)
    assert sharing.status(admin, COURSE, RELEASE) == ('0', False)


def test_extra_starter_files_explain_browser_requirements_without_disclosing_names(publish, monkeypatch):
    admin, store, _ = publish(extra='faculty-notes.txt')
    monkeypatch.setattr(lab, '_template', lambda admin: b'checked')
    page = _render(admin, store)
    assert 'README.md와 main.py' in page and '24,000자' in page and 'faculty-notes.txt' not in page
    assert 'practice-teach' in page and 'practice-download' not in page and '배포 가능' not in page
    assert 'ZIP' not in _notice(page)


@pytest.mark.parametrize('corrupt', [False, True])
def test_unavailable_runtime_keeps_teaching_and_revocation_but_hides_student_link(
        published, logged_in, corrupt):
    admin, store = published
    portal, download = logged_in
    page = _render(admin, store)
    assert 'practice-download' in page and '배포 가능' in page and '연습용 ZIP 준비' not in page
    assert 'ZIP' not in _notice(page)
    with pytest.raises(PlatformNotFound):
        download()
    permission(published)
    assert '연습 ZIP' in _notice(_render(admin, store))
    template = admin.paths.root / 'python-lab' / lab.PAGE
    if corrupt:
        template.write_bytes(b'bad')
    else:
        template.unlink()
    page = _render(admin, store)
    assert ('버전을 확인할 수 없습니다' if corrupt else '실습실 설치 여부') in page
    assert 'practice-teach' in page and '배포 중단 가능' in page and 'practice-download' not in page
    assert 'ZIP' not in _notice(page) and '운영자' not in _notice(page)
    items = [dict(assignment_id=RELEASE, environment_package='python-3.12')]
    assert not sharing.shared_ids(portal, COURSE, items)
    with pytest.raises(PlatformAPIError) as failed:
        download()
    assert (failed.value.status, failed.value.code) == (503, 'practice_unavailable')
    assert '운영자' not in failed.value.safe_message and '실습실 설치' not in failed.value.safe_message
    permission(published, False)
    assert '배포 중단 가능' not in _render(admin, store)
    with pytest.raises(PlatformNotFound):
        download()


@pytest.mark.parametrize('changes', [dict(language='cpp'), dict(visibility='closed'), dict(visibility='inactive')])
def test_no_setup_for_other_languages_or_outside_acceptance_period(published, changes):
    page = _render(*published, **changes)
    assert '연습용 ZIP 준비' not in page and 'practice-teach' not in page and 'practice-download' not in page
