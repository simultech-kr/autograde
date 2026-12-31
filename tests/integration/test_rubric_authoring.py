"""A real teacher can create and revise a rubric without entering a technical ID."""
from html import unescape
import json
from urllib.parse import urlencode

import pytest

from autograde.platform_portal import CoursePortal
from autograde.rubric_catalog import template_key
from test_course_portal import serving, request
from test_instructor_rubric import catalog_setup
from test_instructor_upload_http import send
from test_instructor_ux import release
from test_instructor_web import AUTH, BASE, Forms, WEB, setup


NEW = BASE + '/rubrics/new'
TARGET = 'observer_demo'
PREVIEW = BASE + '/rubrics/preview/' + TARGET
SAVE = BASE + '/rubrics/register/' + TARGET


def manual():
    return dict(guided='yes', row_count='2', version='1', name='객체 간 통신', maximum='10',
        c0_title='결합도', c0_description='중재자만 참조한다.', c0_miss='직접 참조', c0_partial='일부 직접 참조',
        c0_full='직접 참조가 없음', c0_points='7.5', c1_title='실행 결과', c1_description='순서대로 출력한다.',
        c1_miss='불일치', c1_partial='', c1_full='일치', c1_points='2.5')


def preview_fields(browser, **changes):
    result = browser.post(PREVIEW, **(manual() | changes))
    assert result.status == 200
    fields, = [f['fields'] for f in Forms(result.body).forms if f['action'] == SAVE]
    fields.pop('csrf')
    return result, fields


def test_two_editors_can_compare_and_repreview_without_overwriting(catalog_setup):
    browser, *_ = catalog_setup
    _, first = preview_fields(browser)
    _, concurrent = preview_fields(browser, c1_title='다른 창 입력')
    saved = browser.post(SAVE, **first, confirm='yes')
    assert saved.status == 303
    conflict = browser.post(SAVE, **concurrent, confirm='yes')
    assert conflict.status == 409 and '새 버전 2' in conflict.body
    assert '다른 창 입력' in conflict.body and 'name="version" value="2"' in conflict.body
    assert saved.headers['Location'] in conflict.body
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 1
    _, retry = preview_fields(browser, c1_title='다른 창 입력', version='2')
    assert browser.post(SAVE, **retry, confirm='yes').status == 303
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 2


def test_guided_editor_links_to_same_named_release_and_reopens_version(catalog_setup):
    browser, state, _, _ = catalog_setup
    release(state, assignment_id='other')
    select = browser.get(NEW)
    assert select.status == 200 and '과제 01 · CLI &lt;Lab&gt;' in select.body and '과제 02 · CLI' in select.body
    editor = browser.get(NEW + '/' + TARGET)
    assert '과제 01 · CLI &lt;Lab&gt;' in editor.body and 'name="c0_title"' in editor.body
    assert 'name="document"' not in editor.body
    raw = manual()
    added = browser.post(PREVIEW, **raw, change='add')
    assert 'name="c2_title"' in added.body and '결합도' in added.body
    removed = browser.post(PREVIEW, **raw, change='remove_0')
    assert 'name="c1_title"' not in removed.body and '실행 결과' in removed.body
    page, fields = preview_fields(browser)
    assert '3.75점' in page.body
    document = json.loads(fields['document'])
    assert document['assignment_id'] == TARGET
    assert [len(item['levels']) for item in document['criteria']] == [3, 2]
    assert all(item['evaluator_kind'] == 'instructor' for item in document['criteria'])
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 0
    registered = browser.post(SAVE, **fields, confirm='yes')
    assert registered.status == 303
    detail = browser.get(registered.headers['Location'])
    assert '최신 기준으로 새 버전 작성' in detail.body and '과제 01 · CLI' in detail.body
    again = browser.get(NEW + '/' + TARGET)
    assert 'name="version" value="2"' in again.body and '일부 직접 참조' in again.body
    assert 'name="c1_title"' in again.body
    _, revision = preview_fields(browser, version='2', c1_title='수정한 항목')
    assert browser.post(SAVE, **revision, confirm='yes').status == 303
    assert browser.web.rubrics.store.get_rubric('come2201', document['rubric_id'], 1)['document'] == document
    assert '과제 01 · CLI' in browser.get(BASE + '/rubrics').body


@pytest.mark.parametrize('fields,expected', [
    (dict(maximum='9'), '배점 합계 10점'), (dict(c1_title='  '), '2번 항목 이름'),
    (dict(c0_points='NaN'), '1번 배점'), (dict(c1_points='-1'), '2번 배점'),
    (dict(c0_points='0.1234567'), '1번 배점'), (dict(c1_full=''), '2번 충족'),
    (dict(change='remove_99'), '항목 수')])
def test_invalid_form_reopens_the_same_target_without_executing_markup(catalog_setup, fields, expected):
    browser, *_ = catalog_setup
    browser.get(NEW + '/' + TARGET)
    page = browser.post(
        PREVIEW, **(manual() | fields | dict(c0_title='"><script>bad()</script>')))
    assert page.status == 400 and expected in page.body
    assert 'data-recovered' in page.body and PREVIEW in page.body
    assert '<script>bad()' not in page.body and '&lt;script&gt;bad()' in page.body
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 0


def test_copying_another_task_in_scoped_json_or_moving_ticket_cannot_change_target(catalog_setup):
    browser, state, _, document = catalog_setup
    release(state, assignment_id='other')
    browser.get(NEW + '/' + TARGET)
    original = json.dumps(document | dict(assignment_id='other'), ensure_ascii=False)
    failure = browser.post(PREVIEW, document=original)
    assert failure.status == 400 and '선택한 과제와 JSON의 과제가 다릅니다' in failure.body
    assert original in unescape(failure.body) and PREVIEW in failure.body
    _, fields = preview_fields(browser)
    assert browser.post(SAVE.replace(TARGET, 'other'), confirm='yes', **fields).status == 400
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 0
    assert template_key('a'*80+'1') != template_key('a'*80+'2')
    assert len(template_key('a'*96)) <= 96


def test_picker_pages_and_url_encoded_korean_registration_over_64k(catalog_setup):
    browser, state, _, _ = catalog_setup
    for index in range(21):
        release(state, assignment_id='a' + str(index))
    browser.get(NEW)
    server = CoursePortal({}, b'w' * 32, WEB, 'https://grade.example.edu:20000', instructor=browser.web)
    with serving(server, WEB) as host:
        status, _, body = request(host, NEW + '?q=CLI&page=2', authorization=AUTH)
        assert status == 200 and '이전 페이지' in body.decode() and '과제 01 ·' in body.decode()
        assert request(host, NEW + '?redirect=unsafe', authorization=AUTH)[0] == 400
        status, _, body = request(host, NEW + '/' + TARGET + '?mode=json', authorization=AUTH)
        assert status == 200 and 'name="document"' in body.decode()
        form = manual() | dict(csrf=browser.csrf, c0_description='가'*3800, c1_description='나'*3800)
        for action in (PREVIEW, SAVE):
            payload = urlencode(form).encode()
            assert 65536 < len(payload) < 131072
            status, _, body = send(host, action, payload, 'application/x-www-form-urlencoded', browser=browser)
            if action == PREVIEW:
                assert status == 200
                form, = [f['fields'] for f in Forms(body.decode()).forms if f['action'] == SAVE]
                form['confirm'] = 'yes'
            else:
                assert status == 303
        assert send(host, PREVIEW, b'x'*131073, 'application/x-www-form-urlencoded', browser=browser)[0] == 413
