"""Administrator-only operations screen using the existing portal shell."""
from html import escape
import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied
from .operations import WORKSPACE_CHECK_COOLDOWN
from . import operations_history as history
from . import operations_live_view as live
from . import operations_interruptions as stops
from .instructor_responsive import result_table
from .operations_readiness_view import render as render_readiness
from .operations_support import panel as support_panel
from .operations_seats_view import render_seats, seat_view

SEAT_POLICY_PATH = re.compile(r'/instructor/operations/seats/([a-z0-9][a-z0-9_-]{0,63})/policy')
WORKSPACE_CHECK_PATH = '/instructor/operations/workspace-check'
INTERRUPTION_PATH = re.compile(stops.PATH + r'(?:/page/([1-9][0-9]{0,5}))?')


def matches(path):
    return path in {history.PATH, history.PATH + '.txt', '/instructor/operations', '/instructor/operations/diagnostics.json', WORKSPACE_CHECK_PATH,
                   '/instructor/operations/closure-history.json', '/instructor/operations/status',
                   '/instructor/operations/seats/status',
                   '/instructor/operations/readiness', '/instructor/operations/readiness/status'} or bool(
                       SEAT_POLICY_PATH.fullmatch(path) or INTERRUPTION_PATH.fullmatch(path))


def _e(value):
    return escape(str(value if value is not None else '미확인'), quote=True)


def _time(value):
    if not isinstance(value, str):
        return '미확인'
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            return '미확인'
        label = parsed.astimezone(timezone(timedelta(hours=9))).strftime('%Y.%m.%d %H:%M:%S')
        return '<time datetime="' + _e(value) + '">' + label + '</time>'
    except (ValueError, OverflowError):
        return '미확인'


def _grading_panel(grading):
    rows, notes = live._latency(grading)
    return live.latency_panel(dict(latency=rows, notes=notes))


def _seat_status(report):
    return dict(schema='autograde-seats-status-v1', available='seat_registry_unavailable' not in report['alerts'],
                observed_at=report['observed_at'], seats=[seat_view(seat) for seat in report['seats']])


def _closure_download(web):
    from .backup_integrity import SnapshotCheckError
    from .closure_history import issue_history

    if not web.principal or web.principal.role != 'admin':
        raise PlatformAccessDenied('personal administrator required')
    try:
        data, summary = issue_history(web.operations.paths)
    except SnapshotCheckError as exc:
        raise PlatformAPIError(409, exc.code, str(exc)) from None
    return PlatformResponse(200, data.decode('ascii'), {
        'Content-Type': 'application/json; charset=utf-8',
        'Content-Disposition': f'attachment; filename="autograde-closures-{summary["sha256"]}.json"',
    })


def _closure_panel():
    return ('<section class="ui-panel" aria-labelledby="operations-closure-history">'
            '<h2 id="operations-closure-history">수업 파기 이력</h2>'
            '<p>수업을 보관하거나 삭제한 뒤 새 이력 파일을 보관하세요. 서버를 교체할 때 파기 전 백업을 잘못 복원하는 일을 막습니다.</p>'
            '<a class="ui-action secondary" href="/instructor/operations/closure-history.json">최신 파기 이력 다운로드</a>'
            '<details><summary>보관 방법과 복구 범위</summary>'
            '<p>파일은 서버와 분리된 저장소에 두고, 파일명 끝의 64자리 SHA-256과 발급 시각은 기관 대장에 따로 적어 두세요. '
            '다음 보관·삭제가 끝나면 이력과 대장을 갱신하세요.</p>'
            '<p>학번·성적·수업명·비밀번호를 담지 않습니다. 계정 변경과 학생의 동의 철회는 기존 데이터 사본으로 대조하세요.</p>'
            '</details></section>')


def _workspace_check_panel(check, csrf):
    status = check['status']
    heading, note = {
        'not_checked': ('점검 전', '이 서버를 시작한 뒤 아직 점검하지 않았습니다.'),
        'running': ('점검 중', '잠시 후 현황을 새로고침하면 결과를 확인할 수 있습니다.'),
        'complete': ('점검 완료', '남아 있는 작업 사본이 없습니다.' if check['folders'] == 0 else
                     '채점이 모두 끝난 뒤에도 사본이 남으면 처리 상태와 정리 경고를 확인하세요.'),
        'partial': ('일부 확인', '점검 한도에 도달했거나 일부 항목을 읽지 못했습니다. 표시된 수치는 확인한 범위에만 해당합니다.'),
        'unavailable': ('미확인', '저장소 연결과 서비스 계정의 접근 권한을 확인한 뒤 다시 점검하세요.'),
    }[status]
    folders, size = check['folders'], check['logical_bytes']
    count = '미확인' if folders is None else f'{folders:,}개'
    amount = '미확인' if size is None else f'{size:,} B'
    if size is not None and size >= 1024 ** 2:
        amount = f'{size / 1024 ** 2:,.1f} MiB ({size:,} B)'
    body = ('<section class="ui-panel" id="operations-workspaces" aria-labelledby="workspace-check-heading">'
            '<h2 id="workspace-check-heading">채점 작업 사본</h2>'
            f'<p role="status"><strong>{heading}</strong> · {note}</p>'
            '<p>제출·재채점·과제 검증에 쓰는 폴더를 셉니다. 처리 중이거나 실패한 작업과 이전 사본도 포함합니다. '
            '학생 제출 원본과 백업은 제외합니다.</p>')
    if check['checked_at']:
        body += ('<dl class="operations-health-grid">'
                 f'<div><dt>확인한 폴더</dt><dd>{count}</dd></div>'
                 f'<div><dt>파일 크기 합계</dt><dd>{amount}</dd></div>'
                 f'<div><dt>점검 시각 (KST)</dt><dd>{_time(check["checked_at"])}</dd></div></dl>')
    if csrf and status != 'running':
        body += (f'<form method="post" action="{WORKSPACE_CHECK_PATH}">'
                 f'<input type="hidden" name="csrf" value="{_e(csrf)}">'
                 '<button type="submit" class="ui-action secondary">채점 작업 사본 점검</button></form>')
    return body + (f'<p class="hint">점검은 파일을 변경하거나 삭제하지 않습니다. {WORKSPACE_CHECK_COOLDOWN}초 안에 '
                   '다시 점검하면 직전 결과를 표시합니다.</p></section>')


def _interruption_page(web, page):
    """Resolve the live count to actual sections without exposing individual receipts."""
    if not web.principal or web.principal.role != 'admin':
        raise PlatformAccessDenied('personal administrator required')
    title = '수업별 채점 중단'
    path = stops.PATH if page == 1 else f'{stops.PATH}/page/{page}'
    back = ('<div class="ui-actions"><a class="ui-action quiet" href="/instructor/operations#operations-grading">'
            '서버·실습실 운영으로</a>'
            f'<a class="ui-action secondary" href="{path}">다시 확인</a></div>')
    try:
        records = stops.by_course(web.operations.paths.database, page)
    except (sqlite3.Error, OSError, ValueError):
        raise PlatformAPIError(503, 'interruption_report_unavailable',
                               '채점 중단 목록을 조회하지 못했습니다. 잠시 후 다시 확인하세요.',
                               headers={'Retry-After': '3'}) from None
    if not records:
        if page > 1:
            return PlatformResponse(303, None, {'Location': stops.PATH})
        return title, ('<p role="status">현재 미해결 채점 중단이 없습니다.</p>'
                       '<p>직전에 복구한 답안은 처리 중일 수 있습니다. 운영 현황에서 대기·진행 건수를 확인하세요.</p>' + back)
    totals = records[0]
    body = (f'<p><strong>미해결 {totals["unresolved"]:,}건</strong> · 전체 기간 · 최근 중단 순</p>'
            '<p>최근 24시간의 처리 실패와 일부 겹칠 수 있습니다.</p>'
            '<details><summary>복구 전 확인 사항</summary>'
            '<p>이전 작업 종료와 실행 환경을 확인하고 원래 접수 한 건을 먼저 복구하세요. '
            '접수증이 있으면 재제출할 필요가 없습니다.</p>'
            '<p>복구 이력이 있는 접수도 포함합니다. 같은 문제가 반복되면 실행 기록을 먼저 대조하세요. '
            '이 목록은 열 때마다 갱신합니다.</p></details>')
    reviewable = bool(getattr(web, 'submission_review', None)) and getattr(web, 'assignments', None) is not None
    rows = []
    for record in records:
        key = record['course_key']
        available = (record['status'] == 'active' and isinstance(key, str)
                     and re.fullmatch(r'[a-z0-9_-]{1,96}', key))
        label = record['name'] or record['code'] or '수업 연결 확인 필요'
        meta = ' · '.join(str(value) for value in (record['code'] if record['name'] else '',
                          record['year'], record['semester'], record['section']) if value)
        name = f'<strong>{_e(label)}</strong>' + (f'<br><span class="ui-muted">{_e(meta)}</span>' if meta else '')
        if available and reviewable:
            target = web._base(record) + '/submissions/interrupted'
            action = (f'<a class="ui-action" href="{_e(target)}" aria-label="{_e(label)} {_e(meta)} 중단된 채점 확인">'
                      '중단된 채점 확인</a>')
        elif available:
            action = '제출 코드 검토 기능 연결을 확인하세요.'
        else:
            action = '수업 상태와 접수 기록을 확인하세요.'
        breakdown = '<br>'.join(f'{label} {record[field]:,}건' for field, label in (
            ('worker', '작업자 중단'), ('sandbox', '격리 실행 오류')) if record[field])
        if record['budget']:
            breakdown += f'<br><span class="ui-muted">그중 전체 시간 부족 {record["budget"]:,}건</span>'
        rows.append((name, f'{record["total"]:,}건', breakdown, f'{record["repeated"]:,}건',
                     _time(record['last_failure']), action))
    body += result_table(('수업·분반', '미해결', '중단 유형', '복구 이력 있음', '최근 중단 (KST)', '조치'),
                         rows, caption='수업별 미해결 채점')
    if page > 1:
        body += f'<a class="ui-action" href="{stops.PATH}/page/{page - 1}">이전 수업</a>'
    if page * stops.PAGE_SIZE < totals['groups']:
        body += f'<a class="ui-action" href="{stops.PATH}/page/{page + 1}">다음 수업</a>'
    return title, body + back


def request(web, method, path, form, session):
    if web.principal and web.principal.role != 'admin':
        if path in {'/instructor/operations/status', '/instructor/operations/seats/status'}:
            raise PlatformAPIError(403, 'operations_admin_required', '관리자 계정으로 운영 화면을 다시 여세요.')
        raise PlatformAccessDenied('administrator required')
    if path == WORKSPACE_CHECK_PATH:
        if not web.principal:
            raise PlatformAccessDenied('administrator required')
        if method != 'POST':
            raise PlatformAPIError(405, 'method_not_allowed', '운영 화면의 채점 작업 사본 점검 버튼을 사용하세요.')
        # InstructorWeb has verified the personal session, Origin and CSRF.
        if set(form) != {'csrf'}:
            raise PlatformAPIError(400, 'invalid_workspace_check', '채점 작업 사본 점검 요청을 확인하세요.')
        web.operations.check_workspace_copies()
        return PlatformResponse(303, None, {'Location': '/instructor/operations#operations-workspaces'})
    policy = SEAT_POLICY_PATH.fullmatch(path)
    if policy:
        if method != 'POST':
            raise PlatformAPIError(405, 'method_not_allowed', '기기 정책 저장 버튼을 사용하세요.')
        if set(form) != {'csrf', 'cleanup_mode'}:
            raise PlatformAPIError(400, 'invalid_seat_policy', '기기 정책 요청을 다시 확인하세요.')
        # Authentication, read-only role, Origin and CSRF checks run in the
        # existing InstructorWeb boundary before dispatching this mutation.
        web.operations.set_seat_policy(policy[1], form['cleanup_mode'],
            actor=web.principal.user_id if web.principal else 'shared_operator')
        return PlatformResponse(303, None, {'Location': '/instructor/operations#operations-seats'})
    if path == '/instructor/operations/readiness':
        if method != 'POST':
            raise PlatformAPIError(405, 'method_not_allowed', '준비 점검 버튼으로 점검을 시작하세요.')
        if set(form) - {'csrf', 'python_check'} or form.get('python_check', 'yes') != 'yes':
            raise PlatformAPIError(400, 'invalid_readiness_request', '준비 점검 요청을 다시 확인하세요.')
        with_python = 'python_check' in form
        if with_python and not web.operations.readiness.python_available:
            raise PlatformAPIError(409, 'python_check_disabled', '현재 서버는 격리된 Python 과제 검증을 지원하지 않습니다.')
        started = web.operations.check_readiness(with_python=with_python)
        target = 'classroom-readiness' if started else 'readiness-not-started'
        return PlatformResponse(303, None, {'Location': '/instructor/operations#' + target})
    if method != 'GET':
        raise PlatformAPIError(405, 'method_not_allowed', '운영 현황은 조회만 가능합니다.')
    listing = INTERRUPTION_PATH.fullmatch(path)
    if listing:
        if form:
            raise PlatformAPIError(400, 'invalid_interruption_request', '운영 화면에서 다시 여세요.')
        return _interruption_page(web, int(listing[1] or 1))
    if path in (history.PATH, history.PATH + '.txt'):
        if not web.principal or web.principal.role != 'admin':
            raise PlatformAccessDenied('personal administrator required')
        if form:
            raise PlatformAPIError(400, 'invalid_history_request', '점검 이력 메뉴에서 다시 여세요.')
        entries, checking = web.operations.readiness.recent_checks()
        if path == history.PATH:
            return history.TITLE, history.render(entries, checking)
        return PlatformResponse(200, history.text(entries), {
            'Content-Type': 'text/plain; charset=utf-8',
            'Content-Disposition': 'attachment; filename="autograde-readiness.txt"',
        })
    if path in {'/instructor/operations/status', '/instructor/operations/seats/status'}:
        report = web.operations.snapshot()
        payload = _seat_status(report)
        if path == '/instructor/operations/status':
            # One observation for the board and the seat table. No diagnostics,
            # account identifiers, policy tokens or browser secrets are copied.
            payload = dict(schema='autograde-operations-board-v1', scope=session.get('scope'),
                           overview=live.overview(report, bool(web.principal)), inventory=payload,
                           readiness=report.get('readiness'))
        return PlatformResponse(200, json.dumps(payload, ensure_ascii=False),
            {'Content-Type': 'application/json; charset=utf-8'})
    if path == '/instructor/operations/readiness/status':
        return PlatformResponse(200, json.dumps(web.operations.snapshot()['readiness'], ensure_ascii=False),
            {'Content-Type': 'application/json; charset=utf-8'})  # HTTP boundary always sets no-store.
    if path.endswith('/closure-history.json'):
        return _closure_download(web)
    if path.endswith('/diagnostics.json'):
        return PlatformResponse(200, json.dumps(web.operations.diagnostics(), ensure_ascii=False),
            {'Content-Type': 'application/json; charset=utf-8',
             'Content-Disposition': 'attachment; filename="autograde-diagnostics.json"'})
    report = web.operations.snapshot()
    data = live.overview(report, bool(web.principal))
    body = live.heading(data, 'readiness' in report, personal=bool(web.principal))
    if 'readiness' in report:
        body += ('<p id="readiness-not-started" class="notice" role="status" tabindex="-1">'
                 '이미 점검 중이거나 재점검 대기 시간입니다. 이번 요청은 실행되지 않았습니다. '
                 'Python 예제 채점이 필요하면 재점검 가능 시점에 선택하고 다시 요청하세요.</p>')
        body += render_readiness(report['readiness'], session.get('csrf'),
                                 history_path=history.PATH if web.principal else None)
    body += live.latency_panel(data) + live.health_panel(data) + live.listener_panel(data)
    if getattr(web, 'plugins', None) is not None:
        body += '<div class="ui-toolbar"><a class="ui-action secondary" href="/instructor/admin/plugins">기관 플러그인 설정</a></div>'
    if web.principal and web.principal.role == 'admin':
        if 'workspace_check' in report:
            body += _workspace_check_panel(report['workspace_check'], session.get('csrf'))
        body += _closure_panel()
    body += render_seats(report['seats'], session.get('csrf'))
    body += support_panel(report, data['support_text'])
    return '서버·실습실 운영', body
