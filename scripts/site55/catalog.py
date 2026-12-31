"""The released CLI, offline guide and printed worksheet share this fixed vocabulary."""

VERSION = "R10.49.55"
SCHEMA = "autograde.seat.v1"
APPLICATION = f"Autograde-Seats-{VERSION}.pyz"

LABELS = {
    "public_next": "포털 서비스 · /app/healthz",
    "public_web": "웹 서버 · /readyz",
    "public_api": "채점 서버 · /readyz",
    "ide_api": "IDE 연결 · /v1/healthz",
    "instructor_portal": "교수자 포털 · /app",
    "student_portal": "학생 포털 · /app/student",
    "instructor_login": "교수자 로그인 양식",
    "student_bootstrap": "학생 로그인 준비와 API 주소",
    "javascript": "화면 스크립트",
    "stylesheet": "화면 스타일",
}

GUIDANCE = {
    "ok": "정상",
    "not_checked": "먼저 실패한 항목을 해결한 뒤 다시 검사하세요.",
    "not_configured": "포털과 채점 API의 HTTPS 주소를 확인하세요.",
    "connection_refused": "지정한 포트의 서비스와 프록시가 실행 중인지 확인하세요.",
    "connection_error": "다른 좌석과 비교하고 실습실의 연결 상태와 허용 포트를 확인하세요.",
    "dns_error": "실습실 DNS에서 학교가 제공한 서버 이름이 올바르게 해석되는지 확인하세요.",
    "timeout": "같은 시간에 다른 좌석의 응답과 서버의 과부하 여부를 확인하세요.",
    "tls_error": "기관 인증서의 신뢰 경로와 장비 시각을 확인하세요. 인증서 확인은 유지하세요.",
    "tls_expired": "포털과 채점 API에 적용된 인증서를 갱신한 뒤 새 연결로 확인하세요.",
    "tls_not_yet_valid": "장비의 날짜와 인증서 적용 시작일을 확인하세요.",
    "tls_name_mismatch": "학생이 사용하는 서버 이름과 프록시가 내보내는 인증서를 대조하세요.",
    "certificate_warning": "인증서의 남은 유효기간이 14일 이하입니다. 갱신 일정과 적용 상태를 확인하세요.",
    "redirect": "경로를 유지하는 최종 HTTPS 주소를 지정하세요. 자동 이동은 따라가지 않습니다.",
    "not_found": "표시된 경로의 Nginx 전달 설정과 해당 서비스 버전을 확인하세요.",
    "unauthorized": "로그인 전 사용해야 하는 경로에 별도 인증이 걸려 있는지 확인하세요.",
    "rate_limited": "요청 제한에 걸렸습니다. 잠시 기다렸다가 한 좌석에서 다시 확인하세요.",
    "service_unavailable": "백엔드 서비스와 채점 작업자 상태를 확인하고 프록시의 연결 대상을 대조하세요.",
    "http_error": "해당 경로의 프록시 및 서버 응답 상태를 확인하세요.",
    "invalid_target": "수업용 HTTPS 주소와 포트만 사용하세요. 경로와 로그인 정보는 제외하세요.",
    "invalid_response": "응답 형식과 서버 버전을 확인하세요. 다른 서비스가 같은 경로에 연결됐을 수 있습니다.",
    "api_mismatch": "학생 포털에 설정된 채점 API 주소와 점검에 입력한 주소가 다릅니다.",
    "cache_policy": "로그인 준비 응답의 Cache-Control에 no-store가 전달되는지 확인하세요.",
    "cookie_policy": "로그인 준비 쿠키의 경로, 만료와 보호 속성을 확인하세요. 쿠키 값은 공유하지 마세요.",
    "wrong_content": "프록시가 전달한 파일의 형식과 압축 설정을 확인하세요.",
    "wrong_page": "교수자와 학생 페이지가 올바른 Next.js 서비스로 연결되는지 확인하세요.",
    "unsafe_asset": "화면 리소스는 같은 포털의 /app/_next/static/ 경로에서 제공하세요.",
    "missing_asset": "포털의 화면 스크립트와 스타일 파일이 빠지지 않았는지 확인하세요.",
    "stale_bundle": "화면과 정적 파일의 빌드 버전을 맞추고 프록시의 이전 캐시를 확인하세요.",
}
