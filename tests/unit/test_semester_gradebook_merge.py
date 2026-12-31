"""Direct semester publication must preserve workbook columns and pin student identity."""
from copy import deepcopy

import pytest

from autograde.semester_gradebook import merge_scores
from autograde.semester_results import semester_report
from test_semester_results import COURSE, offering, submit


def sample(keys=('a', 'b'), points=(0, 7), title='반복문'):
    cells = [dict(assignment_key=k, score=v) for k, v in zip(keys, points, strict=True)]
    return dict(course_key=COURSE, assignments=[dict(assignment_key=k, title=title) for k in keys],
                students=[dict(active=True, student_id=10, student_key='0001', cells=cells,
                               total=None if None in points else sum(points))])


def published(plan):
    return dict(plan, course_key=COURSE, status='published')


def workbook():
    return published(dict(title='1학기 성적', columns=[
        dict(key='column_1', label='총점'), dict(key='column_2', label='반복문'),
        dict(key='column_4', label='실습 합계')],
        selected_columns=['column_1', 'column_4'], rows=[
            dict(student_id=10, student_key='0001', matched=True, source_row=4,
                 values=dict(column_1=90, column_2='비공개', column_4=28))]))


def test_real_report_excludes_former_students_and_preserves_blank_vs_zero(offering):
    state, first, second, assignment = offering
    submit(state, first, 'zero', score=0)
    report = semester_report(state, COURSE)
    before = deepcopy(report)
    plan = merge_scores(report, None)
    assert report == before
    assert plan['added_labels'] == [assignment.title, '실습 합계']
    assert plan['selected_columns'] == ['column_2', 'column_3']
    a, b = plan['rows']
    assert a == dict(student_key='0001', student_id=first.student.id, values={'column_2': 0, 'column_3': 0},
                     source_row=2, matched=True)
    assert b['values'] == {'column_2': None, 'column_3': None}
    submit(state, second, 'former', score=5)
    with state._write() as db:
        db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=? AND student_id=?',
                   (COURSE, second.student.id))
    later = semester_report(state, COURSE)
    assert len(later['students']) == 2
    assert merge_scores(later, None)['rows'] == [a]
    with pytest.raises(ValueError, match='수강 명단'):
        merge_scores(later, published(plan))


def test_preserves_private_values_and_published_title_resolves_collisions_adds_new_students():
    book = workbook()
    before = deepcopy(book)
    report = sample()
    report['students'].insert(0, dict(report['students'][0], student_id=11, student_key='1'))
    plan = merge_scores(report, book)
    assert book == before
    assert plan['title'] == book['title']
    assert plan['columns'][:3] == book['columns']
    assert plan['added_labels'] == ['반복문 (2)', '반복문 (3)', '실습 합계 (2)']
    assert plan['selected_columns'] == ['column_1', 'column_4', 'column_3', 'column_5', 'column_6']
    a, b = plan['rows']
    assert (a['student_key'], a['source_row'], b['student_key'], b['source_row']) == ('0001', 4, '1', 5)
    assert a['values'] == dict(column_1=90, column_2='비공개', column_3=0, column_4=28, column_5=7, column_6=7)
    assert b['values'] == dict(column_1=None, column_2=None, column_3=0, column_4=None, column_5=7, column_6=7)


def test_republish_uses_keys_persists_hidden_columns_and_refreshes_existing_details_in_total_mode():
    initial = published(merge_scores(sample(), workbook()))
    initial['selected_columns'].remove('column_3')
    before = deepcopy(initial)
    report = sample(('b', 'a'), (5, None), '새 제목')
    plan = merge_scores(report, initial, mode='total')
    assert initial == before
    assert plan['added_labels'] == []
    assert plan['updated_labels'] == ['반복문 (3)', '반복문 (2)', '실습 합계 (2)']
    assert plan['columns'] == initial['columns']
    assert plan['selected_columns'] == initial['selected_columns']
    assert plan['rows'][0]['values'] == dict(column_1=90, column_2='비공개', column_3=None,
                                           column_4=28, column_5=5, column_6=None)


def test_whole_course_total_expands_to_include_new_week_without_replacing_teacher_columns():
    before = published(merge_scores(sample(), workbook()))
    next_week = sample(('a', 'b', 'c'), (1, 2, 3))
    updated = merge_scores(next_week, before)
    assert updated['added_labels'] == ['반복문 (4)']
    assert updated['columns'][5]['assignment_keys'] == ['a', 'b', 'c']
    assert before['columns'][5]['assignment_keys'] == ['a', 'b']
    assert updated['rows'][0]['values']['column_6'] == 6
    assert updated['rows'][0]['values']['column_4'] == 28
    with pytest.raises(ValueError, match='겹칩니다'):
        merge_scores(dict(next_week, all_assignment_keys=['a', 'b', 'c', 'd']), before)
    for part in (sample(), sample(('c',), (3,))):
        with pytest.raises(ValueError, match='전체 과제'):
            merge_scores(dict(part, all_assignment_keys=['a', 'b', 'c']), before)


def test_separate_subtotals_may_coexist_but_overlaps_are_blocked():
    full = ['a', 'b', 'c']
    first = dict(sample(), all_assignment_keys=full)
    second = dict(sample(('c',), (3,)), all_assignment_keys=full)
    a = merge_scores(first, None, mode='total')
    assert a['added_labels'] == ['실습 소계 · 반복문 외 1개']
    assert a['columns'][0]['assignment_keys'] == ['a', 'b']
    b = merge_scores(second, published(a), mode='total')
    assert b['added_labels'] == ['실습 소계 · 반복문']
    c = merge_scores(first, published(b))
    assert c['updated_labels'] == a['added_labels']
    assert c['added_labels'] == ['반복문', '반복문 (2)']
    assert c['rows'][0]['values'] == dict(column_2=7, column_3=3, column_4=0, column_5=7)
    for keys in (('b',), ('a', 'c'), full):
        with pytest.raises(ValueError, match='겹칩니다'):
            merge_scores(dict(sample(keys, [1] * len(keys)), all_assignment_keys=full), published(c))


@pytest.mark.parametrize('changes', [dict(student_key='1'), dict(student_id=11), dict(student_id=True),
                                     dict(student_id=None), dict(matched=False), dict(values={})])
def test_misbound_or_incomplete_workbook_is_never_merged(changes):
    book = workbook()
    book['rows'][0].update(changes)
    with pytest.raises(ValueError):
        merge_scores(sample(), book)


@pytest.mark.parametrize('changes', [dict(student_id=11), dict(student_key='2'), dict(active=False)])
def test_duplicate_student_number_or_identity_is_rejected(changes):
    report = sample()
    report['students'].append(dict(report['students'][0], **changes))
    with pytest.raises(ValueError, match='학번'):
        merge_scores(report, None)


@pytest.mark.parametrize('bad_score', [True, -1, float('inf'), float('nan'), '8'])
def test_bad_cell_is_not_published_even_in_total_mode(bad_score):
    report = sample()
    report['students'][0]['cells'][0]['score'] = bad_score
    with pytest.raises(ValueError):
        merge_scores(report, None, mode='total')


def test_rejects_other_course_drafts_duplicate_assignments_incorrect_totals_and_cell_order():
    for bad_book in (dict(workbook(), course_key='other'), dict(workbook(), status='draft')):
        with pytest.raises(ValueError):
            merge_scores(sample(), bad_book)
    report = sample()
    report['students'][0]['total'] = 10
    swapped = sample()
    swapped['students'][0]['cells'].reverse()
    too_high = sample()
    too_high['students'][0]['cells'][1]['max_score'] = 5
    blank_title = sample(title=' ')
    for bad_report in (report, swapped, too_high, blank_title, sample(('a', 'a'))):
        with pytest.raises(ValueError):
            merge_scores(bad_report, None)
    with pytest.raises(ValueError):
        merge_scores(sample(), None, mode='other')


def test_student_and_column_limits_and_truncated_names():
    report = sample()
    original = report['students'][0]
    report['students'] = [dict(original, student_id=i, student_key=str(i)) for i in range(1, 5002)]
    with pytest.raises(ValueError, match='5,000'):
        merge_scores(report, None)
    report['students'].pop()
    assert len(merge_scores(report, None)['rows']) == 5000
    wide = sample([str(i) for i in range(99)], [0] * 99, '실습' * 100)
    labels = merge_scores(wide, None)['added_labels']
    assert len(set(labels)) == 100
    assert max(map(len, labels)) == 120
    with pytest.raises(ValueError, match='100'):
        merge_scores(wide, workbook())
    assert merge_scores(wide, workbook(), mode='total')['added_labels'] == ['실습 합계 (2)']
