"""Navigation is scoped, shared with the API, and survives failed actions."""
import base64

import pytest

from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_navigation import course_groups, page_ancestors
from test_instructor_web import setup, BASE
from test_instructor_portal import Elements


@pytest.mark.parametrize(('path', 'parent', 'back_label'), [
    ('', '/instructor', '교수자 포털로 돌아가기'),
    ('/assignments', BASE, '수업 개요로 돌아가기'),
    ('/assignments/new', BASE + '/assignments', '과제 관리로 돌아가기'),
    ('/drafts/draft_example', BASE + '/assignments', '과제 관리로 돌아가기'),
    ('/drafts/draft_example/downloads', BASE + '/drafts/draft_example', '과제 작성으로 돌아가기'),
    ('/checks/check_example', BASE + '/assignments', '과제 관리로 돌아가기'),
    ('/assignments/bulk/preview', BASE + '/assignments', '과제 관리로 돌아가기'),
    ('/assignments/bulk/apply', BASE + '/assignments', '과제 관리로 돌아가기'),
    ('/gradebook/gbook_example', BASE + '/gradebook', '성적표 관리로 돌아가기'),
    ('/materials/mat_example/batch-review/mbatch_example', BASE + '/materials/mat_example', '자료 배포 상세로 돌아가기'),
    ('/submissions/bsub_example/compare/bsub_previous', BASE + '/submissions/bsub_example', '제출 이력으로 돌아가기'),
])
def test_course_hierarchy_has_safe_parent_for_each_workflow(setup, path, parent, back_label):
    browser, _, courses, *_ = setup
    for module in ('student_materials', 'gradebook'):
        setattr(browser.web, module, object())
    course = courses.get_course('come2201')
    assert page_ancestors(browser.web, course, BASE + path)[-1][0] == parent
    rendered = browser.web._page('현재 화면', '<p>합성 자료</p>', course=course, current_path=BASE + path)
    links = Elements(rendered.body).all('a')
    assert [link['href'] for link in links if 'data-parent-link' in link] == [parent]
    assert back_label in rendered.body


def test_unknown_page_and_failed_form_still_have_parent_and_current_menu(setup):
    browser, *_ = setup
    response = browser.get(BASE + '/assignments/missing')
    assert response.status == 404
    links = Elements(response.body).all('a')
    assert next(link['href'] for link in links if 'data-parent-link' in link) == BASE + '/assignments'
    assert [link['href'] for link in links if link.get('aria-current') == 'page'] == [BASE + '/assignments']


def test_next_bootstrap_uses_the_same_menu_and_hides_disabled_modules(setup):
    browser, _, courses, *_ = setup
    web = browser.web
    web.next_ui_policy = lambda: {'come2201'}
    response = browser.get('/instructor/api/v1/bootstrap')
    assert response.status == 200
    course = response.body['courses'][0]
    assert course['navigation'] == course_groups(web, courses.get_course('come2201'))
    ids = {item['id'] for group in course['navigation'] for item in group['items']}
    assert not ids & {'materials', 'content', 'extensions', 'exam-papers', 'rubrics'}
    for module in ('content_service', 'student_materials', 'extension_distribution', 'exam_papers', 'rubrics'):
        setattr(web, module, object())
    response = browser.get('/instructor/api/v1/classroom/bootstrap')
    course = next(item for item in response.body['courses'] if item['course_key'] == 'come2201')
    expected = course_groups(web, courses.get_course('come2201'))
    assert course['navigation'] == expected
    page = browser.get(BASE)
    assert all(item['label'] in page.body and f'href="{item["href"]}"' in page.body for group in expected for item in group['items'])


def test_teacher_bootstrap_never_contains_other_course_or_admin_links(setup, tmp_path):
    browser, *_ = setup
    identities = InstructorIdentityStore(tmp_path / 'ia-identities.sqlite3')
    identities.initialize()
    identities.create('teacher', '합성 교수자', 'instructor', 'synthetic-ia-password')
    identities.set_grant('teacher', 'come2201', allowed=True)
    browser.web.identities = identities
    auth = 'Basic ' + base64.b64encode(b'teacher:synthetic-ia-password').decode()
    response = browser.web.request('GET', '/instructor/api/v1/classroom/bootstrap', {}, {}, authorization=auth)
    assert response.status == 200
    assert [c['course_key'] for c in response.body['courses']] == ['come2201']
    assert not any(item['id'] in {'admin', 'operations', 'accounts'} for group in response.body['portal_navigation'] for item in group['items'])

@pytest.mark.parametrize('section', ['02', '02분반'])
def test_course_location_identifies_section_and_course_parent(setup, section):
    browser, _, courses, *_ = setup
    course = courses.update_course('come2201', name='공통 실습', year=2026, semester='1', section=section)
    later = courses.create_course(code='come2201', name='공통 실습', year=2027, semester='summer', section=section)
    browser.web.next_ui_policy = lambda: {course['course_key'], later['course_key']}
    for endpoint in ['/instructor/api/v1/bootstrap', '/instructor/api/v1/classroom/bootstrap']:
        items = {item['course_key']: item for item in browser.get(endpoint).body['courses']}
        assert (items['come2201']['year'], items['come2201']['semester']) == (2026, '1')
        assert (items[later['course_key']]['year'], items[later['course_key']]['semester']) == (2027, 'summer')
    html = browser.web._page('과제 관리', '', course=course, current_path=BASE + '/assignments').body
    assert f'<a href="{BASE}">공통 실습 · 2026학년도 1학기 · 02분반 · come2201</a>' in html
    assert '공통 실습 · 2027학년도 여름학기 · 02분반 · come2201</option>' in html
    assert '수업 개요로 돌아가기' in html

def test_missing_section_and_legacy_identical_display_fields_remain_distinguishable():
    from autograde.course_labels import course_location_labels
    base = dict(name='공통 실습', code='cs', year=None, semester=None, section='')
    labels = course_location_labels([{**base, 'course_key': 'legacy-a'}, {**base, 'course_key': 'legacy-b'},
                                    {**base, 'course_key': 'other', 'code': 'it'}])
    assert list(labels.values()) == ['공통 실습 · cs · legacy-a', '공통 실습 · cs · legacy-b', '공통 실습 · it']
