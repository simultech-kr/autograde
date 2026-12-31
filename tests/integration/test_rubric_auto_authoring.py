"""Mixed guided authoring against a synthetic assignment's allowed case IDs."""
from copy import deepcopy
import json
from urllib.parse import urlencode

import pytest

from autograde import rubric_authoring as editor
from autograde.platform_portal import CoursePortal
from test_course_portal import serving
from test_instructor_rubric import catalog_setup
from test_instructor_upload_http import send
from test_instructor_web import BASE, WEB, setup
from test_rubric_authoring import NEW, PREVIEW, SAVE, TARGET, manual, preview_fields


@pytest.fixture
def auto_editor(catalog_setup, monkeypatch):
    browser, _, courses, _ = catalog_setup
    options = ['case_1', 'case_2', 'case_3']

    def available(course, target):
        assert course['course_key'] == 'come2201' and target == TARGET
        return options.copy()

    monkeypatch.setattr(browser.web.rubrics, 'case_options', available)
    assert browser.get(NEW + '/' + TARGET).status == 200
    return browser, options, courses.get_course('come2201')


def test_manual_and_auto_rules_round_trip_and_preserve_versions(auto_editor):
    browser, options, course = auto_editor
    initial = browser.get(NEW + '/' + TARGET).body
    assert 'name="c0_cases"' in initial and '교수자 코드 검토' in initial
    assert '자동 평가 · 전체 검사 3개' in initial and '자동 평가 · 테스트 2' in initial
    _, fields = preview_fields(browser, c0_cases=','.join(options))
    document = json.loads(fields['document'])
    automatic, instructor = document['criteria']
    assert instructor['evaluator_kind'] == 'instructor'
    assert automatic['evaluator_kind'] == 'deterministic'
    assert automatic['evidence'] == dict(kind='test_case_results', case_ids=options)
    assert automatic['rule']['level_by_count'] == {'0': 'not_met', '1': 'partial', '2': 'partial', '3': 'met'}
    assert automatic['infrastructure_failure'] == 'blocked_not_zero'
    assert 'review_reason_required' not in automatic
    assert json.loads(editor.compose(browser.web.rubrics, course, TARGET, editor.project(document))) == document
    assert browser.post(SAVE, **fields, confirm='yes').status == 303
    again = browser.get(NEW + '/' + TARGET)
    assert 'value="case_1,case_2,case_3" selected' in again.body and '버전 2' in again.body
    # Preserve rules the editor cannot express by falling back to advanced JSON.
    advanced = deepcopy(document)
    advanced['criteria'][0]['rule']['level_by_count']['1'] = 'not_met'
    assert editor.project(advanced) is None


def test_native_case_picker_preserves_subset_on_validation_add_remove_and_reopen(auto_editor):
    browser, _, _ = auto_editor
    opened = browser.post(PREVIEW, **manual(), c0_cases='case_1', change='cases_0')
    assert 'name="case_row" value="0"' in opened.body
    assert 'id="c0_check_0" value="case_1" checked' in opened.body
    assert 'id="c0_check_1" value="case_2" checked' not in opened.body
    selected = dict(case_row='0', c0_check_0='case_1', c0_check_2='case_3')
    collapsed = browser.post(PREVIEW, **manual(), **selected, change='finish_cases_0')
    assert 'value="case_1,case_3" selected' in collapsed.body
    invalid = browser.post(PREVIEW, **(manual() | selected | dict(maximum='9')))
    assert invalid.status == 400 and '배점 합계' in invalid.body
    assert 'id="c0_check_2" value="case_3" checked' in invalid.body
    resized = browser.post(PREVIEW, **manual(), **selected, change='add')
    assert 'value="case_1,case_3" selected' in resized.body and 'name="c2_title"' in resized.body
    removed = browser.post(PREVIEW, **manual(), c1_cases='case_2', change='remove_0')
    assert 'name="c0_cases"' in removed.body and 'value="case_2" selected' in removed.body
    _, fields = preview_fields(browser, **selected)
    assert json.loads(fields['document'])['criteria'][0]['evidence']['case_ids'] == ['case_1', 'case_3']
    assert browser.post(SAVE, **fields, confirm='yes').status == 303
    assert 'value="case_1,case_3" selected' in browser.get(NEW + '/' + TARGET).body


def test_unavailable_case_stays_visible_and_cannot_be_implicitly_switched_to_manual(auto_editor):
    browser, options, _ = auto_editor
    _, fields = preview_fields(browser, c1_cases='case_2')
    assert browser.post(SAVE, **fields, confirm='yes').status == 303
    options.clear()
    stale = browser.get(NEW + '/' + TARGET)
    assert 'value="case_2" selected' in stale.body and '기존 검사를 확인할 수 없습니다' in stale.body
    rejected = browser.post(PREVIEW, **manual(), c1_cases='case_2')
    assert rejected.status == 400 and '사용할 수 없는 검사' in rejected.body
    assert 'value="case_2" selected' in rejected.body
    assert browser.web.rubrics.store.list_versions('come2201')['count'] == 1


def test_empty_checkbox_selection_requires_explicit_switch_to_manual(auto_editor):
    browser, _, _ = auto_editor
    for changes in ({}, {'change': 'add'}, {'change': 'finish_cases_0'}):
        rejected = browser.post(PREVIEW, **manual(), case_row='0', **changes)
        assert rejected.status == 400 and '교수자 코드 검토로 변경' in rejected.body
    manual_again = browser.post(PREVIEW, **manual(), case_row='0', change='manual_0')
    assert manual_again.status == 200 and 'name="case_row"' not in manual_again.body
    assert 'value="" selected>교수자 코드 검토' in manual_again.body


def test_binary_template_levels_and_single_case_no_unreachable_partial(auto_editor):
    browser, options, _ = auto_editor
    options[:] = ['compile', 'execution', 'output']
    page = browser.get(NEW + '/' + TARGET)
    for label in ('컴파일', '정상 실행', '출력 비교'):
        assert '자동 평가 · ' + label in page.body
    invalid = browser.post(PREVIEW, **manual(), c0_cases='output')
    assert invalid.status == 400 and '부분 충족을 비우거나' in invalid.body
    assert 'value="output" selected' in invalid.body and '일부 직접 참조' in invalid.body
    _, fields = preview_fields(browser, c0_cases='output', c0_partial='', c1_cases=','.join(options))
    single, group = json.loads(fields['document'])['criteria']
    assert single['rule']['level_by_count'] == {'0': 'not_met', '1': 'met'}
    assert group['rule']['level_by_count'] == {'0': 'not_met', '1': 'not_met', '2': 'not_met', '3': 'met'}


@pytest.mark.parametrize('bad', [
    dict(c0_cases='case_1,case_1'), dict(c0_cases='case_1,'), dict(c0_cases='case_1<script>'),
    dict(case_row='2'), dict(case_row='0', c0_check_1='case_1', c0_cases='case_2'),
    dict(case_row='0', c0_check_1='case_1', c0_check_2='case_1'),
    dict(c0_check_1='case_2'), dict(case_row='0', c1_check_1='case_2'), dict(case_row='0', c0_check_50='case_1'),
])
def test_invalid_case_selection_is_rejected(bad):
    with pytest.raises(ValueError):
        editor.parse_fields(manual() | bad)


def test_maximum_native_selection_form_fits_scoped_http_limit(auto_editor):
    browser, options, _ = auto_editor
    options[:] = [f'case_{n+1}' for n in range(50)]
    server = CoursePortal({}, b'w' * 32, WEB, 'https://grade.example.edu:20000', instructor=browser.web)
    form = dict(csrf=browser.csrf, row_count='50', guided='yes', version='1', name='기준', maximum='50',
                case_row='49', change='finish_cases_49')
    form.update({f'c{i}_{field}': '' for i in range(50) for field in editor.FIELDS})
    form.update({f'c{i}_cases': ','.join(options) for i in range(49)})
    form.update({f'c49_check_{i}': value for i, value in enumerate(options)})
    assert len(form) == 407
    with serving(server, WEB) as host:
        status, _, body = send(host, PREVIEW, urlencode(form).encode(),
                               'application/x-www-form-urlencoded', browser=browser)
    assert status == 200 and 'name="c49_cases"' in body.decode()
    assert body.decode().count('selected>자동 평가 · 전체 검사 50개') == 50
