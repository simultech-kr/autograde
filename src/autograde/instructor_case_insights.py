"""Aggregate public case outcomes for an already authorized instructor view."""
from dataclasses import dataclass
import hashlib
from html import escape
import json
from urllib.parse import quote, urlencode
import re

from .assignment_admin_grader import PYTHON_RUNTIME_HINTS, execution_failure
from .instructor_responsive import result_table
from .platform_state import utc_iso
from .semester_results import MAX_STUDENTS
from .submission_presentation import RELEASED_GRADE_SQL


FILTER_LABELS = {'failed': '실패', 'blocked': '미검사', 'resolved': '실패 → 통과',
                 'repeated': '연속 실패', 'regressed': '통과 → 실패'}
REASON_LABELS = {'mismatch': '출력 불일치', 'runtime': '실행 오류', 'timeout': '시간 초과',
                 'overflow': '출력량 초과', 'unknown': '원인 미확인'}
REASON_GUIDANCE = {
    'mismatch': '공개 예제로 계산 결과를 확인한 뒤 출력 순서, 공백과 마지막 줄바꿈을 비교해 보세요.',
    'runtime': '공개 예제를 실행해 오류가 난 줄을 찾고 입력 형식, 자료형과 인덱스 범위를 확인해 보세요.',
    'timeout': '반복문이 끝나는 조건과 입력을 읽는 횟수를 확인하고 입력 크기에 따라 연산이 얼마나 늘어나는지 살펴보세요.',
    'overflow': '반복문 안의 출력 횟수와 디버깅용 print()를 확인하고 문제에서 요구한 값만 출력해 보세요.',
    'unknown': '저장된 결과에서 원인을 구분할 수 없습니다. 학생별로 코드와 제출 이력을 확인하세요.',
}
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
          AND (a.opens_at IS NULL OR a.opens_at<=:as_of)
          AND (a.result_policy='immediate' OR (a.result_policy='after_deadline' AND a.due_at<=:as_of))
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


def _reason_projection():
    """Map only exact, fixed grader headlines. Never return feedback from SQLite."""
    runtime = execution_failure(1, None, python=True)[0]
    labels = {
        '정상 실행되었지만 출력이 요구사항과 다릅니다.': 'mismatch',
        execution_failure(1, 'time_limit', python=True)[0]: 'timeout',
        execution_failure(1, 'output_limit', python=True)[0]: 'overflow',
        runtime: 'runtime',
        **{f'{runtime} ({key.decode("ascii")})': 'runtime' for key in PYTHON_RUNTIME_HINTS},
    }
    # Some large public example sets have this exact notice prepended. Do not
    # search later lines, which can include arbitrary authors' text and examples.
    params = {'notice': '공개 예시 일부가 생략될 수 있습니다.\n'}
    choices = []
    for index, (text, kind) in enumerate(labels.items()):
        params[f'headline{index}'] = text
        choices.append(f"WHEN :headline{index} THEN '{kind}'")
    sql = f"""
        CASE WHEN json_valid(g.rubric_json) THEN (
          SELECT json_group_object(key,
                   CASE substr(message,1,instr(message || char(10),char(10))-1)
                        {' '.join(choices)} ELSE 'unknown' END)
          FROM (
            SELECT key, CASE WHEN substr(head,1,length(:notice))=:notice
                             THEN substr(head,length(:notice)+1) ELSE head END AS message
            FROM (
              SELECT key, substr(json_extract(value,'$.feedback'),1,128) AS head
              FROM json_each(g.rubric_json)
              WHERE key GLOB 'case_[0-9]*' AND type='object'
                AND json_extract(value,'$.status')='failed'
            )
          )
        ) END
    """
    return sql, params


_REASON_SQL, _REASON_PARAMS = _reason_projection()


def _latest_results(db, params, case_count, *, python=False):
    # Rank before filtering grades so a pending resubmission hides an older
    # result. LEAD deliberately sees a NULL grade for an ineligible receipt:
    # skipping it would compare against an older, unrelated attempt. Keep all
    # rubric text out of the window and project at most two grades per learner.
    # Share the gradebook's receipt, revision, and publication checks. A case
    # breakdown additionally requires a policy that exposes individual cases.
    paths = ",".join(f"'$.case_{i}.status'" for i in range(1, case_count + 1))
    return db.execute(f"""
        WITH attempts AS (
            SELECT g.rowid AS grade_id, r.rowid AS receipt_order, g.score=g.max_score AS perfect,
                MAX(g.score<g.max_score) OVER (PARTITION BY r.student_id) AS had_lower_score,
                ROW_NUMBER() OVER history AS newest, LEAD(g.rowid) OVER history AS previous_id
            FROM platform_enrollments e JOIN platform_students s ON s.id=e.student_id AND s.active=1
            JOIN bundle_submission_requests r ON r.student_id=e.student_id AND r.assignment_id=:assignment
            JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id AND a.course_key=e.course_key
            LEFT JOIN bundle_submission_receipts receipt ON receipt.submission_id=r.submission_id
              AND receipt.assignment_id=r.assignment_id AND receipt.student_id=r.student_id
              AND receipt.course_key=e.course_key AND receipt.received_at=r.received_at
              AND receipt.result_policy IN ('immediate','after_deadline')
            LEFT JOIN bundle_submission_results g ON g.submission_id=receipt.submission_id
              AND g.student_id=receipt.student_id AND {RELEASED_GRADE_SQL}
            WHERE e.course_key=:course AND e.active=1
            WINDOW history AS (PARTITION BY r.student_id ORDER BY r.received_at DESC,r.rowid DESC)
        )
        SELECT a.receipt_order,a.perfect,a.had_lower_score,
            {_REASON_SQL if python else 'NULL'} AS reasons,
            CASE WHEN json_valid(g.rubric_json)
                 THEN json_extract(g.rubric_json,'$.compile.status',{paths}) END AS statuses,
            CASE WHEN json_valid(p.rubric_json)
                 THEN json_extract(p.rubric_json,'$.compile.status',{paths}) END AS previous
        FROM attempts a JOIN bundle_submission_results g ON g.rowid=a.grade_id
        LEFT JOIN bundle_submission_results p ON p.rowid=a.previous_id
        WHERE a.newest=1 ORDER BY a.receipt_order LIMIT :limit
    """, {**params, **(_REASON_PARAMS if python else {}), 'limit': MAX_STUDENTS + 1})


@dataclass(frozen=True)
class CaseProjection:
    # Only public is serialized. SQLite rowids are valid for this transaction
    # alone and must never appear in diagnostics, URLs or browser payloads.
    public: dict
    matches: list[int]
    revision: bytes


def parse_case_filter(value, *, results=False):
    if not isinstance(value, str):
        return None
    if value == 'precheck':
        return ('precheck', None)
    match = re.fullmatch(r'([a-z]+):([1-9]|[1-4][0-9]|50)', value)
    # Keep batch publication, follow-up and backup contracts narrower than
    # read-only result filters. A reason never selects a whole failure cohort.
    if match and (match[1] in FILTER_LABELS or results and match[1] in REASON_LABELS):
        return match[1], int(match[2])
    return None


def _case_statuses(raw):
    if not raw:
        return None, False
    check, *statuses = json.loads(raw)
    if not all(status in ('passed', 'failed', 'blocked') for status in statuses):
        return None, False
    # A timeout can leave later cases blocked. Legacy results can lack a compile
    # criterion altogether. Neither proves that the student's file failed precheck.
    return statuses, check == 'failed' and all(status == 'blocked' for status in statuses)


def read_case_insights(db, course_key, assignment_id, case_filter=None, *, as_of=None):
    """Project one selected release in the caller's existing read transaction."""
    params = dict(course=course_key, assignment=assignment_id, as_of=as_of or utc_iso())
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
    python = criteria[0]['language'] == 'python'
    for number, row in enumerate(_latest_results(db, params, len(criteria), python=python), 1):
        if number > MAX_STUDENTS:
            return None  # Do not release a partial cohort or a partial filter.
        statuses, precheck = _case_statuses(row['statuses'])
        if statuses is None:
            continue
        previous, _ = _case_statuses(row['previous'])
        reasons = json.loads(row['reasons']) if row['reasons'] else {}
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
            reason = None
            if python and status == 'failed':
                reason = reasons.get(f'case_{i+1}', 'unknown')
                if 'failure_reasons' not in count:
                    count['failure_reasons'] = dict.fromkeys(REASON_LABELS, 0)
                count['failure_reasons'][reason] += 1
                flags.append(':' + reason + ':')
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
            if case_filter and case_filter[1] == i + 1 and case_filter[0] in (status, change, reason):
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


def _projection_link(course_key, assignment_id, topic, label, marker):
    path = (f'/courses/{quote(course_key, safe="")}/instructor/assignments/'
            f'{quote(assignment_id, safe="")}/teach/{topic}')
    return (f'<a class="button secondary" href="{escape(path)}" target="_blank" rel="noopener noreferrer" '
            f'data-testid="{marker}">{label}<span aria-hidden="true"> ↗</span></a>')


def teaching_link(course_key, assignment_id, index):
    return _projection_link(course_key, assignment_id, index, '수업 설명 화면 열기', 'case-teach')


def can_teach_precheck(summary):
    # A timeout alone can also leave unexecuted tests. Only the explicit
    # published compilation criterion on the latest attempt enables this.
    return summary.get('precheck_language') == 'python' and summary.get('precheck_failed', 0) > 0


def precheck_link(course_key, assignment_id, summary):
    if not can_teach_precheck(summary):
        return ''
    return _projection_link(course_key, assignment_id, 'precheck', '문법 점검 예시 열기', 'precheck-teach')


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


def _reason_breakdown(case, assignment_id, results_path):
    if not case.get('failure_reasons'):
        return ''
    items = ['<span>실패 원인</span>']
    for kind, label in REASON_LABELS.items():
        count = case['failure_reasons'][kind]
        if not count:
            continue
        text = f'{label} {count}명'
        if results_path:
            query = urlencode({'assignment_id': assignment_id, 'case_filter': f'{kind}:{case["index"]}'})
            items.append(f'<a class="case-count" href="{escape(results_path + "?" + query)}" '
                         f'aria-label="테스트 {case["index"]} {text} 보기">{text}</a>')
        else:
            items.append(f'<span>{text}</span>')
    return (f'<div class="case-comparison" data-testid="case-reasons-{case["index"]}">'
            + ''.join(items) + '</div>')


def _teaching_overview(summary, focus, course_key, assignment_id, results_path):
    """Expose one next step, without copying any learner's feedback or test input."""
    precheck = summary.get('precheck_failed', 0)
    selection = topic = None
    explanation = ''
    if focus and focus['failed']:
        index = focus['index']
        heading = f'먼저 설명할 항목 · 테스트 {index}에서 {focus["failed"]}명 실패'
        selection, topic = f'failed:{index}', index
        student_label = '실패한 학생 보기'
        reasons = focus.get('failure_reasons', {})
        counts = [f'{label} {reasons[key]}명' for key, label in REASON_LABELS.items() if reasons.get(key)]
        if counts:
            explanation = ' · '.join(counts)
    elif precheck:
        heading = f'실행 전 점검에서 {precheck}명이 막혔습니다'
        selection = 'precheck'
        student_label = '점검에 실패한 학생 보기'
        if can_teach_precheck(summary):
            topic = 'precheck'
        explanation = precheck_guidance(summary['precheck_language'])
    elif any(case['blocked'] for case in summary['cases']):
        case = max(summary['cases'], key=lambda c: c['blocked'])
        heading = f'테스트 {case["index"]} · 미검사 {case["blocked"]}명'
        selection = f'blocked:{case["index"]}'
        student_label = '미검사 학생 보기'
        explanation = '제출 이력에서 문법·컴파일 오류나 앞선 테스트의 시간 초과를 확인하세요.'
    else:
        heading = '집계 대상 학생이 모든 테스트를 통과했습니다'
        if focus and focus['resolved']:
            topic = focus['index']
            selection = f'resolved:{topic}'
            student_label = '수정 후 통과한 학생 보기'
            explanation = f'테스트 {topic}에서 {focus["resolved"]}명이 직전 제출의 오류를 고쳤습니다.'
    if topic and topic != 'precheck':
        criterion = focus['evaluation']
        if criterion:
            short = criterion[:100] + ('…' if len(criterion) > 100 else '')
            explanation = escape(short) + (' · ' + explanation if explanation else '')
    actions = ''
    if results_path and selection:
        query = urlencode({'assignment_id': assignment_id, 'case_filter': selection})
        actions += (f'<a class="ui-action primary" data-testid="teaching-students" '
                    f'href="{escape(results_path + "?" + query)}">{student_label}</a>')
        if topic:
            label = '문법 설명용 화면 열기' if topic == 'precheck' else f'테스트 {topic} 설명용 화면 열기'
            actions += _projection_link(course_key, assignment_id, topic, label, 'teaching-projection')
    actions += '<a class="ui-action secondary" href="#case-insights">테스트별 학습 현황 보기</a>'
    return ('<section class="ui-panel" data-testid="teaching-overview" aria-labelledby="teaching-heading">'
            f'<h3 id="teaching-heading">{heading}</h3>'
            + (f'<p>{explanation}</p>' if explanation else '')
            + f'<p class="hint">최신 제출의 모든 결과가 공개된 학생 {summary["total"]}명 기준입니다.'
            + (' 투영할 때는 새로 열린 설명용 탭만 공유하세요.' if results_path and topic else '') + '</p>'
            + f'<div class="actions">{actions}</div></section>')


def assignment_insight_panels(state, course_key, assignment_id, *, results_path=None):
    """Build the shortcut and full table from one consistent release snapshot."""
    with state._connection() as db:
        db.execute('BEGIN')
        projection = read_case_insights(db, course_key, assignment_id)
    if projection is None:
        return '', ''
    summary = projection.public
    focus = teaching_focus(summary['cases'], summary.get('precheck_failed', 0))
    return (_teaching_overview(summary, focus, course_key, assignment_id, results_path),
            _case_table(summary, focus, course_key, assignment_id, results_path))


def render_case_insights(state, course_key, assignment_id, *, results_path=None):
    return assignment_insight_panels(state, course_key, assignment_id, results_path=results_path)[1]


def _case_table(summary, focus, course_key, assignment_id, results_path):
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
        label += _reason_breakdown(count, assignment_id, results_path)
        label += _comparison(count, assignment_id, results_path)
        rows.append((label, number(count, 'failed', '실패'), f'{count["passed"]}명', number(count, 'blocked', '미검사')))
    return body + result_table(
        ('테스트 · 평가 요소', '실패', '통과', '미검사'), rows,
        '실패 인원이 많은 순으로 표시합니다. 미검사는 해당 테스트를 실행하지 못한 경우입니다.',
    ) + '</section>'
