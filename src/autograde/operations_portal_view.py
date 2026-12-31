"""Translate a closed set of portal observations into advice for school operators."""
from .operations_portal import CHECKS, ROUTES


_LABELS = {
    'instructor_portal': '교수자 포털', 'student_portal': '학생 포털',
    'instructor_login': '교수자 로그인', 'student_bootstrap': '학생 로그인 준비',
    'javascript': '동작 파일 (JavaScript)', 'stylesheet': '스타일 파일 (CSS)',
}
_REASONS = {
    'ok': '정상', 'not_checked': '확인 보류', 'not_configured': '설정 없음',
    'invalid_target': '주소 설정 확인 필요', 'connection_error': '연결 실패',
    'wrong_page': '다른 화면이 열림', 'wrong_content': '예상과 다른 파일 형식',
    'invalid_response': '응답을 확인할 수 없음', 'timeout': '점검 시간 초과',
    'redirect': '다른 주소로 이동', 'not_found': '경로 없음 (404)',
    'tls_error': 'HTTPS 인증서 확인 실패', 'dns_error': '주소를 찾을 수 없음',
    'unauthorized': '인증 필요 또는 접근 거부', 'rate_limited': '요청 제한 (429)',
    'service_unavailable': '서버 응답 없음', 'http_error': 'HTTP 오류',
    'api_mismatch': '학생에게 안내되는 채점 API 주소 불일치',
    'cookie_policy': '로그인 쿠키 누락 또는 속성 오류', 'cache_policy': '로그인 응답 캐시 방지 설정 누락',
    'stale_bundle': '화면과 JavaScript 버전 불일치', 'missing_asset': '필수 파일 연결 누락',
    'unsafe_asset': '허용된 화면 파일 경로를 벗어남',
}


def sanitized(results):
    if not isinstance(results, dict) or set(results) != set(CHECKS):
        return dict.fromkeys(CHECKS, 'invalid_response')
    return {key: results[key] if type(results[key]) is str and results[key] in _REASONS else 'invalid_response'
            for key in CHECKS}


def summarize_portal(results):
    checks = sanitized(results)
    failed = [k for k in CHECKS if checks[k] not in ('ok', 'not_checked')]
    pending = [k for k in CHECKS if checks[k] == 'not_checked']
    order = failed + pending + [k for k in CHECKS if checks[k] == 'ok']
    details = [f'{_LABELS[k]} {ROUTES.get(k, "")}'.rstrip() + f' · {_REASONS[checks[k]]}' for k in order]
    if not failed and not pending:
        return dict(state='ok', summary='두 포털의 첫 화면과 로그인 준비, 화면 파일을 확인했습니다.',
                    details=details, actions=[])
    actions = []
    codes = set(checks.values())
    if codes & {'invalid_target', 'not_configured'}:
        actions.append('설정의 웹과 채점 API 주소를 확인하세요. 외부 주소에는 HTTPS를 사용하세요.')
    if codes & {'dns_error', 'connection_error', 'timeout', 'tls_error', 'service_unavailable'}:
        actions.append('외부 주소 연결 결과와 서버의 DNS·인증서·Nginx 전달 상태를 확인하세요.')
    if 'rate_limited' in codes:
        actions.append('요청 제한이 풀리면 다시 확인하세요. 로그인과 화면 조회에 적용한 요청 제한을 구분하세요.')
    if 'api_mismatch' in codes:
        actions.append('학생 로그인 준비 응답의 api_base_url과 운영 설정 public_base_url의 도메인·포트를 맞추세요.')
    if 'cookie_policy' in codes:
        actions.append('Set-Cookie 전달과 Path, HttpOnly, SameSite, HTTPS의 Secure 속성을 확인하세요.')
    if 'cache_policy' in codes:
        actions.append('로그인 준비 응답은 캐시에서 제외하고 Cache-Control에 no-store를 유지하세요.')
    if {'javascript', 'stylesheet'}.intersection(failed) or 'unsafe_asset' in codes:
        actions.append('Nginx의 /app/_next/static/ 전달 경로와 HTML·JS·CSS가 같은 빌드인지 확인하세요.')
    if {'student_portal', 'instructor_portal'}.intersection(failed):
        actions.append('Nginx에서 /app과 /app/ 아래 경로를 Next.js로 전달하는지 확인하세요.')
    if any(k in failed and checks[k] not in {'cookie_policy', 'cache_policy', 'api_mismatch'}
           for k in ('student_bootstrap', 'instructor_login')):
        actions.append('Nginx의 /student/api/와 /instructor/login을 Python 웹 서버로 전달하는지 확인하세요.')
    if not actions:
        actions.append('잠시 후 다시 점검하고 같은 오류가 계속되면 웹 서버와 프록시 로그를 대조하세요.')
    if not failed:
        summary = '일부 점검이 끝나지 않았습니다.'
    elif len(failed) == 1:
        summary = f'{_LABELS[failed[0]]} 점검에 실패했습니다.'
    else:
        summary = f'{_LABELS[failed[0]]} 외 {len(failed) - 1}개 항목을 확인하세요.'
    return dict(state='error' if failed else 'unknown', summary=summary, details=details, actions=actions)
