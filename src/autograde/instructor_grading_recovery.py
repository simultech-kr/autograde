"""Instructor-only intervention after a grading worker stopped mid-attempt."""
from dataclasses import replace
from html import escape
import re
from urllib.parse import quote

from .grading_recovery import (MAX_BATCH, interrupted_submissions, recovery_details, retry_interrupted,
                               retry_interrupted_batch, retry_receipt)
from .instructor_page import InstructorPageFragment
from .instructor_recovery_progress import recent
from .instructor_responsive import result_table
from .platform_state import PlatformAccessDenied, PlatformConflict, PlatformNotFound
from .submission_review import _time


def _isolated(ui):
    return getattr(ui.assignments, 'grading_runtime', None) in {'docker', 'podman'}


def _writer(ui, course):
    return ui.principal is None or (ui.principal.role in {'admin', 'instructor'}
                                    and ui.principal.allows(course['course_key']))


def _retry_actor(ui, course):
    if not _writer(ui, course):
        raise PlatformAccessDenied()
    if not _isolated(ui):
        raise PlatformConflict('격리 채점 서버에서만 복구를 요청할 수 있습니다.')
    return ui.principal.user_id if ui.principal else 'shared-instructor'


_BUDGET_GUIDE = ('서버의 전체 채점 시간이 부족했습니다. 학생 코드의 개별 테스트 시간 초과와 구분됩니다. '
                 '운영자에게 채점 대기열과 서버 부하를 확인하고 이전 실행을 종료하도록 요청하세요. '
                 '부하가 줄면 한 건을 먼저 복구해 결과를 확인하세요.')


def course_notice(ui, course):
    records = interrupted_submissions(ui.assignments.state, course['course_key'], limit=1)
    url = ui._base(course) + '/submissions/interrupted'
    if not records:
        from .grading_recovery import recent_recoveries
        if not recent_recoveries(ui.assignments.state, course['course_key'], limit=1):
            return ''
        return (f'<p><a class="ui-action" href="{url}">최근 채점 복구 내역</a></p>')
    return (f'<section class="ui-task-launcher"><div><h3>채점 중단 {records[0]["total"]}건</h3>'
            '<p>접수한 답안이 남아 있습니다. 학생에게 재제출을 요청하기 전에 중단된 건을 확인하세요.</p></div>'
            f'<a class="ui-action primary" href="{url}">중단된 채점 확인</a></section>')


def interrupted_page(ui, course, page, session):
    root = ui._base(course) + '/submissions'
    url = root + '/interrupted'
    offset = (page - 1) * MAX_BATCH
    records = interrupted_submissions(ui.assignments.state, course['course_key'], offset=offset, with_details=True)
    history = recent(ui.assignments.state, course['course_key'], url) if page == 1 else ''
    if not records:
        if page > 1:
            return ui._redirect(url)
        return '중단된 채점', ('<p>현재 중단된 채점이 없습니다.</p>' + history +
                          f'<a class="ui-action" href="{root}">제출·채점 현황</a>')
    count = records[0]['total']
    body = ('<p>채점 작업자나 실행 환경의 문제로 점수를 확정하지 못한 접수입니다. '
            '같은 학생이 다시 제출한 경우 이전 접수도 표시합니다.</p>'
            f'<p>{count}건 중 {offset + 1}~{offset + len(records)}건 · 최근 중단 순</p>')
    can_retry = _isolated(ui) and _writer(ui, course)
    if any(row['budget_exhausted'] for row in records):
        body += f'<p class="notice">{_BUDGET_GUIDE}</p>'
    rows, selectable = [], 0
    for row in records:
        sid = quote(row['submission_id'], safe='')
        student, title = escape(row['student_key']), escape(row['title'])
        if row['blocked']:
            selection = escape(row['blocked'])
        elif row['has_newer']:
            selection = '더 최근 제출 있음 · 개별 확인'
        elif can_retry:
            selectable += 1
            selection = (f'<label><input type="checkbox" name="retry_{sid}" value="{escape(row["updated_at"])}" '
                         f'aria-label="{student} · {title} 최신 접수 복구"> 선택</label>')
        else:
            selection = '조회 전용' if _isolated(ui) else '격리 채점 필요'
        reason = ('전체 채점 시간 부족' if row['budget_exhausted'] else
                  '작업자 중단' if row['failure_code'] == 'worker_interrupted' else '격리 실행 오류')
        rows.append((student, title, _time(row['received_at']), reason, selection,
                     f'<a class="ui-action" href="{root}/{sid}">답안·복구 확인</a>'))
    table = result_table(('학번', '과제', '원래 접수 시각', '중단 원인', '복구', '상세'), rows, caption='중단된 채점 목록')
    if selectable:
        jump = ('<a class="ui-action" href="#recovery-confirm">선택 확인으로 이동</a>'
                if len(records) > 5 else '')
        body += '<div class="recovery">' + ui._form(url, session,
            f'<p>학생별·과제별 최신 접수만 한 번에 최대 {MAX_BATCH}건 복구할 수 있습니다.</p>'
            '<div class="recovery-bar" data-recovery-tools hidden>'
            '<strong role="status" data-recovery-count></strong><div class="actions">'
            '<button type="button" class="secondary" data-recovery-all>이 페이지 모두 선택</button>'
            f'<button type="button" class="secondary" data-recovery-none>선택 해제</button>{jump}</div></div>'
            + table +
            '<p id="recovery-confirm" tabindex="-1"><strong data-recovery-confirm-count></strong>'
            '접수 시각과 제출 횟수는 유지됩니다. 한 건이라도 상태가 바뀌면 선택한 전체 요청을 취소합니다.</p>'
            '<div class="recovery-check"><label><input type="checkbox" required name="confirm" value="yes"> '
            '선택한 모든 접수의 이전 채점 작업이 종료되고 채점 환경이 정상임을 확인했습니다.</label>'
            '<button type="submit">선택한 접수로 채점 복구</button></div>',
            form_kind='grading-recovery') + '</div>'
    else:
        body += table
    body += f'<a class="ui-action" href="{root}">제출·채점 현황</a>'
    if page > 1:
        body += f'<a class="ui-action" href="{url}/page/{page - 1}">이전 {MAX_BATCH}건</a>'
    if count > offset + len(records):
        body += f'<a class="ui-action" href="{url}/page/{page + 1}">다음 {MAX_BATCH}건</a>'
    return '중단된 채점', body + history


def review_panel(ui, course, sid, session, response):
    if not isinstance(response, InstructorPageFragment) or response.status != 200:
        return response
    data = recovery_details(ui.assignments.state, course['course_key'], sid)
    if not data['interrupted'] and not data['retries']:
        return response
    root = ui._base(course) + '/submissions'
    detail = root + '/' + quote(sid, safe='')
    panel = '<section aria-label="채점 복구">'
    if data['retries']:
        panel += (f'<p role="status">원래 접수로 채점 복구를 {data["retries"]}회 요청했습니다. '
                  f'최근 요청 {_time(data["last_retry"])}</p>')
        if data['state'] in {'queued', 'running'}:
            panel += f'<p>채점 중입니다. <a class="ui-action" href="{detail}">처리 상태 새로고침</a></p>'
    if data['interrupted']:
        panel += (f'<h3>채점이 중단되었습니다</h3><p><strong>{escape(data["student_key"])} · {escape(data["title"])}</strong>'
                  f' · 접수 {_time(data["received_at"])}</p><p>0점으로 처리되지 않았습니다. '
                  '마감이 지났어도 접수 시각과 제출 횟수는 그대로 유지됩니다.</p>')
        if data['has_newer']:
            panel += '<p class="notice">이 학생의 더 최근 제출이 있습니다. 지금 선택한 이전 답안만 다시 채점합니다.</p>'
        if data['budget_exhausted']:
            panel += f'<p class="notice">{_BUDGET_GUIDE}</p>'
        elif data['failure_code'] == 'sandbox_execution_failed':
            panel += ('<p class="notice">격리 실행 환경에서 결과를 받지 못했습니다. '
                      '운영자에게 채점 엔진의 정상 작동과 이전 실행 종료를 확인한 뒤 복구하세요.</p>')
        if data['blocked']:
            panel += f'<p>{escape(data["blocked"])}</p>'
        elif not _isolated(ui):
            panel += '<p>격리 채점 서버에서만 복구를 요청할 수 있습니다. 서버 운영자에게 문의하세요.</p>'
        elif not _writer(ui, course):
            panel += '<p>담당 교수자 또는 관리자가 복구를 요청할 수 있습니다.</p>'
        else:
            panel += ui._form(detail + '/retry', session,
                f'<input type="hidden" name="failure_at" value="{escape(data["updated_at"])}">'
                '<label><input type="checkbox" required name="confirm" value="yes"> '
                '이전 채점 작업이 중지된 것을 확인했습니다. 접수 당시의 코드와 채점 기준으로 다시 실행합니다.</label>'
                '<button type="submit">이 접수로 채점 복구</button>')
    panel += f'<p><a href="{root}/interrupted">중단된 채점 목록</a></p></section>'
    return replace(response, body=panel + response.body)


def _recheck_actor(reauthorize, course, actor):
    if _retry_actor(reauthorize(), course) != actor:
        raise PlatformAccessDenied()


def request_retry(ui, course, sid, form, *, reauthorize):
    actor = _retry_actor(ui, course)
    if (set(form) != {'csrf', 'failure_at', 'confirm'} or form.get('confirm') != 'yes'
            or not isinstance(form.get('failure_at'), str)):
        raise ValueError('이전 채점 작업이 중지되었는지 확인한 뒤 복구를 요청하세요.')
    retry_interrupted(ui.assignments.state, course_key=course['course_key'], submission_id=sid,
                      failure_at=form['failure_at'], actor_id=actor,
                      reauthorize=lambda: _recheck_actor(reauthorize, course, actor))
    return ui._redirect(ui._base(course) + '/submissions/' + quote(sid, safe=''))


def request_batch(ui, course, form, *, reauthorize):
    actor = _retry_actor(ui, course)
    url = ui._base(course) + '/submissions/interrupted'
    try:
        if form.get('confirm') != 'yes':
            raise ValueError('이전 채점 작업이 모두 종료되고 채점 환경이 정상인지 확인하세요.')
        selections = {}
        for name, value in form.items():
            if name in {'csrf', 'confirm'}:
                continue
            match = re.fullmatch(r'retry_(bsub_[A-Za-z0-9_-]+)', name)
            if not match or not isinstance(value, str) or not value:
                raise ValueError('복구할 접수를 목록에서 다시 선택하세요.')
            selections[match[1]] = value
        retries = retry_interrupted_batch(ui.assignments.state, course_key=course['course_key'],
                                          selections=selections, actor_id=actor,
                                          reauthorize=lambda: _recheck_actor(reauthorize, course, actor))
    except (ValueError, PlatformConflict) as exc:
        return InstructorPageFragment('채점 복구 확인 필요',
            f'<p role="alert">이 요청으로 복구한 접수가 없습니다. {escape(str(exc))}</p>'
            f'<a class="ui-action" href="{url}">중단된 채점 목록 다시 열기</a>',
            status=409 if isinstance(exc, PlatformConflict) else 400)
    # The write is already committed. A missing audit on re-read must never
    # be presented as a rejected batch or cause a second POST.
    try:
        token = retry_receipt(ui.assignments.state, course['course_key'], retries)
    except PlatformNotFound:
        return ui._redirect(url)
    return ui._redirect(url + '/requests/' + token)
