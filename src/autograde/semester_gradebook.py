"""Plan a gradebook update without writing to storage or generating a workbook."""
from copy import deepcopy
import math

from .gradebook_excel import MAX_COLUMNS, MAX_STUDENTS, _HEADER_LENGTH, _text
from .submission_presentation import valid_score


_ROSTER_ERROR = '학번 또는 학생 계정이 일치하지 않습니다. 현재 수강 명단과 기존 성적표를 대조한 뒤 다시 반영하세요.'
_BOOK_ERROR = '기존 성적표의 항목이나 공개 범위를 확인할 수 없습니다. 성적표를 확인하고 다시 시도하세요.'
_SCORE_ERROR = '정산 과제와 점수가 일치하지 않습니다. 과제 선택과 채점 결과를 다시 확인하세요.'


def _unique_label(title, used):
    title = ' '.join(title.split())
    for occurrence in range(1, len(used) + 2):
        suffix = '' if occurrence == 1 else f' ({occurrence})'
        limit = _HEADER_LENGTH - len(suffix)
        base = title if len(title) <= limit else title[:limit - 1].rstrip() + '…'
        label = _text(base + suffix, '점수 항목')
        if label not in used:
            used.add(label)
            return label


def _scope(keys):
    if (not isinstance(keys, (list, tuple, set, frozenset)) or not keys
            or any(not isinstance(key, str) or not key.strip() for key in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError('정산할 과제를 한 개 이상 중복 없이 선택하세요.')
    return frozenset(keys)


def _plan(report, book, mode):
    assignments = report['assignments']
    scope = _scope([assignment['assignment_key'] for assignment in assignments])
    full = _scope(report.get('all_assignment_keys', scope))
    if not scope <= full:
        raise ValueError('과제 목록이 바뀌었습니다. 학기 정산을 다시 열고 과제를 선택하세요.')
    columns = deepcopy(book['columns'])
    keys = {column['key'] for column in columns}
    labels = {column['label'] for column in columns}
    selected = list(book['selected_columns'])
    if (len(keys) != len(columns) or len(labels) != len(columns) or len(columns) > MAX_COLUMNS
            or len(set(selected)) != len(selected) or not set(selected) <= keys):
        raise ValueError(_BOOK_ERROR)
    # Only server-generated provenance may identify a column to update. In
    # particular an instructor's own "총점" or "실습 합계" is never a match.
    individual = {}
    total = None
    for column in columns:
        if column.get('origin') == 'semester_assignment':
            key = column['assignment_key']
            if key in individual:
                raise ValueError(_BOOK_ERROR)
            individual[key] = column
        elif column.get('origin') == 'semester_total':
            existing = _scope(column['assignment_keys'])
            # Whole-course totals can grow as the teacher opens new weeks.
            # A manually selected subtotal must never absorb another group.
            expands = column.get('whole_course') is True and existing < scope == full
            if column.get('whole_course') is True and existing != full and not expands:
                raise ValueError('전체 실습 합계의 과제 범위가 현재 목록과 어긋나거나 일부만 겹칩니다. '
                                 '새 과제를 포함한 전체 과제를 선택하세요. 기존 과제가 빠졌다면 성적표를 다시 검토하세요.')
            if existing == scope or expands:
                if total is not None:
                    raise ValueError(_BOOK_ERROR)
                if expands:
                    column['assignment_keys'] = sorted(scope)
                total = column
            elif existing & scope:
                raise ValueError(f'기존 ‘{column["label"]}’와 일부 과제가 겹칩니다. '
                                 '합계가 어긋나지 않도록 기존과 같은 과제 조합을 선택하거나 겹치는 과제를 제외하세요.')

    added, updated = [], []
    labels.update({'학번', '이름', '총점'})
    next_index = 2

    def target(existing, title, **metadata):
        nonlocal next_index
        if existing is not None:
            updated.append(existing['label'])
            return existing['key']
        if len(columns) >= MAX_COLUMNS:
            raise ValueError(f'기존 항목 포함 최대 {MAX_COLUMNS}개까지 반영할 수 있습니다. '
                             '과제 수를 줄이거나 합계만 선택하세요.')
        while f'column_{next_index}' in keys:
            next_index += 1
        key = f'column_{next_index}'
        keys.add(key)
        label = _unique_label(title, labels)
        columns.append(dict(key=key, label=label, **metadata))
        selected.append(key)
        added.append(label)
        return key

    if full == scope:
        total_title = '실습 합계'
    else:
        others = f' 외 {len(scope) - 1}개' if len(scope) > 1 else ''
        total_title = f'실습 소계 · {assignments[0]["title"]}{others}'
    # Reserve the total's name even when an assignment has the same title.
    reserved = total_title not in labels
    labels.add(total_title)
    destinations = []
    for assignment in assignments:
        key = assignment['assignment_key']
        if not isinstance(assignment['title'], str) or not assignment['title'].strip():
            raise ValueError('과제명을 입력한 뒤 다시 반영하세요.')
        # Switching to total-only must not leave stale individual scores.
        if mode == 'all' or key in individual:
            destinations.append(target(individual.get(key), assignment['title'],
                                       origin='semester_assignment', assignment_key=key))
        else:
            destinations.append(None)
    if reserved:
        labels.remove(total_title)
    total_key = target(total, total_title, origin='semester_total', assignment_keys=sorted(scope),
                       whole_course=scope == full)
    return (dict(columns=columns, selected_columns=selected, added_labels=added,
                 updated_labels=updated), destinations, total_key)


def _student_identity(row):
    key, student_id = row['student_key'], row['student_id']
    if _text(key, '학번', 255) != key or type(student_id) is not int or student_id <= 0:
        raise ValueError(_ROSTER_ERROR)
    return key, student_id


def _rows(report, book, destinations, total_key):
    students, seen_keys, seen_ids = {}, set(), set()
    for student in report['students']:
        key, student_id = _student_identity(student)
        if key in seen_keys or student_id in seen_ids or type(student['active']) is not bool:
            raise ValueError(_ROSTER_ERROR)
        seen_keys.add(key)
        seen_ids.add(student_id)
        if student['active']:
            students[key] = student
    if not students:
        raise ValueError('현재 수강생이 없습니다. 수강 명단을 확인하세요.')
    if len(students) > MAX_STUDENTS:
        raise ValueError(f'성적표는 현재 수강생 {MAX_STUDENTS:,}명까지 반영할 수 있습니다.')

    rows, source_rows = {}, set()
    old_keys = [column['key'] for column in book['columns']]
    expected_keys = set(old_keys)
    for row in book['rows']:
        key, student_id = _student_identity(row)
        if (key in rows or key not in students or row['matched'] is not True
                or students[key]['student_id'] != student_id):
            raise ValueError(_ROSTER_ERROR)
        source = row['source_row']
        if (type(source) is not int or source < 2 or source in source_rows
                or not isinstance(row['values'], dict) or row['values'].keys() != expected_keys):
            raise ValueError(_BOOK_ERROR)
        source_rows.add(source)
        rows[key] = dict(student_key=key, student_id=student_id, matched=True,
                         source_row=source, values=row['values'].copy())
    next_row = max(source_rows, default=1)
    for key, student in students.items():
        if key not in rows:
            next_row += 1
            rows[key] = dict(student_key=key, student_id=student['student_id'], matched=True,
                             source_row=next_row, values=dict.fromkeys(old_keys))
        values = rows[key]['values']
        if len(student['cells']) != len(destinations):
            raise ValueError(_SCORE_ERROR)
        scores = []
        for assignment, cell, destination in zip(report['assignments'], student['cells'], destinations):
            score = cell['score']
            maximum = cell.get('max_score', assignment.get('max_score'))
            if cell['assignment_key'] != assignment['assignment_key']:
                raise ValueError(_SCORE_ERROR)
            if score is not None and (type(score) not in (float, int) or score < 0 or not math.isfinite(score)
                                      or maximum is not None and not valid_score(score, maximum)):
                raise ValueError(_SCORE_ERROR)
            scores.append(score)
            if destination is not None:
                values[destination] = score
        total = math.fsum(scores) if None not in scores else None
        if total != student['total'] or isinstance(student['total'], bool):
            raise ValueError(_SCORE_ERROR)
        values[total_key] = total
    return list(rows.values())


def merge_scores(report, current, *, mode='all'):
    """Merge a complete active roster and selected assignment snapshot into a preview.

    Supply all_assignment_keys for a scoped report. A published book must carry
    the pinned student_id on every row, not a fresh lookup by student_key.
    """
    if mode not in ('all', 'total'):
        raise ValueError('과제별 점수와 합계 또는 합계만 선택하세요.')
    try:
        if current is None:
            current = dict(title='학기 실습 점수', columns=[], selected_columns=[], rows=[])
        elif (current['course_key'] != report['course_key'] or current['status'] != 'published'
              or not current['rows'] or not current['selected_columns']
              or current.get('student_count', len(current['rows'])) != len(current['rows'])):
            raise ValueError(_BOOK_ERROR)
        plan, destinations, total_key = _plan(report, current, mode)
        return dict(plan, title=current['title'], rows=_rows(report, current, destinations, total_key))
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('정산 자료나 기존 성적표가 불완전합니다. 수강 명단과 성적표를 확인하세요.') from exc
