"""Project one cached operations observation onto an administrator-only, text-only board."""
from datetime import datetime, timedelta, timezone
from html import escape
from .operations import attachment_transfer_counts
from .operations_interruptions import PATH as INTERRUPTIONS_PATH, checked_counts
from .operations_support import interruption_lines, support_text

from .operations_readiness import (backup_changes, backup_ide, backup_publication_detail, backup_report_detail,
                                   backup_rubric_detail, grading_slot_counts, submission_pool_counts)

ALERTS = {'workers_unavailable': '채점·과제 검증 서비스 확인 필요', 'storage_low': '저장 공간 부족',
    'storage_unknown': '저장 공간 미확인', 'queue_wait_high': '채점 대기 5분 초과',
    'grading_running_long': '채점 진행 5분 초과',
    'grading_time_unknown': '채점 시각 일부 미확인',
    'grading_interrupted': '미해결 채점 중단',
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
    'queue_wait_high': ('작업자 가동 수와 동시 채점 한도를 확인하세요. 이미 접수된 답안은 다시 제출하지 않아도 됩니다.', 'operations-health', '작업자 확인'),
    'grading_running_long': ('실행 제한 시간과 작업자 로그를 확인하세요. 장시간 실행만으로 실패가 확정되지는 않습니다.', 'operations-health', '실행 상태 확인'),
    'grading_time_unknown': ('누락된 건을 제외한 최장 시간입니다. 서버 시계와 접수·재처리 기록을 대조하세요.', 'grading-latency', '누락 건수 확인'),
    'grading_interrupted': ('점수는 미정이며 학생의 재제출은 필요하지 않습니다. 이전 작업 종료와 채점 환경을 확인하세요. '
                            '담당 교수자에게 수업 개요의 ‘중단된 채점 확인’에서 기존 접수의 복구 가능 여부를 확인하도록 안내하세요.',
                            'grading-latency', '중단 유형 확인'),
    'grading_failures': ('처리 실패 건수를 확인하고 지원용 진단과 서버 로그를 검토하세요.', 'operations-grading', '처리 현황 확인'),
    'database_unavailable': ('데이터베이스 연결·접근 권한과 서버 로그를 확인하세요.', 'operations-health', '운영 상태 확인'),
    'backup_attention': ('최근 시도와 마지막 검증 성공 시각을 확인하고 백업 작업을 점검하세요.', 'operations-health', '백업 상태 확인'),
    'seat_attention': ('실패한 좌석의 정리·업데이트 상태를 확인하세요.', 'operations-seats', '실습실 기기 확인'),
    'seat_reporting_attention': ('사용 중인 좌석의 보고기 실행·서버 연결과 마지막 보고 시각을 확인하세요. 미보고·지연만으로 기기 고장이나 연결 끊김을 단정하지 않습니다.', 'operations-seats', '기기 보고 확인'),
    'seat_state_unknown': ('최근 보고를 받았지만 정리 또는 업데이트 결과가 미확인입니다. 해당 좌석에서 실행 결과와 다음 보고를 확인하세요.', 'operations-seats', '미확인 상태 확인'),
    'seat_policy_pending': ('서버 설정과 이번 IDE 실행이 보고한 정리 시점이 다릅니다. 실습을 마친 뒤 IDE를 다시 실행하고 적용 보고를 확인하세요.', 'operations-seats', '정리 정책 확인'),
    'seat_registry_unavailable': ('기기 등록부 조회 실패는 보고 없음과 다릅니다. 저장소 상태와 복원 절차를 점검하세요.', 'operations-seats', '기기 등록부 확인'),
}


# Keep service failures above historical submission errors and individual seat warnings.
PRIORITY = ('database_unavailable', 'storage_low', 'workers_unavailable', 'grading_interrupted', 'grading_running_long',
            'queue_wait_high', 'grading_time_unknown', 'storage_unknown', 'backup_attention',
            'seat_registry_unavailable', 'grading_failures', 'seat_attention')


def _alerts(report, personal, interruptions):
    result = []
    active = set(report['alerts'])
    # These populations can overlap. Combine the actions without subtracting one count from the other.
    combined = 'grading_interrupted' in active and 'grading_failures' in active
    if combined:
        active.remove('grading_failures')
    for key in dict.fromkeys((*PRIORITY, *ALERTS)):
        if key not in active:
            continue
        label = ALERTS[key]
        guidance, target, action = ALERT_ACTIONS[key]
        if key == 'grading_interrupted':
            count = _number(interruptions['total'], '건') if interruptions and interruptions['total'] else '건수 미확인'
            label += ' · ' + count
            if combined:
                recent = _number((report.get('grading') or {}).get('failed_24h'), '건')
                guidance += f' 최근 24시간 접수분의 처리 실패({recent})도 서버 로그에서 확인하세요.'
        if key == 'backup_attention' and (problem := backup_ide(report['backup'])[1]):
            label, guidance = problem
            if report['backup']['coverage'] == 'closure_changed' and personal:
                target, action = 'operations-closure-history', '파기 이력 확인'
        result.append(dict(key=key, label=label, guidance=guidance, target=target, action=action))
    if active - ALERTS.keys():
        result.append(dict(key='unknown', label='추가 운영 경고', guidance='지원용 진단과 서버 로그를 확인하세요.',
                           target='operations-health', action='운영 상태 확인'))
    return result


def _time_text(value):
    try:
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is not None:
            return stamp.astimezone(timezone(timedelta(hours=9))).strftime('%Y.%m.%d %H:%M:%S')
    except (AttributeError, OverflowError, TypeError, ValueError):
        pass
    return '미확인'


def _number(value, unit=''):
    return f'{value:,}{unit}' if type(value) is int and value >= 0 else '미확인'


def _duration(total, seconds):
    if total == 0:
        return '없음'
    if type(seconds) is not int or seconds < 0:
        return '미확인'
    minutes, remainder = divmod(seconds, 60)
    return f'{minutes:,}분 {remainder:02}초' if minutes else f'{seconds}초'


def _metrics(grading):
    return [
        ('채점 대기', _number(grading.get('queued'), '건')),
        ('최장 대기', _duration(grading.get('queued'), grading.get('oldest_wait_seconds'))),
        ('채점 중', _number(grading.get('running'), '건')),
        ('최장 진행', _duration(grading.get('running'), grading.get('oldest_running_seconds'))),
        ('24시간 접수', _number(grading.get('received_24h'), '건')),
        ('24시간 처리 실패', _number(grading.get('failed_24h'), '건')),
    ]


def _grading_flow(report, interruptions):
    """Explain the current stage without treating two different samples as one queue."""
    grading = report.get('grading') or {}
    alerts = report['alerts']
    pool = submission_pool_counts(report)
    slots = grading_slot_counts(report.get('grading_slots'))

    def message(tone, label, guidance):
        return dict(tone=tone, label=label, guidance=guidance)

    if 'database_unavailable' in alerts or report.get('database') != 'readable':
        return message('error', '집계 불가', '접수·채점 기록을 읽지 못했습니다. 데이터베이스 연결과 접근 권한을 확인하세요.')
    if pool and pool[0] < pool[1]:
        return message('error', '채점 작업자 부족',
                       f'설정한 {pool[1]}개 중 {pool[0]}개가 가동 중입니다. 작업자 시작·중단 기록을 확인하세요.')
    if 'workers_unavailable' in alerts:
        return message('error', '채점 서비스 점검 필요',
                       '제출물 채점과 교수자 과제 검증 서비스의 가동 상태를 각각 확인하세요.')
    marked = 'grading_interrupted' in alerts
    if (marked or 'interruptions' in grading) and (not interruptions or bool(interruptions['total']) != marked):
        return message('warning', '채점 중단 확인 필요', '미해결 건수를 확인하지 못했습니다. 집계와 접수 기록을 대조하세요.')
    if marked:
        return message('warning', '채점 중단',
                       f'접수일과 관계없이 현재 {interruptions["total"]:,}건이 미해결입니다. '
                       f'작업자 중단 {interruptions["worker"]:,}건 · 격리 실행 오류 {interruptions["sandbox"]:,}건')
    # The alert thresholds and retry start times belong to OperationsService.
    delayed = 'queue_wait_high' in alerts
    if 'grading_running_long' in alerts:
        return message('warning', '대기·실행 지연' if delayed else '채점 실행 지연',
                       ('대기와 채점이 각각 5분을 넘긴 답안이 있습니다. ' if delayed else
                        '채점을 시작한 지 5분이 넘은 답안이 있습니다. ') +
                       '과제 실행 제한과 작업자 로그를 확인하세요. 처리 중인 답안은 그대로 두세요.')
    if delayed:
        return message('warning', '채점 시작 지연',
                       '5분 넘게 채점을 기다리는 답안이 있습니다. 작업자 로그와 동시 채점 한도를 확인하세요.')
    if 'grading_time_unknown' in alerts:
        return message('warning', '채점 시간 확인 필요', '일부 답안의 시간을 측정하지 못했습니다. 서버 시계와 처리 기록을 확인하세요.')

    queued, running = grading.get('queued'), grading.get('running')
    if any(type(n) is not int or n < 0 for n in (queued, running)):
        return message('warning', '채점 현황 미확인', '집계를 다시 확인하세요. 수치가 계속 보이지 않으면 서버 로그를 점검하세요.')
    if queued:
        if slots and slots['in_use'] == slots['limit']:
            return message('info', '동시 채점 한도 사용 중',
                           f'채점·검증용 실행 공간 {slots["limit"]}개를 모두 사용 중입니다. '
                           '접수번호가 있는 답안은 다시 제출할 필요가 없습니다.')
        return message('info', '채점 시작 대기',
                       '접수한 답안이 채점 시작을 기다립니다. 다음 집계에서도 대기 건수가 줄지 않으면 작업자 상태를 확인하세요.')
    if running:
        return message('info', '채점 진행 중', '집계 시점에 채점 시작을 기다리는 답안이 없습니다. 채점이 끝나면 공개 설정에 따라 점수가 표시됩니다.')
    if grading.get('graded_unpublished_24h'):
        return message('info', '결과 공개 대기', '채점은 끝났습니다. 점수가 보이지 않으면 과제의 수동 공개 설정과 공개 시점을 확인하세요.')
    return message('neutral', '대기 없음', '집계 시점에 채점 대기 중이거나 채점 중인 답안이 없습니다.')


def _latency(grading):
    def seconds(value):
        return '0.01초 미만' if value < .01 else f'{value:,.2f}초'

    rows, messages = [], []
    timing = grading.get('receipt_to_graded_24h')
    if not timing:
        messages.append('채점 시간을 확인할 수 없습니다. 데이터베이스 상태를 확인하세요.')
    elif timing['samples']:
        rows.extend([('평균 소요 시간', seconds(timing['mean_seconds'])),
                     ('95%가 완료된 시간', seconds(timing['p95_seconds'])),
                     ('측정한 제출', _number(timing['samples'], '건'))])
        messages.append(f'최근 24시간에 접수해 채점이 끝난 제출 중 최근 {timing["limit"]}건까지 측정합니다. '
                        '처음 접수한 시각부터 계산하며 결과 공개까지 기다린 시간은 제외합니다.')
    elif not timing['unavailable']:
        messages.append('최근 24시간에 접수한 제출 중 채점이 끝난 건이 없습니다.')
    # Publication is independent of whether the individual elapsed times were usable.
    if 'graded_unpublished_24h' in grading:
        rows.append(('채점 완료 · 미공개', _number(grading['graded_unpublished_24h'], '건')))
    if timing and timing['unavailable']:
        messages.append(f'시각을 확인할 수 없는 {timing["unavailable"]:,}건은 측정에서 제외했습니다. 서버 시계와 접수·채점 기록을 확인하세요.')
    if grading.get('wait_time_unavailable') or grading.get('running_time_unavailable'):
        messages.append(f"최장 시간에서 제외한 제출은 대기 {grading['wait_time_unavailable']:,}건, 진행 {grading['running_time_unavailable']:,}건입니다.")
    if grading.get('queued') or grading.get('running'):
        messages.append('접수번호가 있는 학생은 채점 대기 중에 다시 제출할 필요가 없습니다. 재처리한 제출은 마지막 요청부터 대기 시간을 계산합니다.')
    if grading.get('graded_unpublished_24h'):
        messages.append('미공개 건수는 24시간 접수분 전체 기준입니다. 과제의 수동 공개 설정과 마감 후 공개 시점을 확인하세요.')
    return rows, messages


def _health(report):
    pool = submission_pool_counts(report)
    workers, disk, backup = report['workers'], report['storage'], report['backup']
    rows = [
        ('제출물 채점 작업자 (가동 / 설정)', f'{pool[0]} / {pool[1]}' if pool else '미확인'),
        ('정상 서비스 (정상 / 등록)', f"{workers['healthy']} / {workers['registered']}"),
    ]
    ide_rows, issue = backup_ide(backup)
    label = '확인 필요 · ' + issue[0] if issue else STATES.get(backup['status'], '미확인')
    if issue and backup.get('coverage') in ('ide_changed', 'ide_unknown'):
        label = '검증 성공 · 이후 변경 있음' if backup['coverage'] == 'ide_changed' else '검증 성공 · 이후 변경 미확인'
    _, counts, followup = backup_changes(backup)
    guidance = issue[1] if issue else followup
    # Keep the live board's 10–12 row contract, including optional grading slots.
    if rubric := backup_rubric_detail(backup):
        guidance = rubric + ' · ' + guidance
    if detail := backup_publication_detail(backup):
        guidance = detail + ' · ' + guidance
    if detail := backup_report_detail(backup):
        guidance = detail + ' · ' + guidance
    rows.extend([
        ('최근 백업 시도', label),
        ('마지막 백업 검증 성공 (KST)', _time_text(backup['last_success_at'])),
        ('백업 이후 정식 제출 기록', counts),
        *ide_rows,
        ('백업 안내', guidance),
        ('학생 원격 실행공간', STATES.get(report['runtime'], '미확인')),
        ('남은 저장 공간', f'{disk["free_bytes"] / 1024 ** 3:.1f} GiB' if disk else '미확인'),
    ])
    # An optional worker measurement must not move the backup rows on refresh.
    slots = grading_slot_counts(report.get('grading_slots'))
    if slots:
        rows.extend([('동시 채점 (사용 중 / 상한)', f"{slots['in_use']} / {slots['limit']}"),
                     ('동시 채점 실행 대기', _number(slots['waiting'], '건'))])
    return rows


def _listeners(http):
    if not http:
        return '', []
    engine = {'builtin-pilot': '내장 파일럿 서버', 'uvicorn-asgi': 'Uvicorn · ASGI'}[http['transport']]
    rows = []
    for role, label in (('web', '교수자·학생 웹'), ('api', '학생 IDE API')):
        row = http[role]
        waiting = f"{row['waiting']:,} / {row['wait_limit']:,}" if row['wait_limit'] else '허용 안 함'
        rows.append((label, f"처리 중 {row['active']:,} / {row['limit']:,} · 대기 {waiting}",
                     f"처리 완료 {row['completed']:,}건 · 2초 이상 {row['slow']:,}건",
                     f"접수 거절 {row['rejected']:,}건 · 읽기 시간 초과 {row['timeouts']:,}건"))
    return engine, rows


def _request_wait(http):
    """Pending HTTP traffic can include reads and need not be student submissions."""
    if not http:
        return ''
    pending = [f'{label} {http[key]["waiting"]:,}건' for key, label in (('web', '웹'), ('api', 'IDE'))
               if http[key]['waiting']]
    if not pending:
        return ''
    return ' · '.join(pending) + '의 요청이 처리 순서를 기다립니다. 조회 요청도 포함하므로 채점 대기 건수에 더하지 마세요.'


def overview(report, personal):
    grading = report['grading'] or {}
    interruptions = checked_counts(grading.get('interruptions'))
    latency, notes = _latency(grading)
    # The existing polling client renders up to eight notes, including at most five latency notes.
    details = interruption_lines(grading, report['alerts'])
    if 'grading_interrupted' in report['alerts']:
        details.append('24시간 처리 실패는 최근 24시간 접수분만 셉니다. 미해결 중단과 겹칠 수 있어 합산하지 마세요.')
    notes = details + notes
    http = report.get('http')
    transport, listeners = _listeners(http)
    result = dict(metrics=_metrics(grading), flow=_grading_flow(report, interruptions), latency=latency, notes=notes,
                  health=_health(report),
                  transport=transport, listeners=listeners, request_wait=_request_wait(http),
                  alerts=_alerts(report, personal, interruptions), observed=_time_text(report['observed_at']),
                  support_text=support_text(report, ALERTS))
    logins = http and http['web'].get('student_login_requests')
    if logins:
        result['student_login_requests'] = [
            ('로그인 성공 (200)', f"{logins['succeeded']:,}건"),
            ('요청 거부 (429 외 4xx)', f"{logins['rejected']:,}건"),
            ('시도 제한 (429)', f"{logins['limited']:,}건"),
            ('인증 혼잡 (503)', f"{logins['auth_busy']:,}건"),
            ('기타 서버 혼잡 (503)', f"{logins['service_busy']:,}건"),
            ('그 밖의 응답', f"{logins['failed']:,}건"),
        ]
    transfers = http and attachment_transfer_counts(http['web'])
    if transfers:
        result['attachment_transfers'] = [
            ('서버 쓰기 완료', _number(transfers['completed'], '건')),
            ('전송 중단', _number(transfers['interrupted'], '건')),
            ('그중 시간 초과', _number(transfers['timed_out'], '건')),
        ]
    counts = http and http['web'].get('submission_requests')
    if counts:
        result['submission_requests'] = [
            ('대기한 요청', f"{counts['waited']:,}건"),
            ('그중 대기 시간 초과', f"{counts['expired']:,}건"),
            ('대기열이 가득 차 거절', f"{counts['full']:,}건"),
            ('처리 중 503 응답', f"{counts['busy']:,}건"),
        ]
    return result


def _rows(name, rows, style='operations-health-grid', attrs=''):
    items = ''.join('<div><dt>' + escape(label) + '</dt>' + ''.join(
        '<dd>' + escape(text) + '</dd>' for text in values) + '</div>' for label, *values in rows)
    return f'<dl class="{style}" data-ops-group="{name}"{attrs}' + ('' if rows else ' hidden') + '>' + items + '</dl>'


def _issues(items):
    result = []
    for item in items:
        label, action = item['label'], item['action']
        result.append(f'<li data-ops-issue="{item["key"]}"><div><strong>{escape(label)}</strong>'
                      f'<p class="ui-muted">{escape(item["guidance"])}</p></div>'
                      f'<a class="ui-action quiet" href="#{item["target"]}" aria-label="{escape(label + " · " + action)}">'
                      + escape(action) + '</a></li>')
    return ''.join(result)


def heading(data, readiness, *, personal=False):
    links = [('operations-grading', '채점 현황')]
    if readiness:
        links.append(('classroom-readiness', '수업 준비'))
    links.extend([('grading-latency', '처리 시간'), ('operations-health', '서버·백업'),
                  ('operations-seats', '실습실 기기'), ('operations-support', '설치·지원')])
    nav = ''.join(f'<a href="#{key}">{name}</a>' for key, name in links)
    courses = (f'<a class="ui-action quiet" href="{INTERRUPTIONS_PATH}">수업별 채점 중단 확인</a>'
               if personal else '')
    count = len(data['alerts'])
    flow = data['flow']
    observed = data['observed']
    stamp = observed.replace('.', '-').replace(' ', 'T') + '+09:00'
    time = (f'<time datetime="{escape(stamp)}" data-ops-observed>{escape(observed)}</time>'
            if observed != '미확인' else '<span data-ops-observed>미확인</span>')
    return (
        f'<nav class="ops-links" id="operations-menu" tabindex="-1" aria-label="운영 화면 바로가기">{nav}</nav>'
        '<section data-ops-board id="operations-grading" aria-labelledby="ops-title" tabindex="-1">'
        '<div class="ops-top"><div><h2 id="ops-title">채점 현황</h2>'
        '<p class="ui-muted">서버 전체 · 집계 시각 ' + time + ' KST</p></div>'
        '<div class="ops-refresh"><span data-ops-state role="status">페이지를 연 시점의 정보입니다.</span>' + courses +
        '<button type="button" class="ui-action secondary" hidden data-ops-reload>현황 새로고침</button>'
        '<noscript><a href="/instructor/operations">현황 새로고침</a></noscript></div></div>'
        + _rows('metrics', data['metrics'], 'ops-metrics', ' aria-label="채점 현황"')
        + '<div class="ops-flow"><p role="status" aria-atomic="true">'
        f'<strong class="ui-badge" data-ops-flow data-tone="{escape(flow["tone"])}">{escape(flow["label"])}</strong>'
        f'<span data-ops-guidance>{escape(flow["guidance"])}</span></p>'
        '<p data-ops-request-wait' + ('' if data['request_wait'] else ' hidden') + '>'
        + escape(data['request_wait']) + '</p>'
        '<p class="ui-muted">제출 현황은 위 집계 시각 기준입니다. 기본 15초간 같은 집계를 사용하며, '
        '작업자·동시 채점·웹과 IDE 요청 수는 조회할 때마다 확인합니다.</p></div>'
        + '<div class="ops-attention" data-ops-warnings' + ('' if count else ' hidden') + '>'
        '<h3 id="operations-attention" tabindex="-1">확인할 항목 <span class="ui-badge" data-tone="warning" data-ops-count>'
        + str(count) + '건</span></h3><ul id="ops-alert-list" class="operations-alerts">' + _issues(data['alerts']) +
        '</ul><button type="button" hidden class="ui-action secondary" data-ops-more aria-expanded="false" '
        'aria-controls="ops-alert-list">모두 보기</button></div></section>')


def latency_panel(data):
    return ('<section class="ui-panel" id="grading-latency" tabindex="-1" aria-labelledby="grading-latency-title">'
            '<h2 id="grading-latency-title">접수부터 채점 완료까지</h2>'
            + _rows('latency', data['latency']) + '<div data-ops-notes>'
            + ''.join('<p class="hint">' + escape(text) + '</p>' for text in data['notes']) + '</div></section>')


def health_panel(data):
    return ('<section class="ui-panel" id="operations-health" tabindex="-1" aria-labelledby="operations-health-title">'
            '<h2 id="operations-health-title">운영 상태</h2>'
            + _rows('health', data['health'], attrs=' aria-labelledby="operations-health-title"') +
            '<details><summary>백업 시점과 제출 기록 확인 방법</summary>'
            '<p>접수·채점·공개 건수는 마지막 검증 백업 이후 각각 늘어난 기록입니다. '
            '한 제출이 여러 항목에 포함될 수 있어 합산하지 않습니다. 임시 저장본과 수업 자료는 집계에서 제외합니다.</p>'
            '<p>정식 제출 증가가 0건이어도 IDE 작업 저장본이나 확장 등록·승인·철회 이력이 바뀌면 새 백업이 필요합니다. '
            '‘비교 불가’나 ‘미확인’이면 최신 백업을 검증하고 복원 연습에서 두 이력을 대조하세요.</p>'
            '<p>성적표를 숨기거나 개인 자료의 수신자를 바꾸면 제출 건수가 같아도 새 백업이 필요합니다. '
            '학생이 자료를 내려받기만 한 경우에는 이 경고가 생기지 않습니다. '
            '파일 원본과 다운로드 이력은 서버 교체 전에 따로 대조하세요.</p>'
            '<p>이전 사본에 없는 기록이 있으면 수업 종료 후 제출과 채점이 모두 끝났는지 확인하세요. '
            '운영 담당자가 서비스를 중지한 뒤 새 백업을 만들고 별도 저장소에 보관합니다. '
            '수업을 보관하거나 삭제했다면 최신 파기 이력도 따로 보관하세요.</p>'
            '<p>비교할 수 없거나 건수가 0이어도 복원을 보장하지 않습니다. '
            '별도 장비에서 최신 원본과 복원 결과를 대조하세요.</p></details>'
            '<details id="operations-rehearsal"><summary>복원 연습 보고서 확인 방법</summary>'
            '<ol><li>운영 담당자가 마지막 수업 종료 후 중지한 서버의 최신 데이터 사본과 백업 대장의 SHA-256을 준비합니다.</li>'
            '<li>별도 장비에서 <code>rehearse-restore</code> 명령에 <code>--compare-data-root</code>와 '
            '<code>--report</code>를 지정합니다. 결과 HTML은 백업 폴더와 사본 밖에 저장합니다.</li>'
            '<li>공식 접수증·채점·공개 기록에서 백업에 없는 건, 백업에만 있는 건, 내용이 다른 건을 확인합니다. '
            '실습 보고서를 사용했다면 저장 버전도 확인합니다.</li></ol>'
            '<p><strong>공식 제출이 0건이어도</strong> 학생이 IDE에서 저장한 코드가 있을 수 있습니다. '
            '보고서의 ‘IDE 작업 저장본’에서 보존 버전을, ‘IDE 확장 배포’에서 교수자의 승인·철회 이력을 확인하세요. '
            '두 항목 모두 최신 사본과 대조를 통과해야 합니다. 학생 기기의 실제 설치 상태는 따로 확인하세요.</p>'
            '<p>중단 또는 미확인 상태라면 원본을 보존하고 최신 사본으로 다시 대조하세요. '
            '대조 통과 후에도 별도 장비에서 실제 로그인·제출·점수 조회까지 확인해야 합니다.</p></details>'
            '<details><summary>동시 채점과 실행 대기 해석</summary>'
            '<p>제출물 채점 작업자는 여러 수업이 함께 사용합니다. 학생 제출물 채점, 교수자 과제 검증과 이 화면의 Python 점검이 '
            '동시 채점 한도를 공유합니다. 실행 대기는 이 한도 때문에 기다리는 작업 수입니다. 위의 채점 대기 건수와 중복될 수 있습니다.</p>'
            '<p>여러 분반에 제출이 몰리면 대기열을 보충할 때 분반을 돌아가며 배정합니다. '
            '이미 배정된 작업은 중단하지 않으며 실행 시간에 따라 결과가 먼저 나오는 순서는 달라질 수 있습니다.</p></details></section>')


def _login_panel(rows):
    return ('<div data-ops-logins' + ('' if rows else ' hidden') + '>'
            '<h3 id="ops-login-title">학생 포털 로그인 · 서버 시작 후 누적</h3>'
            '<p class="hint">웹 서버가 받은 <code>POST /student/api/login</code> 요청 수입니다. '
            '같은 학생의 재시도도 포함합니다. Nginx에서 거절한 요청과 Google 로그인은 제외합니다.</p>'
            + _rows('student_login_requests', rows, attrs=' aria-labelledby="ops-login-title"') +
            '<details><summary>로그인이 안 될 때 확인할 사항</summary>'
            '<p>새로고침 전후에 어떤 건수가 늘어나는지 확인하세요. 학번이나 비밀번호를 공유받을 필요가 없습니다.</p>'
            '<ul><li><strong>요청 거부</strong> · 학생이 포털을 새로 열고 입력 정보와 로그인 방식을 확인하도록 안내하세요.</li>'
            '<li><strong>시도 제한</strong> · 반복 시도를 멈추고 화면에 안내된 시간이 지난 뒤 다시 시도하세요.</li>'
            '<li><strong>인증 혼잡</strong> · 비밀번호 확인 요청이 몰렸습니다. 몇 명씩 시간을 두고 로그인하도록 안내하세요.</li>'
            '<li><strong>기타 서버 혼잡</strong> · 위 웹 처리 대기·접수 거절 건수와 데이터베이스 잠금 기록을 확인하세요.</li>'
            '<li><strong>그 밖의 응답</strong> · 발생 시각과 응답의 요청 ID로 서버 로그를 대조하세요.</li></ul>'
            '<p>건수가 그대로라면 접속 주소와 프록시의 요청 제한, 웹 서버 연결 상태도 확인하세요.</p></details></div>')


def _attachment_panel(rows):
    return ('<div data-ops-attachments' + ('' if rows else ' hidden') + '>'
            '<h3 id="ops-attachment-title">웹 첨부파일 전송 · 서버 시작 후 누적</h3>'
            '<p class="hint">연습 ZIP처럼 웹 서버가 메모리에서 보내는 파일을 집계합니다. '
            '서버 쓰기가 끝나도 학생 기기에서 다운로드가 완료됐는지는 알 수 없습니다.</p>'
            + _rows('attachment_transfers', rows, attrs=' aria-labelledby="ops-attachment-title"') +
            '<details><summary>다운로드가 끊길 때 확인할 사항</summary>'
            '<p>전송 중단에는 시간 초과가 포함됩니다. 같은 파일을 다시 받으면 별도 건으로 집계합니다.</p>'
            '<p>학생 화면에 요청 ID가 보이면 서버 로그의 <code>http_attachment_interrupted</code>에서 '
            '같은 요청 ID를 찾으세요. 기록이 없으면 프록시와 실습실 네트워크도 확인하세요.</p></details></div>')


def listener_panel(data):
    submissions = data.get('submission_requests', [])
    return ('<section class="ui-panel" data-ops-http aria-labelledby="operations-http"'
            + ('' if data['listeners'] else ' hidden') + '>'
            '<h2 id="operations-http">웹·IDE 요청 처리 <span class="ui-badge" data-tone="info" data-ops-transport>'
            + escape(data['transport']) + '</span></h2>'
            '<p class="hint">처리 중과 대기는 현재 요청 수 / 한도입니다. 웹·IDE 요청 대기에는 조회도 포함되며, '
            '접수된 답안의 채점 대기와 별개입니다. 나머지는 서버 시작 후 누적 건수입니다.</p>'
            + _rows('listeners', data['listeners']) +
            _login_panel(data.get('student_login_requests', [])) +
            _attachment_panel(data.get('attachment_transfers', [])) +
            '<div data-ops-submissions' + ('' if submissions else ' hidden') + '>'
            '<h3>웹 답안 요청 · 서버 시작 후 누적</h3>'
            '<p class="hint">답안 제출·접수번호 조회·제출본 복원 요청을 집계합니다. '
            '같은 학생의 재시도도 포함하며 Nginx에서 발생한 오류는 제외합니다.</p>'
            + _rows('submission_requests', submissions) +
            '<p class="hint">시간 초과나 거절이 늘면 웹 처리 한도와 대기 시간을 확인하세요. '
            '처리 중 503은 대기 단계를 통과한 뒤 애플리케이션이 보낸 응답입니다. '
            '학생에게는 재제출 전에 ‘접수번호만 조회’를 누르도록 안내하세요.</p></div>'
            '<details><summary>수치 해석과 대응 방법</summary>'
            '<p>처리 완료에는 오류 응답과 교실 실시간 연결 종료도 포함합니다. 2초 이상에는 실시간 연결을 제외합니다. '
            '채점 대기 건수는 위의 채점 현황에서 확인하세요.</p>'
            '<p>접수 거절이 늘면 요청 한도와 서버 재시작 여부를 확인하세요. 읽기 시간 초과는 요청 본문이 제때 도착하지 않은 경우입니다. '
            '실습실 연결과 프록시 설정을 확인하세요.</p></details></section>')


STYLE = """
.ops-links{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;padding:0;margin:0 0 16px}
.ops-links a{display:flex;align-items:center;justify-content:center;min-height:44px;padding:7px 4px;text-align:center;color:var(--link);text-decoration:none;border:1px solid var(--border);border-radius:5px;background:var(--surface);font-size:14px;font-weight:600}
.ops-support{overflow-wrap:anywhere;word-break:keep-all}
.ops-identity{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:18px 0;padding:14px 0;border-block:1px solid var(--border)}
.ops-identity dt{color:var(--muted);font-size:14px}
.ops-identity dd{margin:4px 0 0;font-size:17px;font-weight:650}
.ops-identity code{color:inherit;background:transparent;padding:0;white-space:normal}
.ops-support details{border-top:1px solid var(--border);margin-top:14px;padding-top:8px}
.ops-support summary{cursor:pointer;min-height:44px;padding:10px 0;font-weight:650;color:var(--link)}
.ops-support textarea{display:block;width:100%;max-width:100%;box-sizing:border-box;resize:vertical;min-height:11rem;margin-block:6px;background:var(--soft);color:var(--text);border:1px solid var(--border);padding:12px;font:inherit;font-size:14px;line-height:1.6;font-variant-numeric:tabular-nums;white-space:pre-wrap;overflow-wrap:anywhere}
@supports(field-sizing:content){.ops-support textarea{field-sizing:content;max-height:30rem}}
.ops-support-actions{display:flex;gap:8px;flex-wrap:wrap}
.ops-support .ui-action{min-height:44px;margin:0;justify-content:center}
.ops-support [hidden]{display:none!important}
.ops-support [data-support-feedback]{font-size:14px;color:var(--muted);margin:10px 0 0}
.ops-support [data-support-feedback]:empty{margin:0}
.ops-links a:hover,.ops-links a:focus-visible{background:var(--soft);text-decoration:underline;text-underline-offset:4px}
.ops-links a[aria-current]{background:var(--soft);border-color:var(--accent);box-shadow:inset 0 -2px var(--accent)}
#operations-grading{margin:0 0 20px;word-break:keep-all;overflow-wrap:anywhere}
.ops-top,.ops-refresh{display:flex;align-items:center;gap:10px;justify-content:space-between;flex-wrap:wrap}
.ops-top h2{font-size:21px;margin:0}
.ops-top p,.ops-refresh{font-size:13px;color:var(--muted);margin:4px 0}
.ops-refresh .ui-action{margin:0;min-height:44px;justify-content:center}
[data-ops-state]{max-width:34em}
[data-ops-observed]{font-variant-numeric:tabular-nums}
[data-ops-board][data-current="false"] [data-ops-state]{color:var(--error,var(--text));font-weight:650}
.ops-metrics{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));margin:14px 0 0;background:var(--surface);border:1px solid var(--border);border-radius:6px;gap:1px}
.ops-metrics>div{padding:14px 12px;min-width:0;border-inline-start:1px solid var(--border)}
.ops-metrics dt{font-size:13px;color:var(--muted)}
.ops-metrics dd{margin:6px 0 0;font-size:clamp(17px,1.6vw,24px);letter-spacing:-.025em;font-weight:680;line-height:1.35;font-variant-numeric:tabular-nums}
.ops-metrics>div:first-child{border-inline-start:0}
.ops-flow p{margin:10px 0 0;font-size:14px;line-height:1.55}
.ops-flow p:first-child{display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 10px}
.ops-flow [data-ops-guidance]{flex:1 1 24em}
[data-ops-guidance],[data-ops-notes]{font-variant-numeric:tabular-nums;word-break:keep-all;overflow-wrap:anywhere}
#operations-grading:has([data-ops-issue="grading_interrupted"])~#grading-latency [data-ops-notes] p:first-child{margin-top:16px;padding-top:12px;border-top:1px solid var(--border);color:var(--text);font-size:15px;font-weight:650}
.ops-flow .ui-muted{margin-top:5px;font-size:13px}
.ops-attention{background:var(--surface);border:1px solid var(--border);border-left:4px solid var(--warning,var(--accent));border-radius:6px;padding:14px 18px 4px;margin-top:14px}
.ops-attention h3{font-size:16px;margin:0}
.ops-attention .operations-alerts li{padding:12px 0;font-size:14px}
.ops-attention .ui-action{justify-content:center;min-width:152px;min-height:44px}
.ops-attention .ui-badge{margin-left:6px}
.ops-attention button[data-ops-more]{margin:8px 0 10px;width:100%}
.ops-attention button[data-ops-more][hidden],.operations-alerts[data-compact=true] li:nth-child(n+3){display:none}
[data-ops-group] dd{overflow-wrap:anywhere}
[data-ops-submissions][hidden],[data-ops-logins][hidden],[data-ops-attachments][hidden]{display:none!important}
:is([data-ops-logins],[data-ops-attachments]){margin-top:20px;padding-top:16px;border-top:1px solid var(--border);overflow-wrap:anywhere;word-break:keep-all}
:is([data-ops-logins],[data-ops-attachments]) h3{margin-top:0}
:is([data-ops-logins],[data-ops-attachments]) code{white-space:normal}
:is([data-ops-group="student_login_requests"],[data-ops-group="attachment_transfers"]){grid-template-columns:repeat(3,minmax(0,1fr));gap:14px 20px}
:is([data-ops-group="student_login_requests"],[data-ops-group="attachment_transfers"])>div{display:grid;grid-template-rows:1fr auto;min-width:0}
:is([data-ops-logins],[data-ops-attachments]) details{margin-top:12px}
:is([data-ops-logins],[data-ops-attachments]) summary{padding-block:10px;cursor:pointer}
[data-ops-logins] li{margin-block:6px}
[data-ops-group][hidden],[data-ops-http][hidden],[data-ops-warnings][hidden],[data-ops-reload][hidden],#readiness-not-started:not(:target){display:none!important}
#readiness-not-started:target{display:block}
#operations-grading,#grading-latency,#operations-health,#classroom-readiness,#operations-seats,#readiness-not-started,#operations-closure-history{scroll-margin-block-start:6rem}
@media(max-width:1050px){
 .ops-links{grid-template-columns:repeat(3,minmax(0,1fr))}
 .ops-metrics{grid-template-columns:repeat(3,minmax(0,1fr))}
 .ops-metrics>div:nth-child(3n+1){border-inline-start:0}
 .ops-metrics>div:nth-child(n+4){border-top:1px solid var(--border)}
}
@media(max-width:680px){
 .ops-identity{grid-template-columns:1fr}
 .ops-support .ui-action{width:100%}
 [data-ops-group="student_login_requests"]{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
 [data-ops-group="attachment_transfers"]{grid-template-columns:1fr;gap:10px}
 [data-ops-group="attachment_transfers"]>div{grid-template-columns:minmax(0,1fr) auto;grid-template-rows:auto;gap:8px;align-items:baseline}
 .ops-links,.ops-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .ops-links a{padding:5px 4px;text-align:center}
 .ops-metrics>div{padding:11px}
 .ops-metrics>div:nth-child(even){border-inline-start:1px solid var(--border)}
 .ops-metrics>div:nth-child(odd){border-inline-start:0}
 .ops-metrics>div:nth-child(n+3){border-top:1px solid var(--border)}
 .ops-refresh{width:100%}
 .ops-refresh .ui-action{flex:1 1 auto}
 .ops-refresh [data-ops-state]{flex:1 1 112px}
 .ops-attention .operations-alerts li{flex-direction:column;align-items:stretch}
 .ops-attention .ui-action{width:100%}
}
"""
