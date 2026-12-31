"""Bounded XLSX parsing for instructor-authored, student-keyed grade sheets.

Formulae are never executed. Only Excel's saved result is read, and the upload
must be saved with calculated values before an uncached formula can be imported.
"""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal, ROUND_HALF_UP, localcontext
from io import BytesIO
import math
import re
from zipfile import BadZipFile, ZipFile

from defusedxml.ElementTree import iterparse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 40 * 1024 * 1024
MAX_STUDENTS = 5000
MAX_COLUMNS = 100
MAX_VALUE_LENGTH = 2000
_HEADER_LENGTH = 120


class GradebookFormatError(ValueError):
    pass


def _text(value, label, limit=_HEADER_LENGTH):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise GradebookFormatError(f'{label}: 1~{limit}자의 내용을 입력하세요.')
    value = value.strip()
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise GradebookFormatError(f'{label}: 줄바꿈이나 제어 문자를 제거하세요.')
    return value


def _validate_xml(stream, orientation):
    """Fully parse every part, deferring any grade-table issue until sheet selection."""
    row_limit, column_limit = ((MAX_STUDENTS + 1, MAX_COLUMNS + 1)
                               if orientation == 'rows' else (MAX_COLUMNS + 1, MAX_STUDENTS + 1))
    too_large = (f'최대 학생 {MAX_STUDENTS:,}명, 점수 항목 {MAX_COLUMNS}개까지 올릴 수 있습니다. '
                 '불필요한 먼 셀을 지워 주세요.')
    problem = None
    last_row = cells_in_row = 0
    for _event, node in iterparse(stream, events=('end',)):
        if problem is None:
            tag = node.tag.rsplit('}', 1)[-1]
            try:
                if tag == 'mergeCell':
                    problem = '병합된 셀이 있습니다. 학번·점수 표의 셀 병합을 해제한 뒤 다시 올려 주세요.'
                elif tag == 'row':
                    # A distant empty row can generate a large gap even with no cell references.
                    row = int(node.attrib.get('r', last_row + 1))
                    if row <= last_row:
                        problem = '행 위치가 올바르지 않습니다.'
                    elif row > row_limit:
                        problem = too_large
                    last_row, cells_in_row = row, 0
                elif tag == 'c':
                    reference = node.attrib.get('r', '')
                    if not re.fullmatch(r'[A-Za-z]{1,3}[1-9][0-9]{0,6}', reference):
                        raise ValueError
                    row, column = coordinate_to_tuple(reference)
                    cells_in_row += 1
                    if row > row_limit or column > column_limit or cells_in_row > column_limit:
                        problem = too_large
            except ValueError:
                problem = '셀 위치가 올바르지 않습니다.'
        node.clear()
    return problem


def _validate_package(data, filename, orientation):
    if not isinstance(filename, str) or not filename.lower().endswith('.xlsx'):
        raise GradebookFormatError('Excel 통합 문서(.xlsx)를 올려 주세요. .xls·.xlsm 파일은 .xlsx로 저장한 뒤 올리세요.')
    if not isinstance(data, bytes) or not data or len(data) > MAX_UPLOAD_BYTES:
        raise GradebookFormatError('엑셀 파일은 비어 있지 않은 5 MB 이하의 .xlsx 파일이어야 합니다.')
    if orientation not in {'rows', 'columns'}:
        raise GradebookFormatError('학생 배치를 행 또는 열로 선택하세요.')
    try:
        with ZipFile(BytesIO(data)) as package:
            entries = package.infolist()
            if len(entries) > 2000 or len({item.filename for item in entries}) != len(entries):
                raise GradebookFormatError('엑셀 내부 파일 구성이 너무 크거나 중복되었습니다. 새 통합 문서로 저장해 주세요.')
            if sum(item.file_size for item in entries) > MAX_EXPANDED_BYTES:
                raise GradebookFormatError('엑셀 내부 데이터가 너무 큽니다. 점수 시트만 새 파일에 복사해 주세요.')
            required = {'[Content_Types].xml', 'xl/workbook.xml', 'xl/_rels/workbook.xml.rels'}
            if not required.issubset({item.filename for item in entries}):
                raise GradebookFormatError('올바른 .xlsx 통합 문서가 아닙니다.')
            problems = {}
            for item in entries:
                name = item.filename.lower()
                if item.flag_bits & 1 or 'vbaproject' in name or name.startswith('xl/externallinks/'):
                    raise GradebookFormatError('암호화·매크로·외부 통합 문서 연결이 없는 .xlsx 파일을 사용하세요.')
                if item.filename.startswith('/') or '..' in item.filename.split('/'):
                    raise GradebookFormatError('올바른 .xlsx 내부 경로가 아닙니다.')
                # Parse every XML document with entity expansion prohibited. This
                # also bounds work before openpyxl loads shared strings/styles.
                if not name.endswith(('.xml', '.rels')):
                    continue
                with package.open(item) as stream:
                    problems[item.filename] = _validate_xml(stream, orientation)
            return problems
    except GradebookFormatError:
        raise
    except Exception as error:
        raise GradebookFormatError('엑셀 파일을 읽을 수 없습니다. Excel에서 새 .xlsx 파일로 저장한 뒤 다시 올려 주세요.') from error


def _value(cell, saved):
    value = saved.value if cell.data_type == 'f' else cell.value
    if cell.data_type == 'f' and value is None:
        raise GradebookFormatError(f'{cell.coordinate}: 수식 계산 결과가 없습니다. Excel에서 계산한 뒤 저장하거나 값으로 붙여 넣어 주세요.')
    if cell.data_type == 'e' or saved.data_type == 'e':
        raise GradebookFormatError(f'{cell.coordinate}: 엑셀 오류 값을 수정해 주세요.')
    if value is None:
        return None
    if isinstance(value, bool):
        return 'TRUE' if value else 'FALSE'
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise GradebookFormatError(f'{cell.coordinate}: 유효한 숫자를 입력하세요.')
        return value
    if isinstance(value, str):
        value = value.strip()
        if len(value) > MAX_VALUE_LENGTH or any(ord(char) < 32 and char not in '\n\t' or ord(char) == 127 for char in value):
            raise GradebookFormatError(f'{cell.coordinate}: 내용은 제어 문자 없이 {MAX_VALUE_LENGTH:,}자 이내로 입력하세요.')
        return value or None
    raise GradebookFormatError(f'{cell.coordinate}: 숫자 또는 문자를 입력하세요.')


def _student_key(value, cell, fallback):
    location = getattr(cell, 'coordinate', fallback)
    if value is None or cell is None:
        raise GradebookFormatError(f'{location}: 학번이 비어 있습니다. 학번을 입력하거나 해당 학생을 지워 주세요.')
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if '%' in (cell.number_format or ''):
            raise GradebookFormatError(f'{location}: 학번에는 백분율 서식을 사용할 수 없습니다. 학번을 텍스트로 입력하세요.')
        if value < 0 or int(value) != value or value >= 10 ** 15:
            raise GradebookFormatError(f'{location}: 학번은 텍스트 형식으로 입력하세요.')
        digits = str(int(value))
        # Preserve explicit leading zero formatting, without guessing an ID.
        if re.fullmatch(r'0{1,32}', cell.number_format or ''):
            digits = digits.zfill(len(cell.number_format))
        return digits
    return _text(value, f'{location} 학번', 255)


def _score_value(value, cell):
    if not isinstance(value, (int, float)):
        return value
    style = cell.number_format or ''
    if '%' not in style:
        return value
    match = re.fullmatch(r'0(?:\.(0{1,15}))?%', style)
    if not match:
        raise GradebookFormatError(
            f'{cell.coordinate}: 지원하지 않는 백분율 서식입니다. 0%, 0.0%, 0.00% 등 고정 소수점 서식을 사용하거나 '
            '표시할 값을 텍스트로 입력하세요.')
    places = len(match.group(1) or '')
    # Decimal formatting scales by 100 and rounds ties away from zero like Excel.
    with localcontext() as context:
        context.rounding = ROUND_HALF_UP
        return format(Decimal(str(value)), f'.{places}%')


def parse_workbook(data, filename, *, orientation='rows', sheet_name='', student_column='학번'):
    problems = _validate_package(data, filename, orientation)
    workbook = saved = None
    try:
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        visible = [sheet.title for sheet in workbook.worksheets if sheet.sheet_state == 'visible']
        if not visible or (sheet_name and sheet_name not in visible):
            raise GradebookFormatError('표시된 워크시트를 찾을 수 없습니다. 숨김을 해제하고 차트가 아닌 점수 시트 이름을 확인하세요.')
        selected = sheet_name or visible[0]
        sheet = workbook[selected]
        # The package part is determined by workbook relationships, not the tab number.
        problem = problems[sheet._worksheet_path]
        if problem:
            raise GradebookFormatError(f'“{selected}” 시트: {problem} 다른 표를 읽으려면 시트 이름을 지정하세요.')
        saved = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        cached = saved[selected]
        # Ignore forged or stale dimension metadata. Package cell coordinates
        # were bounded above; resetting prevents iterating a million empty rows.
        sheet.reset_dimensions()
        cached.reset_dimensions()
        cells, matrix = [], []
        for row, results in zip(sheet.iter_rows(), cached.iter_rows(), strict=True):
            cells.append(list(row))
            matrix.append([_value(cell, result) for cell, result in zip(row, results, strict=True)])
        if not cells:
            raise GradebookFormatError('시트가 비어 있습니다. 첫 행에 학번과 점수 항목을 입력하세요.')
        width = max(map(len, cells))
        for row, values in zip(cells, matrix):
            row.extend([None] * (width - len(row)))
            values.extend([None] * (width - len(values)))
        if orientation == 'columns':
            matrix = [list(row) for row in zip(*matrix)]
            cells = list(zip(*cells))
        while matrix and not any(value is not None for value in matrix[-1]):
            matrix.pop()
        while matrix and matrix[0] and not any(row[-1] is not None for row in matrix):
            for row in matrix:
                row.pop()
        if len(matrix) < 2 or len(matrix[0]) < 2:
            raise GradebookFormatError('학번과 점수 항목이 있는 머리글, 학생 1명 이상의 내용을 입력하세요.')
        headers = [_text(value, f'머리글 {index + 1}') for index, value in enumerate(matrix[0])]
        if len(headers) != len(set(headers)):
            raise GradebookFormatError('중복된 열 제목이 있습니다. 점수 항목마다 다른 이름을 사용하세요.')
        student_column = _text(student_column, '학번 열 제목')
        if student_column not in headers:
            raise GradebookFormatError(f'첫 행에서 학번 열 “{student_column}”을 찾지 못했습니다. 열 제목을 확인하세요.')
        student_index = headers.index(student_column)
        columns = [{'key': f'column_{index + 1}', 'label': label} for index, label in enumerate(headers) if index != student_index]
        seen, rows = set(), []
        for row_number, values in enumerate(matrix[1:], 2):
            if not any(value is not None for value in values):
                continue
            location = (f'{get_column_letter(student_index + 1)}{row_number}' if orientation == 'rows'
                        else f'{get_column_letter(row_number)}{student_index + 1}')
            row_cells = cells[row_number - 1]
            key = _student_key(values[student_index], row_cells[student_index], location)
            if key in seen:
                raise GradebookFormatError(f'{location}: 학번 {key}가 중복되었습니다. 학생마다 하나의 항목만 남겨 주세요.')
            seen.add(key)
            rows.append({'student_key': key, 'source_row': row_number,
                         'values': {f'column_{index + 1}': _score_value(value, row_cells[index])
                                    for index, value in enumerate(values) if index != student_index}})
        if not rows:
            raise GradebookFormatError('학생 행이 없습니다. 학번과 점수를 입력하세요.')
        return {'sheet_name': selected, 'sheet_names': visible, 'columns': columns, 'rows': rows}
    except GradebookFormatError:
        raise
    except Exception as error:
        raise GradebookFormatError('엑셀 내용을 읽을 수 없습니다. 병합 셀을 해제하고 점수 표만 새 .xlsx에 복사해 주세요.') from error
    finally:
        if workbook is not None:
            workbook.close()
        if saved is not None:
            saved.close()


def _semester_headers(assignments):
    # Keep the score columns in report order. Excel stores literal strings so
    # there is no CSV apostrophe prefix. Reserve 이름 as in the existing CSV.
    if not assignments:
        raise GradebookFormatError('정산에 포함할 과제를 한 개 이상 선택하세요.')
    if len(assignments) + 1 > MAX_COLUMNS:
        raise GradebookFormatError(
            f'성적표는 총점 포함 {MAX_COLUMNS}개 항목까지 등록할 수 있습니다. '
            f'정산할 과제를 {MAX_COLUMNS - 1}개 이하로 선택하세요.')
    labels = []
    used = {'학번', '이름', '총점'}
    for index, assignment in enumerate(assignments, 1):
        title = assignment['title']
        if not isinstance(title, str) or not title.strip():
            raise GradebookFormatError(f'{index}번째 과제의 제목을 확인하세요.')
        title = ' '.join(title.split())
        occurrence = 1
        while True:
            suffix = '' if occurrence == 1 else f' ({occurrence})'
            limit = _HEADER_LENGTH - len(suffix)
            base = title if len(title) <= limit else title[:limit - 1].rstrip() + '…'
            label = base + suffix
            if label not in used:
                break
            occurrence += 1
        labels.append(_text(label, f'{index}번째 과제명'))
        used.add(label)
    return ['학번', *labels, '총점']


def _semester_sheet(headers, rows):
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.title = '성적'
        sheet.freeze_panes = 'B2'
        sheet.append(headers)
        for cell in sheet[1]:
            cell.data_type = 's'
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='2455A6')
            cell.alignment = Alignment(wrap_text=True, vertical='center')
            sheet.column_dimensions[cell.column_letter].width = min(44, max(16, len(cell.value) * 2 + 5))
        sheet.column_dimensions['A'].width = min(48, max(18, max(len(row[0]) for row in rows) + 6))
        for index, values in enumerate(rows, 2):
            sheet.append(values)
            key = sheet.cell(index, 1)
            key.data_type = 's'
            key.number_format = '@'
        sheet.auto_filter.ref = sheet.dimensions
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()
    finally:
        workbook.close()


def semester_workbook(report) -> bytes:
    """Produce a re-importable draft from the selected semester snapshot.

    CSV and ZIP retain former students with submissions. A gradebook can be
    published only for the active roster. Exclude names from public score fields.
    """
    headers = _semester_headers(report['assignments'])
    rows = []
    for student in report['students']:
        if not student['active']:
            continue
        if len(rows) >= MAX_STUDENTS:
            raise GradebookFormatError(f'성적표는 현재 수강생 {MAX_STUDENTS:,}명까지 등록할 수 있습니다.')
        key = _text(student['student_key'], '학번', 255)
        if key != student['student_key']:
            raise GradebookFormatError('학번 앞뒤에 공백이 있습니다. 수강 명단의 학번을 확인하세요.')
        values = [cell['score'] for cell in student['cells']] + [student['total']]
        if len(values) != len(headers) - 1:
            raise GradebookFormatError('정산 과제와 점수 열이 일치하지 않습니다. 정산 결과를 다시 확인하세요.')
        for column, value in enumerate(values, 2):
            if value is not None and (type(value) not in (float, int) or value < 0
                                      or (type(value) is float and not math.isfinite(value))):
                raise GradebookFormatError(f'{get_column_letter(column)}{len(rows) + 2}: 정산 점수를 확인하세요.')
        rows.append([key, *values])
    if not rows:
        raise GradebookFormatError('성적표를 만들 현재 수강생이 없습니다. 수강 명단을 확인하세요.')
    try:
        data = _semester_sheet(headers, rows)
    except (ValueError, OverflowError) as exc:
        raise GradebookFormatError('엑셀에 기록할 수 없는 값입니다. 학번·과제명·점수를 확인하세요.') from exc
    # Use the actual upload reader, including its XML, size and duplicate-key
    # guards. Excel serialization can silently round even finite Python floats.
    parsed = parse_workbook(data, 'semester.xlsx')
    columns = parsed['columns']
    if [c['label'] for c in columns] != headers[1:] or len(parsed['rows']) != len(rows):
        raise GradebookFormatError('엑셀 변환 후 항목이나 학생 수가 달라졌습니다. 점수 CSV를 사용하세요.')
    for index, (source, actual) in enumerate(zip(rows, parsed['rows']), 2):
        if actual['student_key'] != source[0]:
            raise GradebookFormatError(f'A{index}: 엑셀 변환 후 학번이 달라졌습니다. 수강 명단을 확인하세요.')
        for column, spec in enumerate(columns, 2):
            if actual['values'][spec['key']] != source[column - 1]:
                raise GradebookFormatError(
                    f'{get_column_letter(column)}{index}: 엑셀 변환 후 점수가 달라졌습니다. 원래 점수는 CSV에서 확인하세요.')
    return data


def template_workbook(student_keys=()):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '성적'
    sheet.append(['학번', '중간고사', '기말고사', '출석', '기타 평가', '교수자 피드백'])
    for key in student_keys or ('20260001', '20260002'):
        sheet.append([str(key), None, None, None, None, None])
        sheet.cell(sheet.max_row, 1).number_format = '@'
        sheet.cell(sheet.max_row, 1).data_type = 's'
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='2455A6')
    sheet.freeze_panes = 'B2'
    sheet.auto_filter.ref = sheet.dimensions
    for column in 'ABCDEF':
        sheet.column_dimensions[column].width = 18 if column != 'F' else 48
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


template_bytes = template_workbook
