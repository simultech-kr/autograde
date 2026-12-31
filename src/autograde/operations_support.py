"""Local support handoff. Only fixed labels, aggregate counts and installation fingerprints."""
from datetime import datetime, timedelta, timezone
from html import escape
import re

from .operations_interruptions import checked_counts
from .operations_reasons import support_reasons

_CHECKS = {
    "next": "Next.js", "external": "외부 연결", "portal": "포털", "workers": "채점 서비스",
    "backup": "백업", "validation": "과제 검증", "exports": "제출물 내보내기",
}
_CHECK_STATES = {"ok": "정상", "checking": "점검 중", "warning": "주의", "error": "문제 확인", "unknown": "미확인"}
_OVERALL = {"not_checked": "점검 전", "stale": "유효 시간 경과", "checking": "점검 중",
            "ready": "점검 항목 정상", "attention": "확인 필요"}
_EDITION = {"standard": "표준판", "google": "Google 연동판"}


def _version(report):
    identity = report.get("installation") or {}
    state = identity.get("state")
    if state == "untracked" or not identity:
        return ("설치 기록 없음", "미등록", "Git으로 실행했다면 배포할 때 기록한 커밋과 실행 환경을 확인하세요.")
    fingerprint = identity.get("fingerprint")
    if state != "matched" or not isinstance(fingerprint, str) or not re.fullmatch("[0-9a-f]{16}", fingerprint):
        return ("기록 확인 필요", "미확인", "설치 기록과 원본 목록을 대조할 수 없습니다. 덮어쓰기 전에 담당자에게 문의하세요.")
    version, edition = identity.get("release"), identity.get("edition")
    if isinstance(version, str) and re.fullmatch("[0-9a-f]{12}", version) and edition in _EDITION:
        return (f"{version} · {_EDITION[edition]}", fingerprint, "업데이트나 복원 전에 보관한 설치판과 이 기록을 대조하세요.")
    return ("판 이름 미등록", fingerprint, "설치 기록이 일치합니다. 지원을 요청할 때 설치본 지문을 함께 알려 주세요.")


def _time(value):
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo is not None:
                return stamp.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M:%S KST")
        except (ValueError, OverflowError):
            pass
    return "미확인"


def _count(value, unit):
    return f"{value:,}{unit}" if type(value) is int and 0 <= value < 2**63 else "미확인"


def interruption_lines(grading, flags):
    """Share only validated submission counts between the board and the support preview."""
    marked = "grading_interrupted" in flags
    if not marked and "interruptions" not in grading:
        return []
    counts = checked_counts(grading.get("interruptions"))
    heading = "미해결 채점 중단 (접수일 무관)"
    if counts is None or bool(counts["total"]) != marked:
        return [heading + "  미확인"]
    if not counts["total"]:
        return [heading + "  0건"]
    return [
        f'{heading}  {counts["total"]:,}건 · 작업자 중단 {counts["worker"]:,}건 · 격리 실행 오류 {counts["sandbox"]:,}건',
        f'격리 실행 오류 중 전체 채점 시간 부족 {counts["budget"]:,}건 · 미해결 건 중 이전 복구 요청이 있는 제출 {counts["repeated"]:,}건',
    ]


def support_text(report, alert_names):
    """Do not serialize whole records, readiness prose, seat IDs, labels or URLs."""
    version, code, _ = _version(report)
    checks = report.get("readiness") or {}
    grading = report.get("grading") or {}
    pool = report.get("submission_pool") or {}
    flags = report.get("alerts", ())
    interrupted = "grading_interrupted" in flags
    # Match the combined board warning. Both counts remain explicit below.
    warnings = [label for key, label in alert_names.items()
                if key in flags and not (interrupted and key == "grading_failures")]
    if any(key not in alert_names for key in flags):
        warnings.append("기타 운영 경고")
    lines = [
        "Autograde 운영 지원 요약",
        "서버 집계 시각  " + _time(report.get("observed_at")),
        "설치 기록  " + version,
        "설치본 지문  " + code,
        "운영 경고  " + (" / ".join(warnings) if warnings else "없음"),
        "채점 대기  " + _count(grading.get("queued"), "건") + "  ·  채점 중  " + _count(grading.get("running"), "건"),
        "24시간 처리 실패  " + _count(grading.get("failed_24h"), "건") + (" (미해결 중단과 중복 가능)" if interrupted else ""),
        *interruption_lines(grading, flags),
        "채점 작업자  가동 " + _count(pool.get("live"), "개") + " / 설정 " + _count(pool.get("configured"), "개"),
    ]
    http = report.get("http")
    if type(http) is dict:
        from .operations import attachment_transfer_counts
        transfers = attachment_transfer_counts(http.get("web"))
        if transfers:
            lines.append(f"웹 첨부파일 · 서버 쓰기 완료 {transfers['completed']:,}건 · "
                         f"전송 중단 {transfers['interrupted']:,}건 (그중 시간 초과 {transfers['timed_out']:,}건)")
    state = "stale" if checks.get("stale") else checks.get("state")
    lines.append("수업 준비  " + _OVERALL.get(state, "미확인"))
    if state in ("ready", "attention"):
        lines.append("최근 점검  " + _time(checks.get("checked_at")))
        current = {item["id"]: item for item in checks.get("checks", ())
                   if isinstance(item, dict) and isinstance(item.get("id"), str)}
        for key, label in _CHECKS.items():
            if key in current:
                item = current[key]
                status = item.get("state")
                display = _CHECK_STATES.get(status, '미확인') if isinstance(status, str) else '미확인'
                lines.append(f"  {label}  {display}")
                lines.extend(support_reasons(key, item))
    return "\n".join(lines)


def panel(report, text):
    version, code, tip = _version(report)
    return (
        '<section id="operations-support" class="ui-panel ops-support" aria-labelledby="support-heading" tabindex="-1">'
        '<h2 id="support-heading">설치·지원</h2>'
        '<dl class="ops-identity"><div><dt>설치 기록</dt><dd>' + escape(version) + '</dd></div>'
        '<div><dt>설치본 지문</dt><dd><code>' + escape(code) + '</code></dd></div></dl>'
        '<p>' + escape(tip) + '</p>'
        '<p class="hint">서버 시작 시점의 기록입니다. 파일과 배포자 서명은 별도로 검증하세요.</p>'
        '<details data-support-preview><summary>지원 요청용 요약 확인</summary>'
        '<p id="support-guide">최근 점검의 원인 코드는 대괄호에 표시됩니다. 점검 후 5분 이내에 내용을 확인한 뒤 지원 담당자에게 직접 전달하세요. '
        '자동으로 전송되지 않습니다.</p>'
        '<label for="support-summary">전달할 내용</label>'
        '<textarea readonly autocomplete="off" spellcheck="false" rows="10" id="support-summary" '
        'aria-describedby="support-guide support-note">' + escape(text) + '</textarea>'
        '<p class="hint" id="support-note">공용 PC에서는 사용 후 클립보드와 저장한 파일을 정리하세요.</p>'
        '<div class="ops-support-actions"><button type="button" class="ui-action primary" hidden data-support-copy>요약 복사</button>'
        '<button type="button" class="ui-action secondary" hidden data-support-save>텍스트로 저장</button>'
        '<button type="button" class="ui-action secondary" hidden data-support-update>최신 집계 반영</button></div>'
        '<p data-support-feedback role="status" aria-atomic="true"></p>'
        '<noscript>전달할 내용을 선택해 복사하세요. 새 집계를 확인하려면 페이지를 새로고침하세요.</noscript></details>'
        '<details><summary>기관 내부용 상세 진단</summary>'
        '<p>요청 시점의 서버 용량, 제출·채점 집계, 백업과 실습실 기기 수 등 상세 운영 정보를 담습니다. '
        '외부에 전달하기 전 기관의 공유 범위를 확인하세요.</p>'
        '<a class="ui-action secondary" href="/instructor/operations/diagnostics.json">상세 진단 다운로드 (JSON)</a>'
        '</details><a class="ui-action quiet" href="#operations-menu">운영 메뉴로 돌아가기</a></section>'
    )
