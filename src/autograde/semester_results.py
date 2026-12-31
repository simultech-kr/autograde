"""Course-scoped semester grades and the formal receipts supporting each score."""
import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from itertools import groupby
from math import fsum

from .platform_state import PlatformConflict, PlatformNotFound, utc_iso
from .submission_presentation import RELEASED_GRADE_SQL, instructor_stage, valid_score


MAX_STUDENTS = 5000
MAX_ASSIGNMENTS = 1000
MAX_CELLS = 100000
SEMESTER_POLICIES = {'latest': '최신 제출', 'best': '공개 최고점'}
_KST = timezone(timedelta(hours=9))
_LIMIT = '수업의 학생·과제 수가 학기말 성적표 생성 한도를 초과합니다.'
# Only these release fields may reach report['assignments'] and the ZIP manifest.
_COLUMN_FIELDS = ('assignment_key', 'title', 'assignment_id', 'release_id', 'max_score', 'rubric_version')
_BASIS_FIELDS = (('rubric_version', 'rubric'), ('assessment_digest', 'assessment'),
                 ('dataset_digest', 'data'), ('runner_image', 'runtime'))

# Publishing can precede opening. Filter scheduled releases before choosing a
# version, or a future revision can replace today's title and points. A formal
# receipt always keeps that release's history, even after hiding or archiving.
# Drop an explicitly deleted practice release only if nobody submitted. A
# request missing its receipt must remain reviewable on a published release.
_RELEASES = '''
    WITH submitted AS (
        SELECT DISTINCT r.assignment_id FROM platform_enrollments e
        JOIN bundle_submission_requests r ON r.student_id=e.student_id
        JOIN bundle_submission_receipts c ON c.submission_id=r.submission_id AND c.student_id=e.student_id
          AND c.assignment_id=r.assignment_id AND c.course_key=e.course_key
          AND c.source_digest=r.source_digest AND c.received_at=r.received_at
        WHERE e.course_key=:course
    ), published AS (
        SELECT assignment_id FROM instructor_assignment_events
        WHERE course_key=:course AND action='published' AND assignment_id IS NOT NULL
        UNION
        SELECT published_assignment_id FROM instructor_assignment_drafts
        WHERE course_key=:course AND published_assignment_id IS NOT NULL
    ), releases AS (
        SELECT a.assignment_key,a.title,a.assignment_id,a.release_id,a.max_score,a.rubric_version,
          a.assessment_digest,a.dataset_digest,a.runner_image,
          ROW_NUMBER() OVER (PARTITION BY a.assignment_key ORDER BY
            (a.active=1 AND a.ready=1) DESC,a.created_at DESC,a.rowid DESC) AS preferred
        FROM bundle_assignment_releases a
        LEFT JOIN submitted s ON s.assignment_id=a.assignment_id
        LEFT JOIN published p ON p.assignment_id=a.assignment_id
        LEFT JOIN instructor_assignment_deletions d ON d.assignment_id=a.assignment_id AND d.course_key=a.course_key
        WHERE a.course_key=:course AND (s.assignment_id IS NOT NULL OR (
            (a.opens_at IS NULL OR a.opens_at<=:as_of)
            AND ((a.active=1 AND a.ready=1) OR p.assignment_id IS NOT NULL)
            AND (d.assignment_id IS NULL OR EXISTS (
                SELECT 1 FROM bundle_submission_requests r WHERE r.assignment_id=a.assignment_id
            ))
        ))
    )
    SELECT assignment_key,title,assignment_id,release_id,max_score,rubric_version,
      assessment_digest,dataset_digest,runner_image FROM releases
    WHERE preferred=1 ORDER BY assignment_key LIMIT :limit
'''
_ROSTER = '''
    SELECT p.id AS student_id,p.student_key,COALESCE(profile.name,'') AS name,
      (e.active=1 AND p.active=1) AS active
    FROM platform_enrollments e JOIN platform_students p ON p.id=e.student_id
    LEFT JOIN admin_student_profiles profile ON profile.student_id=p.id
    WHERE e.course_key=:course {student_filter} AND ((e.active=1 AND p.active=1) OR EXISTS (
        SELECT 1 FROM bundle_submission_requests r
        JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
        WHERE r.student_id=e.student_id AND a.course_key=e.course_key))
    ORDER BY p.student_key,p.id LIMIT :limit
'''
# Apply the student portal's grade evidence checks to each original release.
# Enrollment/visibility are intentionally historical for semester reporting,
# and instructors may still review a graded score awaiting publication.
_ATTEMPTS = '''
    SELECT r.student_id,a.assignment_key,a.title,a.assignment_id,a.release_id,
      r.submission_id,r.received_at,r.state,r.failure_code,
      receipt.receipt_id,receipt.source_digest,receipt.source_size_bytes,
      receipt.rubric_version,COALESCE(receipt.max_score,a.max_score) AS max_score,
      receipt.opens_at,receipt.due_at,receipt.assessment_digest,receipt.dataset_digest,receipt.runner_image,
      g.score,g.max_score AS graded_max,
      CASE WHEN ''' + RELEASED_GRADE_SQL + ''' THEN g.published_at END AS published_at,
      ROW_NUMBER() OVER (PARTITION BY r.student_id,r.assignment_id
        ORDER BY r.received_at,r.rowid) AS version
    FROM bundle_assignment_releases a JOIN bundle_submission_requests r ON r.assignment_id=a.assignment_id
    JOIN platform_enrollments e ON e.student_id=r.student_id AND e.course_key=a.course_key
    LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
      AND receipt.student_id=r.student_id AND receipt.assignment_id=a.assignment_id AND receipt.course_key=a.course_key
      AND receipt.source_digest=r.source_digest AND receipt.received_at=r.received_at
    LEFT JOIN bundle_submission_results g ON g.submission_id=r.submission_id
      AND g.student_id=r.student_id AND g.source_digest=receipt.source_digest
    WHERE a.course_key=:course {student_filter}
      AND (a.opens_at IS NULL OR a.opens_at<=:as_of OR receipt.receipt_id IS NOT NULL)
    ORDER BY r.student_id,a.assignment_key,r.received_at,r.rowid
'''


def _blank(assignment, state='unsubmitted', status='미제출'):
    return {**assignment, 'state': state, 'status': status, 'submission_id': None, 'version': None,
            'received_at': None, 'receipt_id': None, 'source_digest': None, 'source_size_bytes': None,
            'submission_count': 0, 'selected_attempt': None, 'latest_score': None, 'latest_max_score': None,
            'has_receipt': False, 'score': None, 'latest': None, 'needs_review': False,
            'prior_pending_count': 0, 'prior_pending': None}


def _attempt_cell(row):
    fields = ('assignment_key', 'title', 'assignment_id', 'release_id', 'submission_id', 'received_at',
              'state', 'receipt_id', 'source_digest', 'source_size_bytes', 'rubric_version', 'max_score', 'version')
    cell = {field: row[field] for field in fields}
    cell.update(has_receipt=row['receipt_id'] is not None, score=None)
    if not cell['has_receipt']:
        cell.update(state='missing_receipt', status='접수증 확인 필요')
    elif (row['opens_at'] and row['received_at'] < row['opens_at']
          or row['due_at'] and row['received_at'] >= row['due_at']):
        cell.update(state='outside_window', status='접수 기간 확인 필요')
    else:
        valid = (valid_score(row['score'], row['graded_max']) and row['graded_max'] == row['max_score'])
        state = row['state']
        if valid and (state == 'graded' or (state == 'published' and row['published_at'])):
            cell['score'] = row['score']
        cell['status'] = instructor_stage(state, valid_score=valid, published_at=row['published_at'])
    return cell


def _grading_basis(row):
    return tuple(row[field] for field, _ in _BASIS_FIELDS)


def _pending_attempt(row, cell):
    """Summarize a potential best-score change without exposing an unpublished score.

    In addition to work in flight, flag interrupted receipts eligible for
    instructor review and incomplete publication or receipt evidence. A
    rejected upload or a terminal grading failure cannot become a public grade.
    """
    if not (row['state'] in ('accepted', 'queued', 'running', 'graded')
            or (row['state'] == 'infra_failed' and cell['has_receipt']
                and row['failure_code'] in ('worker_interrupted', 'sandbox_execution_failed'))
            or (row['state'] == 'published' and cell['score'] is None)):
        return None
    return {key: cell[key] for key in ('submission_id', 'received_at', 'state', 'status',
                                       'has_receipt', 'selected_attempt')}


def _select_cell(assignment, reference_basis, attempts, policy):
    best = None
    grading_basis = None
    incomparable = False
    prior_pending_count = 0
    prior_pending = candidate = pending_digest = None
    for count, row in enumerate(attempts, 1):
        # Only a following receipt makes the previous candidate historical.
        # Keep one link and a bounded snapshot of all outstanding attempts.
        if candidate is not None:
            prior_pending_count += 1
            prior_pending = candidate
            if pending_digest is None:
                pending_digest = hashlib.sha256()
            pending_digest.update(json.dumps(candidate, separators=(',', ':')).encode() + b'\n')
        latest = _attempt_cell(row)
        # The receipt version restarts at each release. Count across releases
        # of this assignment so the chosen attempt and total use the same axis.
        latest['selected_attempt'] = count
        if policy == 'best':
            candidate = _pending_attempt(row, latest)
        if policy == 'best' and latest['state'] == 'published' and latest['score'] is not None:
            # Web-authored releases can share a rubric identifier while testing
            # different programs or datasets. These private inputs stay in this query.
            basis = _grading_basis(row)
            if grading_basis is None:
                grading_basis = basis
            elif grading_basis != basis or best['max_score'] != latest['max_score']:
                incomparable = True
            if best is None or latest['score'] >= best['score']:
                best = latest
    if policy == 'latest':
        selected = latest
        grading_basis = _grading_basis(row)
    elif incomparable:
        selected = _blank(assignment, 'incomparable', '배점·채점 기준이 달라 비교 확인 필요')
    else:
        selected = best or _blank(assignment, 'no_published_score', '공개 점수 없음 · ' + latest['status'])
    # Comparability within one student's attempts does not establish comparability
    # across a class. Keep the chosen receipt intact and disclose only categories.
    if selected['has_receipt'] and grading_basis != reference_basis:
        selected['basis_changes'] = tuple(code for (_, code), old, new in
                                          zip(_BASIS_FIELDS, grading_basis, reference_basis) if old != new)
    # Keep the grade and source tied to the chosen receipt. A later, unresolved
    # attempt still changes the preview and invalidates its former download URL.
    current = {key: latest[key] for key in
               ('submission_id', 'received_at', 'state', 'status', 'has_receipt')}
    # The existing ZIP and offline reconciliation contract uses needs_review
    # only for the selected/latest pair. Earlier work is a separate advisory.
    if pending_digest is not None:
        selected['prior_pending_version'] = pending_digest.hexdigest()
    return dict(selected, latest=current, submission_count=count,
                latest_score=latest['score'], latest_max_score=latest['max_score'],
                prior_pending_count=prior_pending_count, prior_pending=prior_pending,
                needs_review=incomparable or latest['state'] != 'published' or latest['score'] is None)


def _summarize(report):
    students = report['students']
    return dict(report, prior_pending_count=sum(s['prior_pending_count'] for s in students),
                prior_pending_students=sum(bool(s['prior_pending_count']) for s in students),
                review_count=sum(s['review_count'] for s in students),
                review_students=sum(bool(s['review_count']) for s in students))


def _student_row(student, cells):
    total = fsum(c['score'] for c in cells) if cells and all(c['score'] is not None for c in cells) else None
    return dict(student, active=bool(student['active']), cells=cells, total=total,
                total_max=fsum(c['max_score'] for c in cells),
                prior_pending_count=sum(c['prior_pending_count'] for c in cells),
                review_count=sum(c['needs_review'] for c in cells))


def assignment_catalog_id(report):
    return hashlib.sha256(json.dumps([report['course_key'], report['assignments']],
                          sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _snapshot(report):
    digest = hashlib.sha256(b'autograde.semester-results.v2\n')
    # Stream one roster row at a time, keeping hash memory bounded even for wide courses.
    for record in (report['course'], report['policy'], report['assignments'], *report['students']):
        digest.update(json.dumps(record, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8'))
        digest.update(b'\n')
    return _summarize(dict(report, snapshot_id=digest.hexdigest()))


def student_snapshot(report, student):
    """Bind a download to the authorized row independently of classmates' new grades."""
    for row in report['students']:
        if row['student_id'] == student['student_id']:
            return _snapshot({**report, 'students': [row]})
    raise PlatformNotFound('수업에서 학생을 찾을 수 없습니다.')


def select_assignments(report, assignment_keys):
    """Recompute every student's totals before applying any student/page filter."""
    if isinstance(assignment_keys, (str, bytes)):
        raise ValueError('정산할 과제를 다시 선택하세요.')
    keys = list(assignment_keys)
    chosen = set(keys)
    columns = report['assignments']
    indexes = [i for i, a in enumerate(columns) if a['assignment_key'] in chosen]
    if not indexes or len(indexes) != len(keys) or len(keys) != len(chosen):
        raise ValueError('정산할 과제를 다시 선택하세요.')
    if len(indexes) == len(columns):
        return report
    students = [_student_row(s, [s['cells'][i] for i in indexes]) for s in report['students']]
    return _snapshot(dict(report, assignments=[columns[i] for i in indexes], students=students))


def select_students(report, student_keys):
    """Restrict a validated snapshot to a nonempty set of its own students."""
    if student_keys is None:
        return report
    if isinstance(student_keys, (str, bytes)):
        raise ValueError('선택한 학생 목록을 확인하세요.')
    keys = list(student_keys)
    selected = set(keys)
    if not keys or len(selected) != len(keys) or not selected.issubset(s['student_key'] for s in report['students']):
        raise ValueError('선택한 학생 목록을 확인하세요.')
    return _summarize({**report, 'students': [s for s in report['students'] if s['student_key'] in selected]})


def semester_student_ids(state, course_key, ids) -> set[int]:
    """Resolve available result links for a roster page without loading any grades."""
    requested = [sid for sid in ids if type(sid) is int and 1 <= sid < 2**63]
    if not requested:
        return set()
    query = _ROSTER.format(student_filter="""
        AND e.student_id IN (SELECT value FROM json_each(:ids))
        AND EXISTS (SELECT 1 FROM admin_courses WHERE course_key=:course AND status<>'archived')
    """)
    with state._connection() as db:
        return {row['student_id'] for row in db.execute(query, {
            'course': course_key, 'ids': json.dumps(requested), 'limit': len(requested),
        })}


def semester_report(state, course_key, *, policy='latest', student_keys=None, student_id=None):
    """Read one authorized offering, optionally binding the snapshot to only one student."""
    with state._connection() as db:
        db.execute('BEGIN')
        return _semester_report(db, course_key, policy=policy, student_keys=student_keys, student_id=student_id)


def _semester_report(db, course_key, *, policy, student_keys=None, student_id=None):
    """Share the caller's read snapshot or publication write transaction."""
    if policy not in SEMESTER_POLICIES:
        raise ValueError('성적 반영 기준을 확인하세요.')
    if student_id is not None and (type(student_id) is not int or not 1 <= student_id < 2**63):
        raise PlatformNotFound('수업에서 학생을 찾을 수 없습니다.')
    course = db.execute('SELECT course_key,code,name,year,semester,section,status FROM admin_courses WHERE course_key=?',
                        (course_key,)).fetchone()
    if course is None:
        raise PlatformNotFound('수업을 찾을 수 없습니다.')
    if course['status'] == 'archived':
        raise PlatformConflict('보관된 수업에서는 개인별 학기말 자료를 내보낼 수 없습니다.')
    as_of = utc_iso()
    scope = {'course': course_key, 'as_of': as_of}
    assignments, references = [], {}
    for release in db.execute(_RELEASES, {**scope, 'limit': MAX_ASSIGNMENTS + 1}):
        assignments.append({key: release[key] for key in _COLUMN_FIELDS})
        references[release['assignment_key']] = _grading_basis(release)
    # Restrict both scans before materializing cells, but keep the course
    # catalogue (including unsubmitted assignments) equal to the roster view.
    student_filter = ''
    if student_id is not None:
        student_filter = 'AND e.student_id=:student_id'
        scope['student_id'] = student_id
    students = [dict(row) for row in db.execute(_ROSTER.format(student_filter=student_filter),
                                                {**scope, 'limit': MAX_STUDENTS + 1})]
    if student_id is not None and not students:
        raise PlatformNotFound('수업에서 학생을 찾을 수 없습니다.')
    if len(students) > MAX_STUDENTS or len(assignments) > MAX_ASSIGNMENTS or len(students) * len(assignments) > MAX_CELLS:
        raise ValueError(_LIMIT)
    columns = {a['assignment_key']: a for a in assignments}
    chosen = {}
    attempts = db.execute(_ATTEMPTS.format(student_filter=student_filter), scope)
    for (owner_id, key), rows in groupby(attempts, key=lambda row: (row['student_id'], row['assignment_key'])):
        if key in columns:
            chosen[owner_id, key] = _select_cell(columns[key], references[key], rows, policy)
    for i, student in enumerate(students):
        cells = [chosen.get((student['student_id'], a['assignment_key'])) or _blank(a) for a in assignments]
        students[i] = _student_row(student, cells)
    report = dict(course_key=course_key, course=dict(course), policy=policy, assignments=assignments,
                  students=students, as_of=as_of)
    return select_students(_snapshot(report), student_keys)


def _csv_text(value):
    if isinstance(value, str) and (value.startswith(('\t', '\r', '\n')) or value.lstrip().startswith(('=', '+', '-', '@'))):
        return "'" + value
    return value


def semester_score_titles(assignments) -> list[str]:
    """Use the visible titles in the export order, unique even after CSV escaping."""
    used = {'학번', '이름', '총점'}
    next_suffix = {}
    titles = []
    for assignment in assignments:
        title = _csv_text(assignment['title'])
        label = title
        suffix = next_suffix.get(title, 2)
        while label in used:
            label = f'{title} ({suffix})'
            suffix += 1
        next_suffix[title] = suffix
        used.add(label)
        titles.append(label)
    return titles


def semester_csv(report):
    """One row per student, one score per assignment. Missing scores and totals stay blank."""
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['학번', '이름', *semester_score_titles(report['assignments']), '총점'])
    for student in report['students']:
        scores = (cell['score'] for cell in student['cells'])
        writer.writerow([_csv_text(student['student_key']), _csv_text(student['name']), *scores, student['total']])
    return output.getvalue().encode('utf-8-sig')


def _kst_time(value):
    if not value:
        return ''
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(_KST).strftime('%Y-%m-%d %H:%M:%S')


def student_results_csv(scoped) -> bytes:
    """Export one student's selected assignments, one row per assignment."""
    if len(scoped['students']) != 1:
        raise ValueError('과제 결과를 받을 학생 한 명을 선택하세요.')
    student = scoped['students'][0]
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(('학번', '이름', '과제명', '반영 기준', '상태', '점수', '배점', '제출 횟수', '반영 회차',
                     '반영 제출 시각 (KST)', '최신 접수 상태', '최신 점수', '최신 배점', '최신 제출 시각 (KST)',
                     '점검 필요', '과제 키'))
    policy = SEMESTER_POLICIES[scoped['policy']]
    for cell in student['cells']:
        latest = cell['latest'] or cell
        row = (student['student_key'], student['name'], cell['title'], policy, cell['status'],
               cell['score'], cell['max_score'], cell['submission_count'], cell['selected_attempt'],
               _kst_time(cell['received_at']), latest['status'], cell['latest_score'], cell['latest_max_score'],
               _kst_time(latest['received_at']), '예' if cell['needs_review'] else '', cell['assignment_key'])
        writer.writerow(map(_csv_text, row))
    return output.getvalue().encode('utf-8-sig')
