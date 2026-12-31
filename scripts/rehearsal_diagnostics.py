"""Closed set of rehearsal steps. Captured output never becomes report text."""

PREFIX = "AUTOGRADE_CHECK_STEP "
STARTUP = {
    "python_probe": "임시 서버에서 Python 모범 답안과 오답을 실행하지 못했습니다. 격리 채점기와 이미지, 시험 장비의 디스크 여유를 확인하세요.",
    "admin_setup": "모의 관리자 계정을 준비하지 못했습니다. 설치 계정의 실행 권한과 시험 장비의 시계, 인증 도구를 확인하세요.",
    "loopback_config": "시험용 HTTPS 설정을 준비하지 못했습니다. 설치판에 맞는 Nginx 설정과 인증서를 확인하세요.",
    "service_start": "임시 서버를 시작하지 못했습니다. 내부 API·웹·Next.js의 준비 상태와 채점 작업자 시작 기록을 확인하세요.",
    "css_detection": "CSS 파일이 누락되는 모의 상황에서 탐지 여부를 확인하지 못했습니다. 두 포털의 정적 파일 경로와 로컬 Nginx를 확인하세요.",
    "api_detection": "IDE 요청이 포털로 잘못 전달되는 모의 상황을 확인하지 못했습니다. API 전달 경로와 로컬 Nginx를 확인하세요.",
    "https_verification": "임시 수업의 내부·외부 경로를 대조하지 못했습니다. HTTPS와 로그인, 학생 포털, CSS·JS 응답을 확인하세요.",
}
COMPLETE = "portal_verified"


def startup_failure(lines, *, failed):
    """Only accept exact ordered markers from the pinned fresh-install suite."""
    observed = [line[len(PREFIX):] for line in lines if line.startswith(PREFIX)]
    if not observed:
        # An installation can fail before startup. A pass must prove every step.
        return None if failed else "evidence"
    expected = [*STARTUP, COMPLETE]
    if observed == expected:
        return None
    # Port check runs inside the installation child just before starting services.
    if observed[-1] in ("ports", "guard_unavailable"):
        return observed[-1] if failed and observed[:-1] == expected[:4] else "evidence"
    if not failed or observed != expected[:len(observed)]:
        return "evidence"
    return observed[-1]

