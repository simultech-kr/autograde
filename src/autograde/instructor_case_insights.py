"""Aggregate public case outcomes for an already authorized instructor view."""
from dataclasses import dataclass
import hashlib
from html import escape
import json
from urllib.parse import quote, urlencode
import re

from .instructor_responsive import result_table
from .platform_state import utc_iso
from .semester_results import MAX_STUDENTS
from .submission_presentation import VALID_SCORE_SQL


FILTER_LABELS = {'failed': '실패', 'blocked': '미검사', 'resolved': '실패 → 통과',
                 'repeated': '연속 실패', 'regressed': '통과 → 실패'}
_CHANGES = {('failed', 'passed'): 'resolved', ('failed', 'failed'): 'repeated',
            ('passed', 'failed'): 'regressed'}


# Project only student-facing evaluation text. Even a public test's title,
# inputs and expected output are unnecessary for this view.
_CASES = """
    WITH release AS (
        SELECT CASE WHEN json_valid(d.document_json) THEN d.document_json ELSE '{}' END AS doc,
               COUNT(*) OVER () AS definitions
        FROM bundle_assignment_releases a
        JOIN admin_courses c ON c.course_key=a.course_key AND c.status='active'
        JOIN instructor_assignment_drafts d ON d.published_assignment_id=a.assignment_id
          AND d.course_key=a.course_key AND d.deleted_at IS NULL
        WHERE a.assignment_id=:assignment AND a.course_key=:course AND a.active=1 AND a.ready=1
          AND a.rubric_version IN ('fixed-stdio-v1','fixed-stdio-oci-v1')
          AND (a.opens_at IS NULL OR a.opens_at<=:now)
          AND (a.result_policy='immediate' OR (a.result_policy='after_deadline' AND a.due_at<=:now))
          AND NOT EXISTS (SELECT 1 FROM instructor_assignment_deletions x WHERE x.assignment_id=a.assignment_id)
        LIMIT 1
    )
    SELECT json_extract(doc,'$.language') AS language,
           CASE WHEN t.type='object' AND json_type(t.value,'$.evaluation')='text'
                THEN json_extract(t.value,'$.evaluation') END AS evaluation
    FROM release, json_each(doc,'$.tests') t
    WHERE definitions=1 AND json_extract(doc,'$.mode')='direct' AND json_extract(doc,'$.language') IN ('c','cpp','python')
      AND json_array_length(doc,'$.tests') BETWEEN 1 AND 50
    ORDER BY t.key
"""


def _latest_results(db, params, case_count):
    # Rank before filtering grades so a pending resubmission hides an older
    # result. LEAD deliberately sees a NULL grade for an ineligible receipt:
    # skipping it would compare against an older, unrelated attempt. Keep all
    # rubric text out of the window and project at most two grades per learner.
    paths = ",".join(f"'$.case_{i}.status'" for i in range(1, case_count + 1))
    return db.execute(f"""
        WITH attempts AS (
            SELECT g.rowid AS grade_id, r.rowid AS receipt_order, g.score=g.max_score AS perfect,
                MAX(g.score<g.max_score) OVER (PARTITION BY r.student_id) AS had_lower_score,
                ROW_NUMBER() OVER history AS newest, LEAD(g.rowid) OVER history AS previous_id
            FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id AND s.active=1
            JOIN bundle_submission_requests r ON r.student_id=e.student_id AND r.assignment_id=:assignment
            LEFT JOIN bundle_submission_receipts c ON c.submission_id=r.submission_id
              AND c.assignment_id=r.assignment_id AND c.student_id=r.student_id AND c.course_key=e.course_key
              AND c.source_digest=r.source_digest AND c.received_at=r.received_at
              AND (c.result_policy='immediate' OR (c.result_policy='after_deadline' AND c.due_at<=:now))
            LEFT JOIN bundle_submission_results g ON g.submission_id=c.submission_id
              AND g.student_id=c.student_id AND g.source_digest=c.source_digest AND g.max_score=c.max_score
              AND r.state='published' AND g.published_at IS NOT NULL AND g.published_at<=:now AND {VALID_SCORE_SQL}
            WHERE e.course_key=:course AND e.active=1
            WINDOW history AS (PARTITION BY r.student_id ORDER BY r.received_at DESC,r.rowid DESC)
        )
        SELECT a.receipt_order,a.perfect,a.had_lower_score,
            CASE WHEN json_valid(g.rubric_json)
                 THEN json_extract(g.rubric_json,'$.compile.status',{paths}) END AS statuses,
            CASE WHEN json_valid(p.rubric_json)
                 THEN json_extract(p.rubric_json,'$.compile.status',{paths}) END AS previous
        FROM attempts a JOIN bundle_submission_results g ON g.rowid=a.grade_id
        LEFT JOIN bundle_submission_results p ON p.rowid=a.previous_id
        WHERE a.newest=1 ORDER BY a.receipt_order LIMIT :limit
    """, {**params, 'limit': MAX_STUDENTS + 1})


@dataclass(frozen=True)
class CaseProjection:
    # Only public is serialized. SQLite rowids are valid for this transaction
    # alone and must never appear in diagnostics, URLs or browser payloads.
    public: dict
    matches: list[int]
    revision: bytes


def parse_case_filter(value):
    if not isinstance(value, str):
        return None
    if value == 'precheck':
        return ('precheck', None)
    match = re.fullmatch(r'([a-z]+):([1-9]|[1-4][0-9]|50)', value)
    return (match[1], int(match[2])) if match and match[1] in FILTER_LABELS else None


def _case_statuses(raw):
    if not raw:
        return None, False
    check, *statuses = json.loads(raw)
    if not all(status in ('passed', 'failed', 'blocked') for status in statuses):
        return None, False
    # A timeout can leave later cases blocked. Legacy results can lack a compile
    # criterion altogether. Neither proves that the student's file failed precheck.
    return statuses, check == 'failed' and all(status == 'blocked' for status in statuses)


def read_case_insights(db, course_key, assignment_id, case_filter=None):
    """Project one selected release in the caller's existing read transaction."""
    params = dict(course=course_key, assignment=assignment_id, now=utc_iso())
    criteria = db.execute(_CASES, params).fetchall()
    if not criteria:
        return None
    counts = [dict(index=i, evaluation=(row['evaluation'] or '').strip()[:2048], passed=0, failed=0, blocked=0,
                   compared=0, resolved=0, repeated=0, regressed=0)
              for i, row in enumerate(criteria, 1)]
    total = perfect = improved = precheck_failed = 0
    matches = []
    # Hash the assignment of outcomes to submissions as well as the totals.
    # Swapping students between two cases must invalidate an open page even
    # when the scores and all displayed totals remain unchanged.
    revision = hashlib.sha256(b'case-insights-v2\n')
    for number, row in enumerate(_latest_results(db, params, len(criteria)), 1):
        if number > MAX_STUDENTS:
            return None  # Do not release a partial cohort or a partial filter.
        statuses, precheck = _case_statuses(row['statuses'])
        if statuses is None:
            continue
        previous, _ = _case_statuses(row['previous'])
        total += 1
        perfect += row['perfect']
        improved += row['perfect'] and row['had_lower_score']
        revision.update(row['receipt_order'].to_bytes(8, 'big', signed=True))
        if precheck and not row['perfect']:
            precheck_failed += 1
            revision.update(b'!')
            if case_filter and case_filter[0] == 'precheck':
                matches.append(row['receipt_order'])
        flags = []
        for i, (count, status) in enumerate(zip(counts, statuses)):
            count[status] += 1
            change = None
            before = previous[i] if previous else None
            if before in ('passed', 'failed') and status != 'blocked':
                count['compared'] += 1
                change = _CHANGES.get((before, status))
                if change:
                    count[change] += 1
                flags.append(before[0])
            else:
                flags.append('-')
            flags.append(status[0])
            if case_filter and case_filter[1] == i + 1 and case_filter[0] in (status, change):
                matches.append(row['receipt_order'])
        revision.update(''.join(flags).encode('ascii'))
    if not total:
        return None
    counts.sort(key=lambda item: -item['failed'])
    public = dict(total=total, perfect=perfect, improved=improved, cases=counts)
    if precheck_failed:
        public.update(precheck_failed=precheck_failed, precheck_language=criteria[0]['language'])
    revision.update(json.dumps(public, separators=(',', ':')).encode('ascii'))
    return CaseProjection(public, matches, revision.digest())


def lesson_content(state, course_key, assignment_id, index):
    """Prepare one teachable topic without passing the gradebook to the renderer."""
    from .assignment_admin import DOCUMENT_FIELDS, _document
    from .assignment_documents import unique_document_fields

    with state._connection() as db:
        db.execute('BEGIN')
        # Use the exact same visibility and latest-receipt rules as the instructor panel.
        # Fail closed for incomplete or ambiguous draft/release associations.
        drafts = db.execute("""
            SELECT a.title, d.document_json FROM bundle_assignment_releases a
            JOIN instructor_assignment_drafts d ON d.published_assignment_id=a.assignment_id
                AND d.course_key=a.course_key AND d.deleted_at IS NULL
            WHERE a.course_key=? AND a.assignment_id=? LIMIT 2
        """, (course_key, assignment_id)).fetchall()
        if len(drafts) != 1:
            return None
        title, raw = drafts[0]
        try:
            document = json.loads(raw, object_pairs_hook=unique_document_fields)
            fields = {key: document[key] for key in DOCUMENT_FIELDS}
            if _document(fields) != fields:
                return None
        except (KeyError, ValueError, TypeError, OverflowError, RecursionError, AttributeError):
            return None
        tests = fields['tests']
        if type(index) is not int or not 1 <= index <= len(tests):
            return None
        projection = read_case_insights(db, course_key, assignment_id)
        if projection is None or len(projection.public['cases']) != len(tests):
            return None

    return title, lesson_topics(fields, index)


def lesson_topics(fields, index):
    """Project an already validated assignment or the reviewed synthetic workshop."""
    tests = fields['tests']
    if type(index) is not int or not 1 <= index <= len(tests):
        raise ValueError("Unknown lesson topic")
    # Every other topic is a number only. Never include a private case title, a
    # grading input, or feedback generated from an individual student's answer.
    topics = [dict(index=n) for n in range(1, len(tests) + 1)]
    test = tests[index - 1]
    example = None
    if fields['language'] == 'python' and test['public'] is True and test.get('practice') is True:
        example = {'input': test['input'], 'output': test['output']}
    topics[index - 1].update(evaluation=test.get('evaluation', '').strip(),
                             hint=test.get('hint', '').strip(), example=example)
    return topics


def teaching_link(course_key, assignment_id, index):
    path = (f'/courses/{quote(course_key, safe="")}/instructor/assignments/'
            f'{quote(assignment_id, safe="")}/teach/{index}')
    return (f'<a class="button secondary" href="{escape(path)}" target="_blank" rel="noopener noreferrer" '
            'data-testid="case-teach">수업 설명 화면 열기<span aria-hidden="true"> ↗</span></a>')


def can_teach_precheck(summary):
    # A timeout alone can also leave unexecuted tests. Only the explicit
    # published compilation criterion on the latest attempt enables this.
    return summary.get('precheck_language') == 'python' and summary.get('precheck_failed', 0) > 0


def precheck_link(course_key, assignment_id, summary):
    if not can_teach_precheck(summary):
        return ''
    path = (f'/courses/{quote(course_key, safe="")}/instructor/assignments/'
            f'{quote(assignment_id, safe="")}/teach/precheck')
    return (f'<a class="button secondary" href="{escape(path)}" target="_blank" rel="noopener noreferrer" '
            'data-testid="precheck-teach">문법 점검 예시 열기<span aria-hidden="true"> ↗</span></a>')


def precheck_available(state, course_key, assignment_id):
    with state._connection() as db:
        db.execute('BEGIN')
        projection = read_case_insights(db, course_key, assignment_id)
        return projection is not None and can_teach_precheck(projection.public)


def teaching_focus(cases, precheck_failed=0):
    """Prioritize current difficulties. If everyone passed, revisit the most corrections."""
    if not any(case['passed'] or case['failed'] for case in cases):
        return None
    if precheck_failed and not any(c['failed'] or c['blocked'] > precheck_failed for c in cases):
        return None
    def priority(case):
        if case['failed']:
            return 2, case['failed'], 0, -case['index']
        if case['blocked']:
            return 1, case['blocked'], 0, -case['index']
        return 0, case.get('resolved', 0), case.get('compared', 0), -case['index']
    return max(cases, key=priority, default=None)


def precheck_guidance(language):
    if language == 'python':
        return '제출 폴더의 main.py와 문법 검사 결과를 확인하세요. 오류가 표시된 줄과 바로 위 줄의 들여쓰기, 콜론, 괄호부터 살펴보세요.'
    filename = 'main.c' if language == 'c' else 'main.cpp'
    return f'제출 폴더의 {filename} 파일과 첫 번째 컴파일 오류를 확인하세요.'


def _comparison(case, assignment_id, results_path):
    if not case['compared']:
        return ''
    links = []
    for kind in ('resolved', 'repeated', 'regressed'):
        value = case[kind]
        if not value:
            continue
        text = f'{FILTER_LABELS[kind]} {value}명'
        if results_path:
            query = urlencode({'assignment_id': assignment_id, 'case_filter': f'{kind}:{case["index"]}'})
            links.append(f'<a class="case-count" href="{escape(results_path + "?" + query)}" '
                         f'aria-label="테스트 {case["index"]} {text} 보기">{text}</a>')
        else:
            links.append(f'<span>{text}</span>')
    both_passed = case['compared'] - case['resolved'] - case['repeated'] - case['regressed']
    if both_passed:
        links.append(f'<span>연속 통과 {both_passed}명</span>')
    return (f'<div class="case-comparison" data-testid="case-comparison-{case["index"]}">'
            f'<span>직전과 비교 {case["compared"]}명</span>' + ''.join(links) + '</div>')


def render_case_insights(state, course_key, assignment_id, *, results_path=None):
    """Read one consistent release snapshot. Never display a partial cohort."""
    with state._connection() as db:
        db.execute('BEGIN')
        projection = read_case_insights(db, course_key, assignment_id)
    if projection is None:
        return ''
    summary = projection.public

    body = ('<section class="ui-panel" id="case-insights" aria-labelledby="case-insights-title">'
            '<h3 id="case-insights-title">테스트별 학습 현황</h3>'
            '<p class="hint">현재 수강생 중 최신 제출의 모든 테스트 결과가 공개된 학생만 한 번씩 집계합니다. '
            '미제출·채점 대기·결과 미공개 학생은 제외합니다.</p>'
            '<dl class="ui-metrics">'
            f'<div><dt>집계 대상</dt><dd>{summary["total"]}명</dd></div>'
            f'<div><dt>최신 제출 만점</dt><dd>{summary["perfect"]}명</dd></div>'
            f'<div><dt>재제출로 만점 달성</dt><dd>{summary["improved"]}명</dd></div></dl>'
            '<p class="hint">재제출로 만점을 받은 학생은 이전 공개 점수 중 만점보다 낮은 점수가 있는 경우에만 셉니다.</p>')
    if summary.get('precheck_failed'):
        label = f'실행 전 점검 실패 {summary["precheck_failed"]}명'
        if results_path:
            query = urlencode({'assignment_id': assignment_id, 'case_filter': 'precheck'})
            label = f'<a class="button secondary" href="{escape(results_path + "?" + query)}">{label} 보기</a>'
        body += ('<div class="notice warning" data-testid="precheck-failed">'
                 f'<strong>{label}</strong><p>이 학생들은 모든 테스트가 미검사로 표시됩니다. '
                 + precheck_guidance(summary['precheck_language']) + '</p>'
                 + (precheck_link(course_key, assignment_id, summary) if results_path else '') + '</div>')
    focus = teaching_focus(summary['cases'], summary.get('precheck_failed', 0))
    if not focus:
        message = ('실행된 테스트는 모두 통과했습니다. 실행 전 점검에 실패한 학생을 먼저 확인하세요.'
                   if any(c['passed'] for c in summary['cases']) else
                   '실행된 테스트가 없어 평가 요소별 이해도를 판단할 수 없습니다.')
        body += f'<p class="hint">{message}</p>'
    elif results_path:
        body += ('<div class="actions">' + teaching_link(course_key, assignment_id, focus['index'])
                 + '<span class="hint">새 탭에 학생 이름과 점수를 제외한 설명만 표시합니다.</span></div>')
    if any(c['compared'] for c in summary['cases']):
        body += ('<p class="hint">직전 제출과 최신 제출 모두 이 테스트의 통과·실패가 공개된 학생만 비교합니다. '
                 '첫 제출과 미검사는 비교에서 제외합니다.</p>')
    if results_path and any(c['failed'] or c['blocked'] or c['resolved'] for c in summary['cases']):
        body += '<p>인원을 선택하면 해당 학생의 최신 제출 코드와 이력을 확인할 수 있습니다.</p>'

    def number(case, kind, label):
        value = case[kind]
        if results_path and value:
            query = urlencode({'assignment_id': assignment_id, 'case_filter': f'{kind}:{case["index"]}'})
            return (f'<a class="case-count" href="{escape(results_path + "?" + query)}" '
                    f'aria-label="테스트 {case["index"]} {label} {value}명 보기">{value}명</a>')
        if kind == 'failed' and value:
            return f'<span class="ui-badge" data-tone="warning">{value}명</span>'
        return f'{value}명'

    rows = []
    for count in summary['cases']:
        label = f'테스트 {count["index"]}'
        if count['evaluation']:
            label += f'<div class="meta">{escape(count["evaluation"])}</div>'
        label += _comparison(count, assignment_id, results_path)
        rows.append((label, number(count, 'failed', '실패'), f'{count["passed"]}명', number(count, 'blocked', '미검사')))
    return body + result_table(
        ('테스트 · 평가 요소', '실패', '통과', '미검사'), rows,
        '실패 인원이 많은 순으로 표시합니다. 미검사는 해당 테스트를 실행하지 못한 경우입니다.',
    ) + '</section>'
