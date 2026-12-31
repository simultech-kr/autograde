from io import BytesIO
import re
from zipfile import ZipFile, ZIP_DEFLATED

from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
import pytest

from autograde.gradebook_excel import GradebookFormatError, parse_workbook, template_bytes


def excel(rows, setup=None):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '성적'
    for row in rows:
        sheet.append(row)
    if setup:
        setup(workbook)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def change_package(data, edit, extra=()):
    output = BytesIO()
    with ZipFile(BytesIO(data)) as source, ZipFile(output, 'w', ZIP_DEFLATED) as target:
        for name in source.namelist():
            target.writestr(name, edit(name, source.read(name)))
        for name, value in extra:
            target.writestr(name, value)
    return output.getvalue()


def cache_formula(data, number):
    def edit(name, value):
        if name != 'xl/worksheets/sheet1.xml':
            return value
        return re.sub(rb'<v(?:\s*/>|></v>)', f'<v>{number}</v>'.encode(), value)
    return change_package(data, edit)


def test_zero_blank_decimal_text_and_leading_zero_id_are_distinct():
    parsed = parse_workbook(excel([['학번', '중간', '기말', '출석', '피드백'], ['001234', 0, None, 9.5, '수정 <필요>']]), 'grades.xlsx')
    assert parsed['rows'] == [{'student_key': '001234', 'source_row': 2,
        'values': {'column_2': 0, 'column_3': None, 'column_4': 9.5, 'column_5': '수정 <필요>'}}]
    assert parsed['columns'][-1]['label'] == '피드백'


def test_student_id_column_can_be_selected_and_numeric_zero_format_is_preserved():
    data = excel([['중간', 'Student ID', '기말'], [50, 1234, 60]],
                 lambda workbook: setattr(workbook.active['B2'], 'number_format', '000000'))
    result = parse_workbook(data, 'test.xlsx', student_column='Student ID')
    assert result['rows'][0]['student_key'] == '001234'
    assert result['columns'] == [{'key': 'column_1', 'label': '중간'}, {'key': 'column_3', 'label': '기말'}]


def test_alternative_students_in_columns_transposes_consistently():
    rows = [['학번', '중간', '기말'], ['001', 0, 80], ['002', 20, None]]
    transposed = [list(row) for row in zip(*rows)]
    first = parse_workbook(excel(rows), 'test.xlsx')
    second = parse_workbook(excel(transposed), 'test.xlsx', orientation='columns')
    assert second['columns'] == first['columns']
    assert second['rows'] == first['rows']


def test_sheet_selection_uses_only_selected_data():
    def add(workbook):
        sheet = workbook.create_sheet('기말')
        sheet.append(['학번', '기말'])
        sheet.append(['002', 70])
    data = excel([['학번', '중간'], ['001', 30]], add)
    result = parse_workbook(data, 'test.xlsx', sheet_name='기말')
    assert result['sheet_name'] == '기말' and result['rows'][0]['student_key'] == '002'
    with pytest.raises(GradebookFormatError, match='시트'):
        parse_workbook(data, 'test.xlsx', sheet_name='없는 시트')


@pytest.mark.parametrize('orientation', ['rows', 'columns'])
def test_only_selected_worksheet_has_grade_table_limits(orientation):
    def add(workbook):
        cover = workbook.create_sheet('표지', 0)
        cover.merge_cells('A1:D1')
        cover['A1'] = '수업 안내'
        notes = workbook.create_sheet('참고')
        notes['A5002'] = '참고 문헌'
    table = [['학번', '기말'], ['002', 70]]
    data = excel(table if orientation == 'rows' else zip(*table), add)
    parsed = parse_workbook(data, 'test.xlsx', sheet_name='성적', orientation=orientation)
    assert parsed['sheet_name'] == '성적'
    assert parsed['rows'][0]['values'] == {'column_2': 70}
    with pytest.raises(GradebookFormatError, match='표지.*병합.*시트 이름'):
        parse_workbook(data, 'test.xlsx', orientation=orientation)
    with pytest.raises(GradebookFormatError, match='참고.*5,000'):
        parse_workbook(data, 'test.xlsx', sheet_name='참고', orientation=orientation)


def test_default_worksheet_skips_hidden_sheets_and_chart_tabs():
    def add(workbook):
        chart = BarChart()
        chart.add_data(Reference(workbook['성적'], min_col=2, min_row=2, max_row=2))
        workbook.create_chartsheet('추세', 0).add_chart(chart)
        for state in ('hidden', 'veryHidden'):
            other = workbook.create_sheet(state, 0)
            other.append(['학번', '기말'])
            other.append(['001', 10])
            other.sheet_state = state
    data = excel([['학번', '기말'], ['002', 70]], add)
    parsed = parse_workbook(data, 'test.xlsx')
    assert parsed['sheet_name'] == '성적' and parsed['sheet_names'] == ['성적']
    assert parsed['rows'][0]['student_key'] == '002'
    for name in ('hidden', 'veryHidden', '추세'):
        with pytest.raises(GradebookFormatError, match='표시된 워크시트'):
            parse_workbook(data, 'test.xlsx', sheet_name=name)


def test_unselected_sheet_still_requires_complete_safe_xml():
    def add(workbook):
        workbook.create_sheet('표지').merge_cells('A1:D1')
    data = excel([['학번', '기말'], ['002', 70]], add)
    for xml in (b'<!DOCTYPE a [<!ENTITY x "expanded">]><a>&x;</a>',
                b'<worksheet><mergeCell ref="A1:D1"/><unclosed></worksheet>'):
        invalid = change_package(data, lambda name, value: xml if name == 'xl/worksheets/sheet2.xml' else value)
        with pytest.raises(GradebookFormatError, match='읽을 수'):
            parse_workbook(invalid, 'test.xlsx', sheet_name='성적')


def test_distant_blank_row_is_bounded_before_materializing_the_table():
    data = excel([['학번', '점수'], ['001', 50]])
    far = change_package(data, lambda name, value: value.replace(
        b'</sheetData>', b'<row r="1048576"/></sheetData>') if name == 'xl/worksheets/sheet1.xml' else value)
    with pytest.raises(GradebookFormatError, match='5,000'):
        parse_workbook(far, 'test.xlsx')


@pytest.mark.parametrize('orientation', ['rows', 'columns'])
def test_percent_scores_preserve_display_rounding_precision_and_original_units(orientation):
    def style(workbook):
        for index, fmt in enumerate(('0%', '0.0%', '0.00%', '0.000%', '0%', '0%', '0%'), 2):
            row, column = (2, index) if orientation == 'rows' else (index, 2)
            workbook.active.cell(row, column).number_format = fmt
    rows = [['학번', '출석', '중간', '기말', '진척', '추가', '비고', '미입력', '원점수'],
            ['001', 0.945, 0.8, 0.95555, 0, 1.1, '미응시', None, 0.75]]
    data = excel(rows if orientation == 'rows' else zip(*rows), style)
    result = parse_workbook(data, 'test.xlsx', orientation=orientation)
    assert result['rows'][0]['values'] == {
        'column_2': '95%', 'column_3': '80.0%', 'column_4': '95.56%', 'column_5': '0.000%',
        'column_6': '110%', 'column_7': '미응시', 'column_8': None, 'column_9': 0.75}


def test_cached_formula_percent_uses_saved_value_and_original_cell_style():
    data = excel([['학번', '출석'], ['001', '=1/2']],
                 lambda book: setattr(book.active['B2'], 'number_format', '0.00%'))
    with pytest.raises(GradebookFormatError, match='B2.*계산 결과'):
        parse_workbook(data, 'test.xlsx')
    cached = cache_formula(data, 0.812)
    assert parse_workbook(cached, 'test.xlsx')['rows'][0]['values'] == {'column_2': '81.20%'}


@pytest.mark.parametrize('fmt', ['0.0#%', '0.0%;[Red](0.0%)', '0"%"', '0.0000000000000000%'])
def test_custom_percent_errors_identify_source_cell_in_transposed_table(fmt):
    data = excel([['학번', '001', '002'], ['출석', 1, 0.8]],
                 lambda book: setattr(book.active['C2'], 'number_format', fmt))
    with pytest.raises(GradebookFormatError, match='C2.*백분율.*0.00%.*텍스트'):
        parse_workbook(data, 'test.xlsx', orientation='columns')


def test_numeric_percent_student_id_is_never_reinterpreted_as_text():
    data = excel([['출석', '학번'], [80, 1]],
                 lambda book: setattr(book.active['B2'], 'number_format', '0%'))
    with pytest.raises(GradebookFormatError, match='B2.*학번.*백분율.*텍스트'):
        parse_workbook(data, 'test.xlsx')


@pytest.mark.parametrize('rows,match', [
    ([['학번', '중간'], ['001', 1], ['001', 2]], '중복'),
    ([['학번', '중간', '중간'], ['001', 1, 2]], '중복'),
    ([['이름', '중간'], ['홍길동', 1]], '학번 열'),
    ([['학번', None], ['001', 1]], '머리글'),
    ([['학번', '중간'], [None, 1]], 'A2.*학번'),
    ([['학번', '중간']], '학생 1명'),
    ([['학번', '중간'], [1.5, 10]], '텍스트'),
    ([['학번', '중간'], [1234567890123456, 10]], '텍스트'),
    ([['학번', '중간'], ['001', '#DIV/0!']], '오류 값'),
])
def test_actionable_header_and_row_validation(rows, match):
    with pytest.raises(GradebookFormatError, match=match):
        parse_workbook(excel(rows), 'test.xlsx')


def test_formula_requires_saved_value_and_does_not_execute_it():
    data = excel([['학번', '중간'], ['001', '=SUM(1,2)']])
    with pytest.raises(GradebookFormatError, match='B2.*계산 결과'):
        parse_workbook(data, 'test.xlsx')
    cached = cache_formula(data, 3)
    assert parse_workbook(cached, 'test.xlsx')['rows'][0]['values']['column_2'] == 3


@pytest.mark.parametrize('filename', ['grades.xls', 'grades.xlsm', 'grades.zip'])
def test_only_xlsx_extension(filename):
    with pytest.raises(GradebookFormatError, match='xlsx'):
        parse_workbook(template_bytes(), filename)


def test_no_entities_macros_or_external_workbooks():
    data = template_bytes()
    for extra in [('xl/vbaProject.bin', b'macro'), ('xl/externalLinks/externalLink1.xml', b'<test/>')]:
        with pytest.raises(GradebookFormatError, match='매크로'):
            parse_workbook(change_package(data, lambda name, value: value, [extra]), 'test.xlsx')
    hostile = change_package(data, lambda name, value: b'<!DOCTYPE a [<!ENTITY x "expanded">]><a>&x;</a>' if name == 'xl/workbook.xml' else value)
    with pytest.raises(GradebookFormatError, match='읽을 수'):
        parse_workbook(hostile, 'test.xlsx')


def test_cell_limits_merged_cells_and_fake_dimensions_are_handled():
    data = excel([['학번', '점수'], ['001', 50]])
    fake = change_package(data, lambda name, value: value.replace(b'ref="A1:B2"', b'ref="A1:XFD1048576"')
                          if name == 'xl/worksheets/sheet1.xml' else value)
    assert len(parse_workbook(fake, 'test.xlsx')['rows']) == 1
    far = excel([['학번', '점수'], ['001', 50]], lambda workbook: setattr(workbook.active['A5002'], 'value', '999'))
    with pytest.raises(GradebookFormatError, match='5,000'):
        parse_workbook(far, 'test.xlsx')
    merged = excel([['학번', '점수'], ['001', 50]], lambda workbook: workbook.active.merge_cells('B2:C2'))
    with pytest.raises(GradebookFormatError, match='병합'):
        parse_workbook(merged, 'test.xlsx')


def test_template_contains_only_supplied_ids_and_blank_scores():
    result = parse_workbook(template_bytes(['0001', '0002']), 'template.xlsx')
    assert [row['student_key'] for row in result['rows']] == ['0001', '0002']
    assert all(value is None for row in result['rows'] for value in row['values'].values())


def test_template_student_identifier_is_text_even_when_it_starts_with_equals():
    workbook = load_workbook(BytesIO(template_bytes(['=1+1'])), data_only=False)
    assert workbook.active['A2'].value == '=1+1' and workbook.active['A2'].data_type == 's'
    workbook.close()
