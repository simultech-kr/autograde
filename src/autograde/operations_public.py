"""Public classroom routes shared by the operator CLI and the authenticated readiness view."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .operations_probe import probe_health


PROBE_TIMEOUT = 3.0
RENEWAL_WINDOW_DAYS = 14
_KST = timezone(timedelta(hours=9))
_LABELS = {'public_next': '공개 화면 주소', 'public_web': '공개 웹 주소',
           'public_api': '공개 채점 API 주소', 'ide_api': 'IDE 연결 경로 /v1/healthz'}
_SUBMISSION_LABELS = {'submission_initial': 'IDE 최초 제출 헤더', 'submission_guard': 'IDE 재제출 헤더'}
_REASONS = {
    'ok': '정상 응답', 'connection_refused': '연결 거절 · 실행 상태 또는 포트 확인',
    'dns_error': '주소를 찾을 수 없음', 'timeout': '응답 시간 초과',
    'tls_error': 'HTTPS 인증서 검증 실패', 'tls_expired': 'HTTPS 인증서 만료',
    'tls_not_yet_valid': 'HTTPS 인증서 유효기간 시작 전', 'tls_name_mismatch': 'HTTPS 인증서 이름 불일치',
    'redirect': '다른 주소로 이동됨', 'not_found': '경로 없음', 'unauthorized': '상태 확인 경로에 인증 필요',
    'rate_limited': '요청 제한', 'service_unavailable': '서비스 준비 안 됨',
    'invalid_response': 'Autograde 상태 응답과 다름', 'http_error': 'HTTP 오류',
    'connection_error': '통신 실패', 'invalid_target': '점검 주소 설정 확인 필요',
    'not_configured': '점검 설정 없음',
}


def public_targets(web, api):
    web, api = str(web or '').rstrip('/'), str(api or '').rstrip('/')
    return (
        ('public_next', web + '/app/healthz', 'next'),
        ('public_web', web + '/readyz', 'ready'),
        ('public_api', api + '/readyz', 'ready'),
        ('ide_api', api + '/v1/healthz', 'ide_api'),
    )


def submission_targets(api):
    """Keep the four read-only public-check targets stable for existing callers."""
    from .submission_guard import GUARD_PATH
    url = str(api or '').rstrip('/') + GUARD_PATH
    return tuple((name, url, name) for name in _SUBMISSION_LABELS)


def observe(url, expected, probe, *, configured):
    """Keep a small allowlist, including expiry from the TLS transport only."""
    if not configured:
        return dict(state='error', code='not_configured', http_status=None)
    try:
        value = probe(url, expected, timeout=PROBE_TIMEOUT)
    except Exception:
        return dict(state='error', code='connection_error', http_status=None)
    invalid = dict(state='error', code='invalid_response', http_status=None)
    if not isinstance(value, dict) or not isinstance(value.get('code'), str) or value['code'] not in _REASONS:
        return invalid
    code, status = value['code'], value.get('http_status')
    if type(status) is not int or not 100 <= status <= 599:
        status = None
    ok = value.get('state') == 'ok' and code == 'ok' and status == 200
    if code == 'ok' and not ok:
        code = 'invalid_response'
    result = dict(state='ok' if ok else 'error', code=code, http_status=status)
    if 'tls_not_after' in value and url.startswith('https://') and not code.startswith('tls_'):
        expiry = value['tls_not_after']
        if type(expiry) is not int or not 0 < expiry < 253402268400:
            return invalid
        result['tls_not_after'] = expiry
    return result


def describe(label, result):
    suffix = f" · HTTP {result['http_status']}" if result['http_status'] is not None else ''
    return label + ': ' + _REASONS[result['code']] + suffix


def summarize_public(results, now, *, local_failed=False, include_submission=False):
    labels = {**_LABELS, **_SUBMISSION_LABELS} if include_submission else _LABELS
    return _summarize(results, now, labels, local_failed=local_failed)


def _summarize(results, now, labels, *, local_failed=False):
    # Even on a shared domain, the two ports may serve different certificates.
    # Report the earliest verified expiry per listener, including on HTTP errors.
    details = [describe(label, results[key]) for key, label in labels.items()]
    failures = {key: results[key]['code'] for key in labels if results[key]['state'] != 'ok'}
    codes = set(failures.values())
    actions = []
    expiring, expired = [], []
    for label, paths in (('학생 포털', ('public_web', 'public_next')),
                         ('채점 API', ('public_api', 'ide_api', *_SUBMISSION_LABELS))):
        if any(failures.get(key) == 'tls_expired' for key in paths):
            expired.append(label)
        times = [results[key]['tls_not_after'] for key in paths if key in labels and 'tls_not_after' in results[key]]
        if not times:
            continue
        expiry = datetime.fromtimestamp(min(times), tz=timezone.utc)
        remaining = expiry - now
        if remaining <= timedelta() and label not in expired:
            expired.append(label)
        elif timedelta() < remaining <= timedelta(days=RENEWAL_WINDOW_DAYS):
            expiring.append(label)
        time_label = expiry.astimezone(_KST).strftime('%Y-%m-%d %H:%M:%S KST')
        suffix = ('만료 시각 경과' if remaining <= timedelta() else
                  '24시간 미만 남음' if not remaining.days else f'{remaining.days}일 남음')
        details.append(f'{label} 인증서 만료 시각 · {time_label} · {suffix}')

    if expired or expiring:
        actions.append('인증서 갱신 상태와 웹·API 포트에 적용된 인증서를 확인하세요. '
                       'Nginx를 사용한다면 nginx -t 성공 후 설정을 다시 적용하고 두 주소를 재점검하세요.')
    if 'tls_not_yet_valid' in codes:
        actions.append('서버와 확인 장비의 시각, 새 인증서의 유효기간 시작일을 확인하세요.')
    if 'tls_name_mismatch' in codes:
        actions.append('학생이 사용하는 도메인이 인증서에 포함되는지와 각 포트에 설정된 도메인을 확인하세요.')
    if any(code.startswith('tls_') for code in codes):
        actions.append('기관의 인증서 체인과 신뢰 저장소를 확인하세요. TLS 검증을 끄지 마세요.')
    if 'not_configured' in codes:
        actions.append('운영 CSV의 web_public_base_url과 public_base_url을 확인하고 같은 설정으로 재시작하세요.')
    else:
        # Until TLS succeeds, missing HTTP routes have not been established.
        http = {key for key, code in failures.items() if not code.startswith('tls_')}
        if 'ide_api' in http:
            actions.append('IDE 서버 주소의 /v1/healthz가 autograde-ide-api로 응답하는지 확인하세요. '
                           'Nginx에서 /v1/ 경로를 유지하고 학생 IDE API 포트로 전달하세요. '
                           '학생 웹 포트로 연결하면 /readyz가 정상이어도 과제를 받을 수 없습니다.')
        if http & _SUBMISSION_LABELS.keys():
            actions.append('채점 서버가 IDE 제출 점검을 지원하는 버전인지 확인하세요. '
                           '기존 버전이나 프록시의 헤더 누락으로 중복 접수 방지를 확인하지 못할 수 있습니다.')
            actions.append('Nginx 등 프록시의 /v1/assignments/…/submissions 경로에서 POST와 '
                           'Idempotency-Key, Autograde-Expected-Latest 헤더가 원래 값으로 전달되는지 확인하세요. '
                           '설정을 확인한 뒤 다시 점검하세요. 학생의 답안을 다시 제출할 필요는 없습니다.')
        if 'public_next' in http:
            if local_failed:
                actions.append('먼저 Next.js 실행 항목의 내부 연결 문제를 해결하세요.')
            actions.append('Nginx의 웹 server 블록에서 /app 및 /app/ 요청이 Next.js 포트로 전달되는지 확인하세요. '
                           '저장소의 config/nginx-autograde-next.locations.conf.example을 참고하세요.')
            actions.append('proxy_pass의 포트 뒤에 /를 추가하지 말고, nginx -t 성공 후에만 설정을 다시 적용하세요.')
        if http & {'public_web', 'public_api'}:
            actions.append('Python 웹·채점 API의 실행 상태, 공개 포트와 Nginx 전달 대상 및 /readyz 경로를 확인하세요.')
        if codes & {'dns_error', 'timeout', 'connection_refused', 'connection_error'}:
            actions.append('운영 CSV의 공개 주소, DNS와 서버에서 해당 주소로 나가는 경로를 확인하세요. '
                           '실습실 PC에서도 같은 주소를 따로 확인하세요.')
        if codes & {'unauthorized', 'redirect', 'not_found', 'invalid_response', 'rate_limited'}:
            actions.append('상태 확인 주소의 인증·리다이렉트·요청 제한과 실제 전달 서비스를 확인하세요. '
                           '학생·교수자 인증 전체를 해제하지 마세요.')

    if expired:
        state, summary = 'error', '·'.join(expired) + '의 HTTPS 인증서가 만료되었습니다.'
    elif failures and failures.keys() <= _SUBMISSION_LABELS.keys() and 'not_configured' not in codes:
        state = 'error'
        scope = ('최초 제출과 재제출' if len(failures) == 2 else
                 '최초 제출' if 'submission_initial' in failures else '재제출')
        summary = f'IDE {scope} 헤더 전달을 확인하지 못했습니다.'
    elif failures:
        state = 'unknown' if 'not_configured' in codes else 'error'
        summary = (f'외부 연결 점검 {len(failures)}개를 통과하지 못했습니다.'
                   if 'submission_guard' in labels else f'공개 경로 {len(failures)}개를 확인하지 못했습니다.')
    elif expiring:
        state = 'warning'
        summary = '·'.join(expiring) + f'의 인증서가 {RENEWAL_WINDOW_DAYS}일 이내에 만료됩니다.'
    elif 'submission_guard' in labels:
        state = 'ok'
        summary = ('웹과 IDE API 연결, 최초 제출과 재제출 헤더 전달을 확인했습니다.'
                   if 'public_web' in labels else 'IDE 최초 제출과 재제출 헤더 전달을 확인했습니다.')
    else:
        state, summary = 'ok', '웹과 IDE API의 공개 경로 4개를 확인했습니다.'
    return dict(state=state, summary=summary, details=details, actions=actions)


def check_public(values):
    """Run an explicit, HTTPS-only test without reading classroom or login data."""
    web, api = values.get('web_public_base_url'), values.get('public_base_url')
    if not all(isinstance(url, str) and url.startswith('https://') for url in (web, api)):
        raise ValueError('Both public HTTPS origins are required')
    results = {key: observe(url, expected, probe_health, configured=True)
               for key, url, expected in public_targets(web, api)}
    now = datetime.now(timezone.utc)
    report = summarize_public(results, now)
    return dict(schema='autograde-public-check-v1', checked_at=now.isoformat().replace('+00:00', 'Z'),
                renewal_window_days=RENEWAL_WINDOW_DAYS, checks=results, **report)


def check_submission(values):
    """Check the installed API through the public origin without issuing a receipt."""
    api = values.get('public_base_url')
    if not isinstance(api, str) or not api.startswith('https://'):
        raise ValueError('An HTTPS API origin is required')
    results = {key: observe(url, expected, probe_health, configured=True)
               for key, url, expected in submission_targets(api)}
    now = datetime.now(timezone.utc)
    return dict(schema='autograde-submission-check-v1', checked_at=now.isoformat().replace('+00:00', 'Z'),
                renewal_window_days=RENEWAL_WINDOW_DAYS, checks=results,
                **_summarize(results, now, _SUBMISSION_LABELS))
