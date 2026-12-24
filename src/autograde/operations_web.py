"""Administrator-only operations screen using the existing portal shell."""
from html import escape
import json
import re
from datetime import datetime, timedelta, timezone

from .platform_service import PlatformAPIError, PlatformResponse
from .platform_state import PlatformAccessDenied
from .operations_readiness import submission_pool_counts
from .operations_readiness_view import render as render_readiness
from .operations_seats_view import render_seats, seat_view

SEAT_POLICY_PATH = re.compile(r'/instructor/operations/seats/([a-z0-9][a-z0-9_-]{0,63})/policy')

ALERTS = {'workers_unavailable': '채점·과제 검증 서비스 확인 필요', 'storage_low': '저장 공간 부족',
    'storage_unknown': '저장 공간 미확인', 'queue_wait_high': '5분 이상 채점 대기',
    'grading_failures': '최근 24시간 채점 처리 오류', 'database_unavailable': '데이터베이스 조회 실패',
    'backup_attention': '백업 실패·미실행 또는 36시간 경과', 'seat_attention': '기기 정리·업데이트 실패',
    'seat_reporting_attention': '기기 보고 없음·지연 또는 보고 내용 확인 필요',
    'seat_state_unknown': '기기 정리·업데이트 상태 미확인',
    'seat_policy_pending': '기기 정리 정책 적용 대기',
    'seat_registry_unavailable': '기기 등록부 조회 실패 · 백업 복원 또는 저장소 점검 필요'}
STATES = {'unknown': '미확인', 'ok': '정상', 'failed': '실패', 'current': '적용됨',
    'pending': '대기', 'unreported': '보고 없음', 'recent': '최근 보고', 'stale': '보고 지연',
    'verified': '검증됨', 'configured-unverified': '설정됨 · 상태 점검 필요', 'not-configured': '미설정',
    'invalid_report': '보고 내용 확인 필요'}
ALERT_ACTIONS = {
    'workers_unavailable': ('제출물 채점 작업자와 과제 검증 서비스의 실행 상태를 각각 확인하세요.', 'operations-health', '운영 상태 확인'),
    'storage_low': ('남은 공간과 자료 보존 정책을 확인하고 저장 공간을 확보하세요.', 'operations-health', '저장 공간 확인'),
    'storage_unknown': ('저장소 연결과 접근 권한을 점검하세요.', 'operations-health', '저장소 상태 확인'),
    'queue_wait_high': ('대기 건수와 작업자 상태를 함께 확인하세요.', 'operations-grading', '채점 대기 확인'),
    'grading_failures': ('처리 실패 건수를 확인하고 지원용 진단과 서버 로그를 검토하세요.', 'operations-grading', '처리 현황 확인'),
    'database_unavailable': ('데이터베이스 연결·접근 권한과 서버 로그를 확인하세요.', 'operations-health', '운영 상태 확인'),
    'backup_attention': ('최근 시도와 마지막 검증 성공 시각을 확인하고 백업 작업을 점검하세요.', 'operations-health', '백업 상태 확인'),
    'seat_attention': ('실패한 좌석의 정리·업데이트 상태를 확인하세요.', 'operations-seats', '실습실 기기 확인'),
    'seat_reporting_attention': ('사용 중인 좌석의 보고기 실행·서버 연결과 마지막 보고 시각을 확인하세요. 미보고·지연만으로 기기 고장이나 연결 끊김을 단정하지 않습니다.', 'operations-seats', '기기 보고 확인'),
    'seat_state_unknown': ('최근 보고를 받았지만 정리 또는 업데이트 결과가 미확인입니다. 해당 좌석에서 실행 결과와 다음 보고를 확인하세요.', 'operations-seats', '미확인 상태 확인'),
    'seat_policy_pending': ('서버 설정과 이번 IDE 실행이 보고한 정리 시점이 다릅니다. 실습을 마친 뒤 IDE를 다시 실행하고 적용 보고를 확인하세요.', 'operations-seats', '정리 정책 확인'),
    'seat_registry_unavailable': ('기기 등록부 조회 실패는 보고 없음과 다릅니다. 저장소 상태와 복원 절차를 점검하세요.', 'operations-seats', '기기 등록부 확인'),
}


def matches(path):
    return path in {'/instructor/operations', '/instructor/operations/diagnostics.json',
                   '/instructor/operations/closure-history.json',
                   '/instructor/operations/seats/status',
                   '/instructor/operations/readiness', '/instructor/operations/readiness/status'} or bool(SEAT_POLICY_PATH.fullmatch(path))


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


def _version(value):
    return '미확인' if value in {None, '', 'unknown'} else _e(value)


def _badge(state):
    tone = {'ok': 'success', 'verified': 'success', 'current': 'success',
            'failed': 'error', 'pending': 'warning', 'stale': 'warning', 'invalid_report': 'warning',
            'configured-unverified': 'warning', 'recent': 'info'}.get(state, 'neutral')
    return '<span class="ui-badge" data-tone="' + tone + '">' + _e(STATES[state]) + '</span>'


def _grading_panel(grading):
    panel = ('<section class="ui-panel" id="grading-latency" aria-labelledby="grading-latency-title">'
             '<h2 id="grading-latency-title">접수부터 채점 완료까지</h2>')
    timing = grading.get('receipt_to_graded_24h')
    if not timing:
        return panel + '<p>채점 시간을 확인할 수 없습니다. 데이터베이스 상태를 확인하세요.</p></section>'
    count = timing['samples']
    if count:
        def seconds(value):
            return '0.01초 미만' if value < .01 else f'{value:,.2f}초'
        panel += ('<dl class="operations-health-grid">'
                  f'<div><dt>평균 소요 시간</dt><dd>{seconds(timing["mean_seconds"])}</dd></div>'
                  f'<div><dt>95%가 완료된 시간</dt><dd>{seconds(timing["p95_seconds"])}</dd></div>'
                  f'<div><dt>측정한 제출</dt><dd>{count:,}건</dd></div>'
                  f'<div><dt>채점 완료 · 미공개</dt><dd>{grading["graded_unpublished_24h"]:,}건</dd></div></dl>'
                  f'<p class="hint">최근 24시간에 접수해 채점이 끝난 제출 중 최근 {timing["limit"]}건까지 측정합니다. '
                  '작업자 배정을 기다린 시간은 포함하고 채점 후 결과 공개까지 기다린 시간은 제외합니다.</p>')
    elif not timing['unavailable']:
        panel += '<p>최근 24시간에 접수한 제출 중 채점이 끝난 건이 없습니다.</p>'
    if timing['unavailable']:
        panel += (f'<p class="hint">시각을 확인할 수 없는 {timing["unavailable"]:,}건은 측정에서 제외했습니다. '
                  '서버 시계와 접수·채점 기록을 확인하세요.</p>')
    if grading.get('queued') or grading.get('running'):
        panel += '<p>접수번호가 있는 학생은 채점 대기 중에 다시 제출할 필요가 없습니다. 대기가 길어지면 채점 작업자 상태를 확인하세요.</p>'
    if grading.get('graded_unpublished_24h'):
        panel += '<p>미공개 건수는 24시간 접수분 전체 기준입니다. 과제의 수동 공개 설정과 마감 후 공개 시점을 확인하세요.</p>'
    return panel + '</section>'


def _http_panel(http):
    transport = {'builtin-pilot': '내장 파일럿 서버', 'uvicorn-asgi': 'Uvicorn · ASGI'}[http['transport']]
    body = ('<section class="ui-panel" aria-labelledby="operations-http">'
            '<h2 id="operations-http">웹·IDE 요청 처리 <span class="ui-badge" data-tone="info">'
            + transport + '</span></h2>'
            '<p class="hint">처리 중과 대기는 현재 건수 / 한도입니다. 나머지는 서버 시작 후 누적 건수입니다.</p>'
            '<dl class="operations-health-grid">')
    for role, label in (('web', '교수자·학생 웹'), ('api', '학생 IDE API')):
        row = http[role]
        waiting = (f"{row['waiting']:,} / {row['wait_limit']:,}" if row['wait_limit'] else '허용 안 함')
        body += (f'<div><dt>{label}</dt>'
                 f"<dd>처리 중 {row['active']:,} / {row['limit']:,} · 대기 {waiting}</dd>"
                 f"<dd>처리 완료 {row['completed']:,}건 · 2초 이상 {row['slow']:,}건</dd>"
                 f"<dd>접수 거절 {row['rejected']:,}건 · 읽기 시간 초과 {row['timeouts']:,}건</dd></div>")
    return body + (
        '</dl><details><summary>수치 해석과 대응 방법</summary>'
        '<p>처리 완료에는 오류 응답과 교실 실시간 연결 종료도 포함합니다. 2초 이상에는 실시간 연결을 제외합니다. '
        '채점 대기 건수는 위의 채점 현황에서 확인하세요.</p>'
        '<p>현황을 새로고침해 변화를 확인하세요. 접수 거절이 늘면 요청 한도와 서버 재시작 여부를 확인하세요. '
        '읽기 시간 초과는 요청 본문이 제때 도착하지 않은 경우입니다. 실습실 연결과 프록시 설정을 확인하세요.</p>'
        '</details></section>')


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


def request(web, method, path, form, session):
    if web.principal and web.principal.role != 'admin':
        if path == '/instructor/operations/seats/status':
            raise PlatformAPIError(403, 'operations_admin_required', '관리자 계정으로 운영 화면을 다시 여세요.')
        raise PlatformAccessDenied('administrator required')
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
        web.operations.check_readiness(with_python=with_python)
        return PlatformResponse(303, None, {'Location': '/instructor/operations#classroom-readiness'})
    if method != 'GET':
        raise PlatformAPIError(405, 'method_not_allowed', '운영 현황은 조회만 가능합니다.')
    if path == '/instructor/operations/seats/status':
        report = web.operations.snapshot()
        return PlatformResponse(200, json.dumps({
            'schema': 'autograde-seats-status-v1',
            'available': 'seat_registry_unavailable' not in report['alerts'],
            'observed_at': report['observed_at'],
            'seats': [seat_view(seat) for seat in report['seats']],
        }, ensure_ascii=False), {'Content-Type': 'application/json; charset=utf-8'})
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
    body = '<p class="portal-intro">채점 지연·저장 공간·백업·실습실 기기를 확인합니다. 접속 보고가 없으면 정상으로 간주하지 않습니다.</p>'
    body += ('<div class="ui-toolbar"><a class="ui-action secondary" href="/instructor/operations">현황 새로고침</a>'
             '<a class="ui-action secondary" href="/instructor/operations/diagnostics.json">지원용 진단 다운로드</a>')
    if getattr(web, 'plugins', None) is not None:
        body += '<a class="ui-action secondary" href="/instructor/admin/plugins">기관 플러그인 설정</a>'
    body += '</div>'
    body += '<p class="hint">페이지 관측 시각: ' + _time(report['observed_at']) + ' KST · 운영 현황과 확인할 항목은 페이지를 불러온 시점의 정보입니다. 실습실 기기 목록은 별도로 갱신됩니다. 진단에는 학생 정보·코드·계정 비밀이 포함되지 않습니다.</p>'
    if 'readiness' in report:
        body += render_readiness(report['readiness'], session.get('csrf'))
    if report['alerts']:
        body += '<section class="ui-panel" aria-labelledby="operations-attention"><h2 id="operations-attention">확인할 항목 <span class="ui-badge" data-tone="warning">' + str(len(report['alerts'])) + '건</span></h2><ul class="operations-alerts">'
        for item in report['alerts']:
            label = ALERTS.get(item, item)
            guidance, target, action = ALERT_ACTIONS.get(item, ('지원용 진단과 서버 로그를 확인하세요.', 'operations-health', '운영 상태 확인'))
            body += ('<li><div><strong>' + _e(label) + '</strong><p class="ui-muted">' + _e(guidance) + '</p></div>'
                     '<a class="ui-action quiet" href="#' + target + '" aria-label="' + _e(label + ' · ' + action) + '">' + action + '</a></li>')
        body += '</ul></section>'
    grading = report['grading'] or {}
    disk = report['storage'] or {}
    cards = [('채점 대기', grading.get('queued')), ('채점 중', grading.get('running')),
             ('최장 대기 (초)', '대기 없음' if grading.get('queued') == 0 else grading.get('oldest_wait_seconds')),
             ('24시간 접수', grading.get('received_24h')), ('24시간 처리 실패', grading.get('failed_24h')),
             ('남은 공간 (GiB)', round(disk['free_bytes'] / 1024 ** 3, 1) if disk else None)]
    body += '<dl class="portal-metrics" id="operations-grading" aria-label="채점·저장 공간 현황">' + ''.join('<div><dt>' + _e(label) + '</dt><dd>' + _e(value) + '</dd></div>' for label, value in cards) + '</dl>'
    body += _grading_panel(grading)
    pool = submission_pool_counts(report)
    counts = f'{pool[0]} / {pool[1]}' if pool else '미확인'
    body += ('<section class="ui-panel" id="operations-health"><h2>운영 상태</h2>'
             '<dl class="operations-health-grid"><div><dt>제출물 채점 작업자 (가동 / 설정)</dt>'
             f'<dd>{counts}</dd></div><div><dt>정상 서비스 (정상 / 등록)</dt><dd>'
             + _e(report['workers']['healthy']) + ' / ' + _e(report['workers']['registered']) + '</dd></div>')
    body += '<div><dt>최근 백업 시도</dt><dd>' + _badge(report['backup']['status']) + '</dd></div>'
    body += '<div><dt>마지막 백업 검증 성공 (KST)</dt><dd>' + _time(report['backup']['last_success_at']) + '</dd></div>'
    body += '<div><dt>학생 원격 실행공간</dt><dd>' + _badge(report['runtime']) + '</dd></div>'
    body += '<div><dt>남은 저장 공간</dt><dd>' + (f'{disk["free_bytes"] / 1024 ** 3:.1f} GiB' if disk else '미확인') + '</dd></div>'
    body += ('</dl><p class="hint">제출물 채점 작업자는 여러 수업이 함께 사용합니다. '
             '실제로 채점 중인 건수는 위의 채점 현황에서 확인하세요.</p>'
             '<p class="hint">백업 검증과 별도로 복원 시험과 운영체제별 인수 시험을 진행하세요.</p></section>')
    if web.principal and web.principal.role == 'admin':
        body += _closure_panel()
    if 'http' in report:
        body += _http_panel(report['http'])
    body += render_seats(report['seats'], session.get('csrf'))
    return '서버·실습실 운영', body
