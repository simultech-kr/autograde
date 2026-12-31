"""Student score summary over an already authenticated, public-only projection."""
from html import escape
from urllib.parse import urlencode

from .student_attempt_view import actions as attempt_actions
from .student_portal_view import assignment_label, deadline
from .submission_presentation import valid_score


def _scored(row):
    score, maximum = row.get('score'), row.get('max_score')
    return (row.get('state') == 'published' and bool(row.get('published_at'))
            and valid_score(score, maximum))


def records_url(course, kind, *, page=1, assignment=None, version=None):
    params = {'kind': kind, 'page': page}
    if assignment is not None:
        params['assignment'] = assignment
    if version is not None:
        params['version'] = version
    return f'/courses/{course}/results?' + urlencode(params)


def records_navigation(course, *, assignments=True, history=True):
    links = []
    for enabled, kind, label in ((assignments, 'assignments', '전체 과제 보기'), (history, 'history', '전체 제출 이력 보기')):
        if enabled:
            url = escape(records_url(course, kind))
            links.append(f'<a class="portal-action" href="{url}">{label}</a>')
    return '<nav class="attempt-actions" aria-label="수업 전체 기록">' + ''.join(links) + '</nav>' if links else ''


def page_links(course, records, *, above=False):
    page, total, size = records['page'], records['total'], records['page_size']
    pages = (total + size - 1) // size
    if pages < 2:
        return ''
    links = []
    for n, label in ((page - 1, '이전 페이지'), (page + 1, '다음 페이지')):
        if 1 <= n <= pages:
            url = records_url(course, records['kind'], page=n, assignment=records['assignment_id'],
                              version=records['version'])
            links.append(f'<a class="portal-action" href="{escape(url)}">{label}</a>')
    # Use the query snapshot from the server, never copy arbitrary request fields.
    position = 'top' if above else 'bottom'
    location = '목록 위' if above else '목록 아래'
    field = f'records-page-{position}'
    info = (f'<p id="{field}-range">{page} / {pages}페이지 · '
            f'{(page - 1) * size + 1}–{min(page * size, total)}번째</p>')
    jump = (f'<form class="records-jump" method="get" action="/courses/{escape(course)}/results" '
            f'aria-label="{location} 페이지 바로 이동" autocomplete="off">'
            f'<input type="hidden" name="kind" value="{escape(records["kind"])}">'
            f'<label for="{field}">페이지 번호</label>'
            f'<input id="{field}" type="number" name="page" inputmode="numeric" required '
            f'min="1" max="{pages}" step="1" value="{page}" aria-describedby="{field}-range">')
    if records['assignment_id'] is not None:
        jump += f'<input type="hidden" name="assignment" value="{escape(records["assignment_id"])}">'
    jump += (f'<input type="hidden" name="version" value="{escape(records["version"])}">'
             '<button type="submit">이동</button></form>')
    return (f'<nav class="attempt-actions records-pages" aria-label="{location} 페이지 이동">'
            + info + ''.join(links) + jump + '</nav>')


def render(overview, score_text, states, *, course=None, now=None):
    paged = overview.get('kind') == 'assignments'
    latest = {item['assignment_id']: item for item in overview['latest']}
    assignments = {item['assignment_id']: item for item in overview.get('assignments', [])}
    # The bounded assignment list and latest-submission list may cover different
    # sets. Preserve each visible receipt, and never label missing bounded data
    # as proof that the student has not submitted.
    assignments.update({key: row for key, row in latest.items() if key not in assignments})
    published = sum(bool(_scored(row)) for row in latest.values())
    body = ('<section class="portal-section" aria-labelledby="student-scores-heading">'
            '<h2 id="student-scores-heading">내 점수</h2>'
            f'<p>조회 중인 과제 {len(assignments)}개 · 이번 제출 점수 공개 {published}개</p>'
            '<p class="portal-help">본인에게 공개된 점수만 표시합니다. 채점 대기·공개 대기는 0점이 아닙니다. '
            '이번 제출 점수와 이전 제출 중 최고점을 구분하며, 과제별 배점이 달라 전체 합계·평균은 계산하지 않습니다.</p>')
    if not assignments:
        return body + '<p class="portal-empty">점수를 확인할 공개 과제가 없습니다.</p></section>'
    body += '<div class="portal-grid">'
    for assignment_id, assignment in assignments.items():
        row = latest.get(assignment_id)
        missing = not row and assignment.get('has_submission', overview.get('latest_truncated'))
        status = (states.get(row['state'], '처리 상태 확인 필요') if row else
                  '제출 기록 추가 확인 필요' if missing else '공식 제출 전')
        if row and row['state'] == 'published' and not _scored(row):
            status = '결과 확인 대기'
        if row and row.get('grading_interrupted'):
            status = '채점 중단 · 접수 유지'
        current = score_text(row['score'], row['max_score']) if row and _scored(row) else '점수 미확정' if row else '—'
        previous = (score_text(row.get('previous_best_score'), row.get('previous_best_max_score'))
                    if row and row.get('previous_best_id') else '공개된 이전 점수 없음')
        title = escape(assignment_label(assignment))
        if paged and now and assignment.get('due_at') and assignment['due_at'] <= now:
            status = '마감됨 · ' + status
        body += (f'<article class="portal-card" data-score-assignment="{escape(assignment_id, quote=True)}">'
                 f'<h3>{title}</h3><p>{escape(status)}</p>')
        if paged:
            if not assignment.get('title_context'):
                body += f'<p class="progress-hint">마감 {escape(deadline(assignment["due_at"]))}</p>'
            if assignment.get('accepted_at'):
                body += f'<p class="progress-hint">IDE 수락 {escape(deadline(assignment["accepted_at"]))}</p>'
        body += ('<dl class="student-score-values"><div><dt>이번 제출 점수</dt>'
                 f'<dd>{escape(current)}</dd></div><div><dt>이전 제출 중 최고점</dt><dd>{escape(previous)}</dd></div></dl>')
        if row:
            if paged:
                body += attempt_actions(course, row)
            else:
                body += f'<a href="#current-{escape(row["submission_id"], quote=True)}">이번 제출 상세 보기</a>'
            body += f'<p class="progress-hint">공식 제출 버전 {int(row["version"])} · 이전 최고점에는 이번 제출이 포함되지 않습니다.</p>'
        elif missing:
            body += '<p class="progress-hint">조회 범위를 초과하여 제출 여부를 확정할 수 없습니다. 이 과제의 제출 이력을 확인하세요.</p>'
        else:
            body += '<p class="progress-hint">공식 제출한 답안이 없습니다.</p>'
        if course and (row or missing):
            url = records_url(course, 'history', assignment=assignment_id)
            body += f'<a href="{escape(url)}" aria-label="{title} · 이 과제 제출 이력">이 과제 제출 이력</a>'
        body += '</article>'
    body += '</div>'
    return body + '</section>'
