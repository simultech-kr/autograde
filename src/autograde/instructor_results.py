"""Read-only, submission-first results shared by initial HTML and AJAX refreshes."""
from datetime import datetime, timedelta, timezone
from html import escape
import hashlib
import json
from urllib.parse import quote, urlencode

from .assignment_choice import display_title
from .instructor_navigation import student_results_url
from .instructor_responsive import result_table
from .submission_presentation import SUBMISSION_LABELS as LABELS, instructor_stage, score_pair, valid_score

PENDING = frozenset({'received', 'accepted', 'queued', 'running'})
FAILED = frozenset({'rejected', 'infra_failed', 'assessment_failed', 'failed'})



def _e(value):
    return escape(str(value if value is not None else ''), quote=True)


def assignment_labels(rows):
    """Use titles for people and retain release IDs only as stable internal keys.

    Build from the full course scope before view filtering. Repeated student
    rows and their changing submission order must not renumber equal titles.
    """
    assignments = {}
    for row in rows:
        assignments.setdefault(row['assignment_id'], row)
    groups = {}
    for assignment_id, row in assignments.items():
        title = str(row.get('title') or '').strip() or '제목 없는 과제'
        groups.setdefault(title, []).append(assignment_id)
    labels = {}
    for title, ids in groups.items():
        for index, assignment_id in enumerate(sorted(ids), 1):
            context = assignments[assignment_id].get('title_context')
            if context:
                labels[assignment_id] = display_title(title, context)
            else:
                labels[assignment_id] = f'동명 과제 {index} · {title}' if len(ids) > 1 else title
    return labels


def legacy_results_links(body, course_base, query):
    """Keep the explicit fallback on native links before JavaScript starts.

    These fixed data hooks belong to this renderer; no arbitrary destinations
    or return URL are copied from a request. Live fragments are repaired by the
    browser using its current fallback context after each refresh.
    """
    target = course_base + '/submissions'
    flags = {'legacy': '1'}
    if isinstance(query.get('sort'), str) and query['sort'] in {'recent', 'student', 'assignment'}:
        flags['sort'] = query['sort']
    refresh = {key: value for key, value in query.items()
               if key in {'assignment_id', 'result_view', 'status', 'student', 'sort', 'page'}
               and isinstance(value, str)}
    refresh['legacy'] = '1'
    body = body.replace(f'data-results-choice href="{_e(target)}?',
                        f'data-results-choice href="{_e(target)}?{_e(urlencode(flags))}&amp;')
    return body.replace(f'data-results-refresh href="{_e(target)}"',
                        f'data-results-refresh href="{_e(target + "?" + urlencode(refresh))}"')


def _student_results_link(base, row, *, focus_key=None):
    student_id = row.get('semester_student_id')
    if not student_id:
        return ''
    target = student_results_url(base, student_id=student_id)
    focus = f' data-focus-key="{_e(focus_key)}-semester"' if focus_key else ''
    return (f'<div><a{focus} href="{_e(target)}" '
            f'aria-label="{_e(row["student_key"])} 전체 과제 보기">전체 과제 보기</a></div>')


def dashboard_guidance(state, dashboard, can_write):
    """Read only metadata for the exact published rows on the classic screen."""
    from .instructor_results_query import result_rows_sql

    ids = [row['latest_submission_id'] for row in dashboard['rows']
           if row['state'] == 'published' and row['assignment_ready'] and row['latest_submission_id']]
    if not ids:
        return {}
    with state._connection() as db:
        db.execute('BEGIN')
        # The dashboard and this read may straddle a resubmission. Join back
        # by all three identifiers so a new attempt never borrows an old link.
        rows = db.execute(result_rows_sql(db) + '''
            SELECT student_key,assignment_id,submission_id,note_revision,note_ack
            FROM result_rows WHERE guidable=1 AND submission_id IN (SELECT value FROM json_each(:ids))''',
            {'course': dashboard['course_key'], 'as_of': dashboard['generated_at'], 'ids': json.dumps(ids)})
        return {(row['student_key'], row['assignment_id'], row['submission_id']):
                (row['note_revision'], row['note_ack']) for row in rows if can_write or row['note_revision']}


def _guidance_link(url, student, title, revision, acknowledged, *, focus_key=None):
    state = 'confirmed' if acknowledged else 'pending' if revision else 'write'
    label = {'confirmed': '피드백 · 학생 확인', 'pending': '피드백 확인 대기', 'write': '피드백 작성'}[state]
    focus = f' data-focus-key="{_e(focus_key)}-guidance"' if focus_key else ''
    stamp = ''
    if acknowledged:
        local = _time(acknowledged).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')
        stamp = f' <time datetime="{_e(acknowledged)}">{local}</time>'
    return (f'<div><a{focus} data-guidance="{state}" href="{_e(url)}#submission-guidance" '
            f'aria-label="{_e(student)} · {_e(title)} · {label}">{label}</a>{stamp}</div>')


def case_review_page(state, course_key, base, form, selection, *, include_semester_student=False,
                     can_write_guidance=None):
    """Server-rendered drill-down for a course without a Next process."""
    from .instructor_case_insights import (
        FILTER_LABELS, REASON_GUIDANCE, REASON_LABELS, precheck_guidance, precheck_link, teaching_link,
    )
    from .instructor_results_query import CourseResultsQuery
    from .platform_service import PlatformAPIError
    from .platform_state import PlatformNotFound

    kind, index = selection
    labels = {**FILTER_LABELS, **REASON_LABELS}
    title = '실행 전 점검 실패 학생' if kind == 'precheck' else f'테스트 {index} · {labels[kind]} 학생'
    query = {k: form[k] for k in ('assignment_id', 'case_filter', 'page', 'student', 'sort', 'status') if k in form}
    assignment = query['assignment_id']
    try:
        reader = CourseResultsQuery(state, include_semester_student=include_semester_student,
                                    can_write_guidance=bool(can_write_guidance))
        data = reader.read(course_key, query)
    except PlatformAPIError as exc:
        if exc.status == 404:
            raise PlatformNotFound() from exc
        raise ValueError(exc.safe_message) from exc
    label = assignment_labels(data['assignments'])[assignment]
    detail = base + '/assignments/' + quote(assignment, safe='') + '#case-insights'
    case = next((c for c in data.get('case_insights', {}).get('cases', []) if c['index'] == index), None)
    display = case['evaluation'] if case else ''
    teach = teaching_link(course_key, assignment, index) if case and (case['passed'] or case['failed']) else ''
    if kind == 'precheck':
        language = data.get('case_insights', {}).get('precheck_language')
        teach = precheck_link(course_key, assignment, data.get('case_insights', {}))
        guidance = (precheck_guidance(language) if language else '현재 실행 전 점검 실패로 분류된 공개 결과가 없습니다.')
    elif not case:
        guidance = '선택한 테스트가 없거나 확인할 수 있는 공개 결과가 없습니다.'
    elif kind == 'blocked':
        guidance = '문법·컴파일 오류나 앞선 테스트의 실행 시간 초과로 이 테스트를 실행하지 못했습니다.'
    elif kind == 'failed':
        guidance = '재제출 후 채점 중인 학생은 공개가 끝나면 반영됩니다.'
    elif kind in REASON_GUIDANCE:
        guidance = REASON_GUIDANCE[kind]
    else:
        guidance = ('이 테스트의 직전 제출과 최신 제출을 비교합니다. 아래 이전 최고점은 과제 전체의 점수로, '
                    '직전 제출 점수와 다를 수 있습니다. 코드·이력 보기에서 두 제출을 확인하세요.')
    clear = base + '/submissions?' + urlencode({'assignment_id': assignment, 'legacy': '1'})
    body = (f'<section class="ui-panel" id="case-review"><h3>{_e(label)}</h3>'
            + (f'<p>{_e(display)}</p>' if display else '')
            + f'<p>최신 공개 결과 기준 · {data["total"]}명</p>'
              f'<p class="hint">{guidance}</p>'
              f'<div class="actions"><a class="button secondary" href="{_e(detail)}">테스트별 현황으로</a>'
              f'<a class="button secondary" href="{_e(clear)}">과제 전체 명단</a>{teach}</div>')
    if (can_write_guidance and kind not in REASON_LABELS and kind != 'resolved' and data['total']
            and not query.get('student') and query.get('status', 'all') == 'all'):
        group = urlencode({'assignment_id': assignment, 'case_filter': query['case_filter']})
        body += (f'<p><a class="button secondary" data-testid="case-batch-guidance" '
                 f'href="{_e(base + "/submissions/guidance-batch?" + group)}" target="_blank" '
                 'rel="noopener noreferrer">공통 피드백 작성</a> '
                 '<span class="hint">새 탭에서 대상 학생을 선택합니다.</span></p>')
    if query.get('status') == 'guidance_pending':
        body += '<p>피드백 확인 대기 · 최신 제출의 피드백에 아직 확인 응답이 없는 학생입니다. 이미 읽었을 수 있습니다.</p>'
    rows = []
    for row in data['rows']:
        name = _e(row['student_name'] or row['student_key'])
        student = name + (f'<div class="meta">{_e(row["student_key"])}</div>' if row['student_name'] else '')
        student += _student_results_link(base, row)
        prior = row['previous_best']
        previous = _e(score_pair(prior['score'], prior['max_score'])) if prior else '없음'
        focus = f'#review-case-{index}' if case else ''
        link = (f'<a class="button secondary" href="{_e(row["detail_url"] + focus)}" '
                f'aria-label="{name} 제출 코드와 이력 보기">코드·이력 보기</a>')
        note = row.get('instructor_guidance', {})
        if can_write_guidance is not None and (note or row.get('can_write_guidance')):
            link += _guidance_link(row['detail_url'], row['student_key'], label,
                                   note.get('revision'), note.get('acknowledged_at'))
        rows.append((student, f'{row["submission_count"]}회', _e(score_pair(row['score'], row['max_score'])),
                     previous, link))
    if rows:
        body += result_table(('학생', '제출 횟수', '이번 점수', '이전 최고점', '검토'), rows,
                             '표시된 제출 당시의 코드와 점수를 확인합니다.')
    else:
        body += '<p role="status">이 조건에 해당하는 공개 결과가 없습니다. 과제 전체 명단에서 제출 상태를 확인하세요.</p>'
    page = data['page']
    pages = (data['total'] + data['page_size'] - 1) // data['page_size']
    if pages > 1 or page > 1:
        body += '<nav class="actions" aria-label="학생 명단 페이지">'
        for offset, text in ((-1, '이전 학생'), (1, '다음 학생')):
            if (offset < 0 and page > 1) or (offset > 0 and page < pages):
                new_page = min(max(1, pages), page + offset)
                href = base + '/submissions?' + urlencode({**query, 'page': new_page, 'legacy': '1'})
                body += f'<a class="button secondary" href="{_e(href)}">{text}</a>'
        body += '</nav>'
    return title, body + '</section>'


def _time(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)


def ordered_rows(rows):
    # Stable fallback keys prevent rows jumping when submission times are equal.
    def key(row):
        stamp = _time(row.get('latest_received_at'))
        seconds = (stamp - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds()
        return (-bool(row.get('latest_submission_id')), -seconds,
                str(row['student_key']), str(row['assignment_key']), str(row['assignment_id']))
    return sorted(rows, key=key)


def row_key(row):
    value = json.dumps([row['student_key'], row['assignment_id']], ensure_ascii=True)
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def checked_time(value):
    return _time(value).astimezone(timezone(timedelta(hours=9))).strftime('마지막 확인: %Y-%m-%d %H:%M:%S (KST)')


def _score_cell(row, *, has_submission, waiting, valid):
    """Only the latest receipt has a score here; history is never a fallback."""
    if valid:
        value = score_pair(row['score'], row['max_score'])
        primary = f'<strong class="result-score-value">{_e(value)}<span class="result-score-unit">점</span></strong>'
        note = ''
    elif waiting:
        primary = '<strong class="result-score-value is-pending">점수 대기</strong>'
        note = '최신 제출 채점 결과가 아직 없습니다'
    elif has_submission:
        primary = '<strong class="result-score-value is-unavailable">확인 필요</strong>'
        note = '최신 제출 점수 미확정 · 0점이 아닙니다'
    else:
        primary = '<span class="result-score-value is-unavailable">—</span>'
        note = '제출 기록 없음 · 0점이 아닙니다'
    return primary + (f'<small class="result-score-note">{note}</small>' if note else '')


def assignment_summaries(rows, course_base, *, followup=False):
    """Count current-enrolment rows per release, before any browser view filter."""
    labels = assignment_labels(rows)
    assignments = {}
    for row in rows:
        group = assignments.setdefault(row['assignment_id'], {'item': row, 'students': {}, 'submitted': set()})
        group['students'][row['student_key']] = row
        if row.get('latest_submission_id'):
            group['submitted'].add(row['student_key'])
    sections = []
    for assignment_id, group in sorted(assignments.items(), key=lambda entry: (
            entry[1]['item']['assignment_key'], entry[1]['item']['release_id'], entry[0])):
        row = group['item']
        technical_key = hashlib.sha256(str(assignment_id).encode()).hexdigest()[:24]
        total, submitted = len(group['students']), len(group['submitted'])
        history_only = not row.get('assignment_ready', True)
        missing = '' if history_only else total - submitted
        title = labels[assignment_id]
        label = title
        if history_only:
            label += ' · 숨김 · 제출 이력만'
        base = course_base + '/submissions'
        views = [('all', f'제출 이력 학생 {total}명' if history_only else f'현재 수강 학생 {total}명'),
                 ('submitted', f'제출 {submitted}명')]
        if not history_only:
            views.append(('unsubmitted', f'미제출 {missing}명'))
        links = ''.join(
            f'<a data-results-choice href="{_e(base + "?" + urlencode(dict(assignment_id=assignment_id, result_view=view)))}">{text}</a>'
            for view, text in views)
        if followup and assignment_id in followup and not history_only and submitted:
            from .instructor_guidance_followup import link
            links += link(course_base, assignment_id)
        note = ('<p class="result-hint">숨김 과제 · 제출 이력만 표시하며 미제출은 집계하지 않습니다.</p>'
                if history_only else '<p class="result-hint">이 과제의 현재 수강 인원 기준 · 재제출은 한 명으로 집계</p>')
        sections.append(f'<section class="assignment-participation" data-result-assignment-summary '
            f'data-assignment-id="{_e(assignment_id)}" data-assignment-label="{_e(label)}" '
            f'data-total="{total}" data-submitted="{submitted}" data-unsubmitted="{missing}">'
            f'<h3>{_e(title)}</h3>'
            f'<div class="participation-links">{links}</div>{note}'
            f'<details id="assignment-technical-{technical_key}" class="result-assignment-technical">'
            '<summary>과제 기술 정보</summary>'
            f'<p>과제 ID: {_e(assignment_id)}<br>과제 키: {_e(row["assignment_key"])}<br>'
            f'릴리스 ID: {_e(row["release_id"])}</p></details></section>')
    return '<div class="assignment-participation-list">' + ''.join(sections) + '</div>'


def fragment(dashboard, *, portal, diagnostics, guidance=None, followup=False):
    rows = ordered_rows(dashboard['rows'])
    labels = assignment_labels(rows)
    submitted = [row for row in rows if row.get('latest_submission_id')]
    pending = sum(row['state'] in PENDING for row in submitted)
    complete = sum(row['state'] in {'graded', 'published'} and valid_score(row.get('score'), row.get('max_score')) for row in submitted)
    course_base = '/courses/' + quote(dashboard['course_key'], safe='') + '/instructor'
    cells, attributes = [], []
    attention = 0
    for row in rows:
        key = row_key(row)
        state = row.get('state')
        has_submission = bool(row.get('latest_submission_id'))
        waiting = has_submission and state in PENDING
        valid = valid_score(row.get('score'), row.get('max_score')) and state in {'graded', 'published'} and has_submission
        needs_attention = has_submission and (state in FAILED or
            (state in {'graded', 'published'} and (not valid or row['score'] < row['max_score'])) or
            (state == 'published' and not row.get('published_at')) or
            state not in LABELS)
        attention += needs_attention
        label = instructor_stage(state, valid_score=valid, published_at=row.get('published_at'),
                                 assignment_ready=row.get('assignment_ready', True)) if has_submission else '미제출'
        partial = valid and row['score'] < row['max_score']
        tone = 'waiting' if waiting else 'partial' if partial else 'attention' if needs_attention else 'complete' if valid else 'neutral'
        if valid and row['score'] < row['max_score']:
            label += ' · 보완 필요'
        elif valid:
            label += ' · 만점'
        elif has_submission and state in {'graded', 'published'}:
            label = '채점 결과 확인 필요'
        review = '아직 제출하지 않았습니다.'
        note = None
        if has_submission:
            review_url = course_base + '/submissions/' + quote(row['latest_submission_id'], safe='')
            review = (f'<a data-focus-key="{key}-review" href="{review_url}">코드·제출 이력 확인</a>' if portal
                      else '학생 웹의 교수자 화면에서 코드 확인')
            if portal and guidance:
                note = guidance.get((row['student_key'], row['assignment_id'], row['latest_submission_id']))
                if note:
                    review += _guidance_link(review_url, row['student_key'], labels[row['assignment_id']],
                                             *note, focus_key=key)
        detail = (f'<details id="result-details-{key}"><summary data-focus-key="{key}-details">접수·다운로드 정보</summary>'
                  f'<p>누적 제출 {int(row["submission_count"])}건 · 수락 {int(row["acceptance_count"])}건<br>'
                  f'서버 응답 준비 {int(row["download_count"])}건 · {_e(row["download_status"])}<br>'
                  f'릴리스: {_e(row["release_id"])}</p>'
                  + diagnostics(row['download_attempts']) + '</details>')
        stamp = row.get('latest_received_at') if has_submission else None
        formatted = _time(stamp).astimezone(timezone(timedelta(hours=9))).strftime('%m-%d %H:%M:%S') if stamp else '—'
        identity = _e(row['student_key'])
        if portal:
            identity += _student_results_link(course_base, row, focus_key=key)
        cells.append((identity,
            _e(labels[row['assignment_id']]),
            _score_cell(row, has_submission=has_submission, waiting=waiting, valid=valid),
            f'<span class="result-status {tone}">{_e(label)}</span>',
            f'<time datetime="{_e(stamp or "")}" title="{_e(stamp or "")}">{_e(formatted)}</time>',
            review + detail))
        signature = json.dumps([row.get(name) for name in ('latest_submission_id', 'state', 'published_at', 'assignment_ready', 'score',
            'max_score', 'submission_count', 'acceptance_count', 'download_count', 'download_status')] + [note])
        attributes.append({'id': 'result-' + key, 'data-result-key': key,
            'data-assignment-id': row['assignment_id'],
            'data-publication': ('awaiting_publication' if valid and state == 'graded' else
                                 'published' if valid and row.get('published_at') and row.get('assignment_ready', True) else
                                 'completed' if valid else ''),
            'data-submitted': 'yes' if has_submission else 'no', 'data-pending': 'yes' if waiting else 'no',
            'data-attention': 'yes' if needs_attention else 'no',
            'data-version': hashlib.sha256(signature.encode()).hexdigest()[:16]})
    cards = [('submitted_students', '제출 학생', len({row['student_key'] for row in submitted}), '명', '과제 간 학생 중복 제외'),
             ('unsubmitted', '미제출', len(rows) - len(submitted), '건', '수락·다운로드만 한 경우 포함'),
             ('pending', '접수·채점 중', pending, '건', '학생·과제별 최신 제출'),
             ('complete', '채점 완료', complete, '건', '부분 점수·공개 대기 포함'),
             ('attention', '확인 필요', attention, '건', '부분 점수·처리 오류 등')]
    summary = ('<div data-results-course-summary><h2 class="results-summary-title">전체 과제 요약</h2>'
        f'<p class="result-scope-note">조회 범위: 학생 {len({row["student_key"] for row in rows})}명 · '
        f'과제 {len({row["assignment_id"] for row in rows})}개. 아래 요약은 결과 보기 필터와 무관한 전체 조회 범위입니다.</p>'
        '<div class="result-metrics">' + ''.join(
        f'<div data-result-metric="{key}"><span class="result-metric-label">{label}</span><strong>{number}<span class="result-metric-unit">{unit}</span></strong>'
        f'<small class="result-metric-note">{note}</small></div>'
        for key, label, number, unit, note in cards) + '</div>')
    limited = ('<p role="alert">조회 한도에 도달했습니다. 아래 인원은 조회된 행의 부분 집계이며 수업 전체 인원이 아닐 수 있습니다.</p>'
               if dashboard.get('rows_truncated') else '')
    return (limited + summary + f'<p class="result-hint">제출 {len(submitted)}건 · 미제출 {len(rows) - len(submitted)}건 '
            '· 1건은 학생 1명 × 과제 1개입니다. 재제출 횟수 합계가 아닙니다.</p></div>'
            + ('<h2 class="results-participation-title">과제별 제출 현황</h2>' if rows else '')
            + assignment_summaries(rows, course_base, followup=followup)
            + '<p data-results-selection role="status" aria-live="polite">과제를 선택하면 제출·미제출 명단을 따로 확인할 수 있습니다.</p>'
            '<h2 id="student-results">학생별 제출·채점 결과</h2>'
            + result_table(('학생', '과제', '최신 제출 점수', '채점 상태', '최근 제출 (KST)', '제출 확인'), cells,
                           '최신 제출 점수 표시 · 이전 최고점(현재 제출 제외)은 제출 이력에서 확인 · 제출한 학생 우선 · 최근 제출순', row_attributes=attributes)
            + '<p data-results-empty-filter hidden>현재 보기 조건에 해당하는 학생이 없습니다. 선택한 과제가 보관·삭제되었거나 조회 대상에서 제외되었는지도 확인하세요.</p>'
            + ('<p>등록된 학생 또는 과제가 없습니다.</p>' if not rows else '')
            + '<details id="results-count-policy"><summary>집계 기준과 점수 안내</summary>'
              '<p class="result-hint">채점 완료에는 학생 공개 대기가 포함됩니다. '
              '확인 필요는 감점·처리 오류이며 부정행위 판정이 아닙니다. '
              '재제출 대기 중에는 이전 점수를 이번 점수로 표시하지 않습니다. '
              '과제별 인원은 현재 활성 수강 학생 기준이며 재제출을 중복 계산하지 않습니다. '
              '수락·다운로드만 한 학생은 미제출입니다. 제출 기록이 있으면 거절·채점 오류도 제출 그룹에 표시되므로 상태를 함께 확인하세요. '
              '미제출은 마감 위반이나 0점 판정이 아닙니다. 보관·삭제 과제와 미공개 검증용 과제는 기본 조회에서 제외합니다. '
              '최신 제출 점수와 이전 최고점은 다른 기준입니다. 이전 최고점(현재 제출 제외)은 코드·제출 이력에서 확인하세요. '
              '서버 응답 준비 횟수는 학생 PC의 저장 완료가 아닙니다.</p></details>')


STYLE = """
.results-page-header{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;border-bottom:1px solid var(--border);padding-bottom:16px}
.results-page-header p{margin:0}.results-page-header h1{margin:6px 0 8px}.results-page-header .page-actions{gap:8px 16px;font-size:.9rem}
.results-page-context{margin:12px 0 0;color:var(--muted);font-size:.9rem}.results-page-context strong{color:var(--text)}
.results-filter-fields{display:flex;flex-wrap:wrap;gap:12px;flex:1 1 420px;min-width:0}
.results-refresh-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;max-width:100%}
.results-live-bar{display:flex;justify-content:space-between;align-items:center;gap:8px 20px;flex-wrap:wrap;padding:10px 0;border-bottom:1px solid var(--border)}
.results-live-bar p{margin:0}.results-live-bar [data-results-message]{border:0;padding:0;margin:0;background:none;flex:1 1 360px;font-size:.9rem}
.results-management{border-top:1px solid var(--border);margin-top:32px;padding-top:8px}
.results-toolbar{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;margin:20px 0 12px;padding:16px;background:var(--surface-raised);border:1px solid var(--border);border-radius:var(--radius-sm)}
.results-toolbar select,.results-toolbar button,.results-toolbar a{font:inherit;min-height:44px;padding:8px 12px;border-radius:var(--radius-sm)}
.results-toolbar select,.results-toolbar button{background:var(--surface);color:var(--text);border:1px solid var(--control-border,var(--border))}
.results-toolbar button{cursor:pointer}.result-hint,[data-results-message]{color:var(--muted)}
.results-toolbar a{display:inline-flex;align-items:center;border:1px solid var(--control-border,var(--border));background:var(--surface);text-decoration:none}
.results-toolbar label{display:flex;flex-direction:column;gap:6px;font-weight:600;flex:1 1 200px;min-width:0;max-width:100%}
.results-toolbar select{font-weight:400;width:100%;min-width:0;max-width:100%}
[data-results-message]{border-inline-start:3px solid var(--border);padding:8px 12px;margin:12px 0;background:var(--surface-raised)}
[data-results-time]{font-variant-numeric:tabular-nums;color:var(--muted);font-size:.9rem}
.results-summary-title,.results-participation-title{font-size:1.05rem;margin:24px 0 8px}
.result-scope-note{color:var(--muted);font-size:.9rem;margin:0 0 12px}
.result-metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:0;border:1px solid var(--border);border-radius:var(--radius-sm);overflow:hidden}
.result-metrics>div{background:var(--surface);border:0;border-inline-end:1px solid var(--border);padding:14px 16px;min-width:0}.result-metrics>div:last-child{border-inline-end:0}
.result-metric-label{font-size:.9rem;font-weight:600}.result-metrics strong{display:block;font-size:1.7rem;line-height:1.3;margin:6px 0;font-variant-numeric:tabular-nums}
.result-metric-unit{font-size:.9rem;margin-left:4px;font-weight:400}.result-metric-note{display:block;font-size:.8rem;color:var(--muted)}
.assignment-participation-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:12px;margin:16px 0}
.assignment-participation{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-sm);padding:16px;min-width:0}
.assignment-participation h3,.assignment-participation p{margin:0 0 8px;overflow-wrap:anywhere}.assignment-participation h3{font-size:1rem}
.assignment-participation .result-hint{font-size:.8rem;margin:10px 0 0}
.participation-links{display:flex;flex-wrap:wrap;gap:8px}
.participation-links a{display:inline-flex;align-items:center;min-height:44px;padding:8px 10px;border:1px solid var(--border);border-radius:var(--radius-sm);text-decoration:none}
.participation-links a[aria-current]{background:var(--soft);font-weight:700;outline:2px solid var(--link)}
[data-results-selection]{padding:12px;border:1px solid var(--border);background:var(--surface-raised);border-radius:var(--radius-sm);font-size:.9rem}
.result-status{display:inline-block;border:1px solid var(--border);border-radius:var(--radius-sm);padding:6px 8px;font-size:.85rem;line-height:1.4;font-weight:600}
.result-status.waiting{border-style:dashed;background:var(--soft);color:var(--link)}
.result-status.complete{color:var(--success);background:var(--success-bg)}
.result-status.partial{color:var(--warning);background:var(--warning-bg)}
.result-status.attention{color:var(--error);background:var(--error-bg)}
.result-status.neutral{color:var(--muted);background:var(--surface-raised)}
[data-live-results] [hidden]{display:none!important}
[data-live-results] .result-table small{font-weight:400;color:var(--muted)}
.result-assignment-meta{display:block;margin-top:4px;font-size:.8rem;color:var(--muted)}
.result-assignment-technical{margin-top:12px;font-size:.8rem;color:var(--muted);overflow-wrap:anywhere}
.result-assignment-technical summary{cursor:pointer;min-height:24px}
.result-score-value{display:block;font-size:1.25rem;font-weight:700;line-height:1.4;font-variant-numeric:tabular-nums}
.result-score-value.is-pending,.result-score-value.is-unavailable{font-size:1rem;font-weight:600;color:var(--muted)}
.result-score-unit{font-size:.8rem;font-weight:400;margin-left:4px}
.result-score-note{display:block;font-size:.8rem;margin-top:4px}
[data-live-results] .result-table time{font-size:.9rem;font-variant-numeric:tabular-nums}
[data-live-results] .result-table details{font-size:.85rem}
[data-live-results] .result-table details summary{color:var(--muted)}
[data-live-results] .result-table .results-updated{outline:2px solid var(--link,#3984d6);outline-offset:-2px}
@media(min-width:1101px){
 [data-live-results] #student-results+.results-region th:nth-child(1){width:12%}
 [data-live-results] #student-results+.results-region th:nth-child(2){width:22%}
 [data-live-results] #student-results+.results-region th:nth-child(3){width:19%}
 [data-live-results] #student-results+.results-region th:nth-child(4){width:17%}
 [data-live-results] #student-results+.results-region th:nth-child(5){width:13%}
 [data-live-results] #student-results+.results-region th:nth-child(6){width:17%}
}
@media(max-width:1024px){.result-metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.result-metrics>div:nth-child(2n){border-inline-end:0}.result-metrics>div:nth-child(n+3){border-top:1px solid var(--border)}.result-metrics>div:last-child{grid-column:1/-1}}
@media(max-width:640px){.result-metrics>div{padding:12px}.results-toolbar{padding:12px}.results-toolbar>*{max-width:100%}.results-toolbar label{flex-basis:100%}.results-refresh-actions{width:100%}.results-refresh-actions>*{flex:1 1 auto}.responsive-instructor .results-page-header{padding:0 0 16px}}
@media(max-width:359px){.result-metrics{grid-template-columns:minmax(0,1fr)}.result-metrics>div{border-inline-end:0}.result-metrics>div+div{border-top:1px solid var(--border)}}
@media(forced-colors:active){.result-status{border:1px solid CanvasText}.participation-links a[aria-current]{outline-color:Highlight}}
"""
