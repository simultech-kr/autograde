"""Closed, address-free diagnostic vocabulary for administrator support.

Only enum codes travel from a probe to a handoff. Never try to recover the
reason from localized text, exception messages, command output or paths.
"""
from . import operations_portal_view as portal
from . import operations_public as public


_PUBLIC = {key: value for key, value in public._REASONS.items() if key != "ok"}
_PUBLIC_PATHS = {
    "public_next": "공개 화면", "public_web": "웹 서버", "public_api": "채점 API",
    "ide_api": "IDE 연결", "submission_initial": "첫 제출", "submission_guard": "재제출",
}
_LABELS = {
    "next": _PUBLIC,
    "external": {
        **{f"{name}.{code}": f"{label} · {message}"
           for name, label in _PUBLIC_PATHS.items() for code, message in _PUBLIC.items()},
        "certificate_expiring": "인증서 만료 임박",
        "certificate_expired": "인증서 만료",
    },
    "portal": {
        f"{name}.{code}": f"{label} · {message}" for name, label in portal._LABELS.items()
        for code, message in portal._REASONS.items() if code != "ok"
    },
    "workers": {
        "observation_failed": "서버 집계 실패",
        "services": "작업자 상태 확인 필요", "pool": "제출물 채점 작업자 가동 수 부족 또는 미확인",
        "records": "제출 기록 조회 실패", "storage": "저장 공간 부족 또는 미확인",
        "delay": "채점 대기 또는 진행 지연", "timing": "일부 채점 시각 미확인",
        "interruption": "기간과 관계없이 미해결 채점 중단 있음",
        "interruption_unknown": "채점 중단 집계 미확인",
        "engine.cli_missing": "채점 엔진 실행 파일 없음", "engine.permission_denied": "엔진 접근 권한 부족",
        "engine.timeout": "엔진 응답 시간 초과", "engine.unavailable": "엔진 연결 실패",
        "engine.unexpected_platform": "Linux 채점 환경 미확인",
    },
    "validation": {
        "worker_unavailable": "과제 검증 작업자 응답 없음", "worker_mismatch": "검증 작업자 설정 불일치",
        "isolation_disabled": "격리 채점 꺼짐", "engine_unavailable": "채점 엔진 확인 필요",
        "runner_image_invalid_reference": "이미지 설정 오류", "runner_image_missing": "서버에 이미지 없음",
        "runner_image_digest_mismatch": "승인 이미지와 지문 불일치",
        "runner_image_platform_mismatch": "Linux 이미지 필요",
        "runner_image_inspect_timeout": "이미지 조회 시간 초과",
        "runner_image_inspect_failed": "이미지 조회 실패",
        "python_runtime_unavailable": "격리 환경에서 Python 실행 미확인",
        "python_check_failed": "Python 점검 중단", "python_score_mismatch": "예제 채점 결과 불일치",
        "python_busy": "채점 자원 사용 중", "python_check_disabled": "Python 검증 꺼짐",
        "python_previous_failure": "이전 Python 실채점 실패 후 재검증 필요",
        "python_passed": "Python 예제 실채점 통과", "image_only": "이미지 확인만 완료",
        "python_disabled": "이미지 확인 완료 · Python 과제 등록 꺼짐",
    },
    "exports": {
        "export_cache_path": "임시 경로 확인 필요", "export_cache_permissions": "임시 폴더 권한 확인 필요",
        "export_cache_space": "임시 저장 공간 부족", "export_cache_busy": "내보내기 진행 중 또는 한도 도달",
        "export_cache_unavailable": "임시 ZIP 준비 실패",
    },
    "backup": {
        "observation_failed": "서버 집계 실패",
        "failed": "최근 백업 실패", "expired": "백업 유효 시간 경과", "unverified": "백업 검증 기록 미확인",
        "incomplete": "백업 완료 기록 없음", "destination": "백업 대상 사용 불가",
        "invalid": "검증 기록 읽기 실패",
        "closure_changed": "수업 보관 상태 변경", "closure_pending": "수업 보관 처리 미완료",
        "closure_unknown": "수업 파기 이력 확인 필요", "restored": "복원 후 새 백업 필요",
        "ide_changed": "IDE 기록 변경", "ide_unknown": "IDE 기록 대조 필요",
        "publication_changed": "공개 기록 변경", "publication_unknown": "공개 기록 대조 필요",
        "report_changed": "실습 보고서 변경", "report_unknown": "실습 보고서 대조 필요",
        "rubric_changed": "루브릭 기록 변경", "rubric_unknown": "루브릭 기록 대조 필요",
    },
}
_VALIDATION_OK = ("python_passed", "image_only", "python_disabled")


def public_failures(results, now):
    failures = [f"{key}.{results[key]['code']}" for key in _PUBLIC_PATHS if results[key]["code"] != "ok"]
    # A certificate observed on one listener may expire while another
    # endpoint is failing. Use the same instant as the operator card.
    expiry = min((results[k]["tls_not_after"] for k in _PUBLIC_PATHS if "tls_not_after" in results[k]), default=None)
    if expiry is not None:
        remaining = expiry - now.timestamp()
        if remaining <= 0:
            failures.append("certificate_expired")
        elif remaining <= public.RENEWAL_WINDOW_DAYS * 86400:
            failures.append("certificate_expiring")
    return failures


def selected(key, state, values):
    """Filter on both production and rendering. A code cannot override a state."""
    if not isinstance(values, (tuple, list)) or state not in ("warning", "error", "unknown", "ok"):
        return []
    if state == "ok":
        return [values[0]] if key == "validation" and len(values) == 1 and type(values[0]) is str and values[0] in _VALIDATION_OK else []
    allowed = _LABELS.get(key, {})
    return list(dict.fromkeys(v for v in values if type(v) is str and v in allowed and v not in _VALIDATION_OK))


def reason_labels(key, item):
    reasons = selected(key, item.get("state"), item.get("reasons"))
    for reason in reasons[:8]:
        yield _LABELS[key][reason], f"[{key}.{reason}]"


def support_reasons(key, item):
    for label, token in reason_labels(key, item):
        yield f"    {label}  {token}"
