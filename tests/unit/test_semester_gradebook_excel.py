"""The semester grade sheet must survive the same import path used by instructors."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook
import pytest

from autograde import gradebook_excel as excel
from autograde.course_gradebook import CourseGradebook
from autograde.semester_results import select_assignments, semester_csv, semester_report
from test_semester_results import COURSE, NOW, offering, release, submit


def sample(titles=('실습',), keys=('0001',), value=0):
    return {'assignments': [{'title': title} for title in titles], 'students': [
        {'student_key': key, 'name': 'Private name', 'active': True,
         'cells': [{'score': value, 'submission_id': 'private-submission'} for _ in titles],
         'total': None if value is None else value * len(titles)} for key in keys]}


@pytest.mark.parametrize('policy,score', [('latest', 0), ('best', 8)])
def test_real_scoped_report_roundtrips_to_unpublished_gradebook_without_former_students(offering, policy, score):
    state, first, second, original = offering
    submit(state, first, 'old', score=8)
    submit(state, first, 'latest', score=0)
    submit(state, second, 'former', score=10)
    release(state, original, assignment_id='lab02', assignment_key='lab02', title='선택에서 제외')
    with state._write() as db:
        db.execute('UPDATE platform_enrollments SET active=0 WHERE course_key=? AND student_id=?',
                   (COURSE, second.student.id))
    third = state.upsert_local_student(student_key='00000000000000000003', auth_subject='school:third', at=NOW)
    state.upsert_enrollment(student_id=third.id, course_key=COURSE, at=NOW)
    report = select_assignments(semester_report(state, COURSE, policy=policy), [original.assignment_key])
    before = semester_csv(report)
    assert b'0002,' in before
    data = excel.semester_workbook(report)
    assert semester_csv(report) == before
    book = CourseGradebook(state)
    draft = book.import_workbook(COURSE, data, '학기 과제 정산.xlsx')
    assert draft['status'] == 'draft' and not draft['selected_columns']
    assert book.current_for_instructor(COURSE) is None
    assert [column['label'] for column in draft['columns']] == [original.title, '총점']
    assert draft['matched_count'] == 2 and not draft['unmatched_keys'] and not draft['missing_student_count']
    assert {row['student_key']: row['values'] for row in draft['rows']} == {
        '0001': {'column_2': score, 'column_3': score},
        '00000000000000000003': {'column_2': None, 'column_3': None}}


def test_literal_student_ids_and_headers_and_no_private_metadata():
    keys = ('=1+2', '001', '00012345678901234567', '01-03', '#REF!', '한글 학번')
    titles = ('=1+2', '#N/A', '@점수', '+점수', '-점수', '파이썬 실습')
    report = sample(titles, keys, value=3.25)
    original = deepcopy(report)
    data = excel.semester_workbook(report)
    assert report == original
    with ZipFile(BytesIO(data)) as archive:
        xml = archive.read('xl/worksheets/sheet1.xml')
        assert b'private-submission' not in xml and b'Private name' not in xml and b'<f>' not in xml
    book = load_workbook(BytesIO(data), data_only=False)
    sheet = book.active
    assert sheet.freeze_panes == 'B2' and sheet.auto_filter.ref == 'A1:H7'
    assert [cell.value for cell in sheet[1]] == ['학번', *titles, '총점']
    assert all(cell.data_type == 's' for cell in sheet[1])
    for index, key in enumerate(keys, 2):
        cell = sheet.cell(index, 1)
        assert cell.data_type == 's' and cell.number_format == '@' and cell.value == key
        assert all(score.data_type == 'n' for score in sheet[index][1:])
        assert sheet.cell(index, 8).value == 19.5
    book.close()
    parsed = excel.parse_workbook(data, '학기.xlsx')
    assert [row['student_key'] for row in parsed['rows']] == list(keys)


def test_headers_remain_unique_after_whitespace_normalization_and_length_limit():
    long_title = '한' * 200
    titles = [' 학번 ', '총점', '이름', '실습   일지', '실습 일지 (2)', '실습\n일지', long_title, long_title, long_title + '2']
    parsed = excel.parse_workbook(excel.semester_workbook(sample(titles)), 'semester.xlsx')
    headers = [column['label'] for column in parsed['columns']]
    assert headers[:6] == ['학번 (2)', '총점 (2)', '이름 (2)', '실습 일지', '실습 일지 (2)', '실습 일지 (3)']
    assert headers[-1] == '총점'
    assert len(set(headers)) == len(titles) + 1 and all(0 < len(name) <= 120 for name in headers)


def test_one_hundred_score_columns_including_total_and_all_blanks_survive_import():
    parsed = excel.parse_workbook(excel.semester_workbook(sample(['실습'] * 99, value=None)), 'semester.xlsx')
    assert len(parsed['columns']) == 100
    assert parsed['columns'][-2]['label'] == '실습 (99)'
    assert list(parsed['rows'][0]['values'].values()) == [None] * 100


def test_forty_student_class_and_ten_assignments_roundtrip_without_shifting_grades():
    keys = [f'{index:08}' for index in range(40)]
    report = sample([f'실습 {number + 1}' for number in range(10)], keys)
    for index, row in enumerate(report['students']):
        for number, cell in enumerate(row['cells']):
            cell['score'] = index + number
        if index % 3:
            row['total'] = 10 * index + 45
        else:
            row['cells'][index % 10]['score'] = row['total'] = None
    parsed = excel.parse_workbook(excel.semester_workbook(report), '성적표.xlsx')
    assert [entry['student_key'] for entry in parsed['rows']] == keys
    for source, entry in zip(report['students'], parsed['rows'], strict=True):
        assert list(entry['values'].values()) == [cell['score'] for cell in source['cells']] + [source['total']]


def test_no_active_student_cannot_export_former_students_or_template_samples():
    report = sample()
    report['students'][0]['active'] = False
    with pytest.raises(excel.GradebookFormatError, match='현재 수강생'):
        excel.semester_workbook(report)


@pytest.mark.parametrize('report,match', [
    (sample(titles=[]), '과제'),
    (sample(titles=['실습'] * 100), '99개'),
    (sample(titles=['  ']), '제목'),
    (sample(titles=['실습\x01']), '제어 문자'),
    (sample(keys=[]), '수강생'),
    (sample(keys=['0', '0']), '중복'),
    (sample(keys=[' 001']), '공백'),
    (sample(keys=['1' * 256]), '학번'),
    (sample(keys=['00\uffff']), '엑셀'),
    (sample(value=0.1 + 0.2), '점수가 달라'),
])
def test_rejects_invalid_or_lossy_workbooks(report, match):
    with pytest.raises(excel.GradebookFormatError, match=match):
        excel.semester_workbook(report)


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -1, True, '=10+20'])
def test_non_numeric_and_invalid_scores_cannot_become_text_or_formulas(value):
    report = sample()
    report['students'][0]['cells'][0]['score'] = value
    with pytest.raises(excel.GradebookFormatError, match='B2'):
        excel.semester_workbook(report)


def test_fails_closed_on_mismatched_report_or_import_limit(monkeypatch):
    report = sample()
    report['students'][0]['cells'].clear()
    with pytest.raises(excel.GradebookFormatError, match='점수 열'):
        excel.semester_workbook(report)
    with pytest.raises(excel.GradebookFormatError, match='5,000'):
        excel.semester_workbook(sample(keys=['0001'] * 5001))
    monkeypatch.setattr(excel, 'MAX_UPLOAD_BYTES', 100)
    with pytest.raises(excel.GradebookFormatError, match='엑셀 파일'):
        excel.semester_workbook(sample())


@pytest.mark.parametrize('change, message', [('header', '항목'), ('missing', '학생 수'), ('identity', '학번'),
                                            ('score', 'B2'), ('total', 'C2')])
def test_never_serves_a_changed_import_preview(monkeypatch, change, message):
    real_parse = excel.parse_workbook

    def changed(data, filename):
        result = real_parse(data, filename)
        if change == 'header':
            result['columns'][0]['label'] = '다른 과제'
        elif change == 'missing':
            result['rows'].pop()
        elif change == 'identity':
            result['rows'][0]['student_key'] = '1'
        else:
            result['rows'][0]['values']['column_2' if change == 'score' else 'column_3'] = 10
        return result

    monkeypatch.setattr(excel, 'parse_workbook', changed)
    with pytest.raises(excel.GradebookFormatError, match=message):
        excel.semester_workbook(sample())
