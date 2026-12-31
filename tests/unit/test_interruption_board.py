"""Check both projections of one operations observation without running a server."""
import json
from types import SimpleNamespace

import pytest

from autograde import operations_live_view as live, operations_reasons
from autograde.operations_support import support_text
from autograde.operations_web import request


COUNTS = dict(total=1234, worker=1100, sandbox=134, budget=7, repeated=5)
CLEAR = dict.fromkeys(COUNTS, 0)
PRIVATE = "private-student-id"


def _report(*alerts):
    return dict(
        alerts=list(alerts), observed_at="2026-12-12T00:00:00Z", database="readable",
        workers=dict(registered=2, healthy=2), seats=[], runtime="not-configured", storage=None,
        backup=dict(status="verified", coverage="current", last_success_at=None),
        grading=dict(queued=0, running=0, received_24h=10, failed_24h=0, interruptions=COUNTS,
                     course=PRIVATE, submission_id=PRIVATE),
    )


def test_html_and_refresh_show_current_interruptions_even_outside_the_receipt_window():
    report = _report("grading_interrupted")
    web = SimpleNamespace(principal=SimpleNamespace(role="admin"),
                          operations=SimpleNamespace(snapshot=lambda: report))
    path = "/instructor/operations"
    _, html = request(web, "GET", path, {}, {})
    raw = request(web, "GET", path + "/status", {}, {}).body
    assert PRIVATE not in html and PRIVATE not in raw
    board = json.loads(raw)["overview"]
    assert board["metrics"][-1] == ["24시간 처리 실패", "0건"]
    assert board["flow"]["tone"] == "warning" and board["flow"]["label"] == "채점 중단"
    assert board["flow"]["guidance"] in html
    issue, = board["alerts"]
    assert issue["key"] == "grading_interrupted" and "1,234건" in issue["label"]
    assert "중단된 채점 확인" in issue["guidance"] and "기존 접수" in issue["guidance"]
    assert f'href="#{issue["target"]}"' in html and f'id="{issue["target"]}"' in html
    assert html.count('data-ops-issue="grading_interrupted"') == 1
    for text in ("접수일 무관", "작업자 중단 1,100건", "격리 실행 오류 134건",
                 "전체 채점 시간 부족 7건", "이전 복구 요청이 있는 제출 5건"):
        assert text in html and text in " ".join(board["notes"]) and text in board["support_text"]

    report["grading"]["interruptions"] = CLEAR
    report["alerts"].clear()
    fresh = json.loads(request(web, "GET", path + "/status", {}, {}).body)["overview"]
    assert not fresh["alerts"] and fresh["flow"]["label"] == "대기 없음"
    assert "1,234건" not in json.dumps(fresh, ensure_ascii=False)
    assert "미해결 채점 중단 (접수일 무관)  0건" in fresh["support_text"]
    assert fresh["metrics"] == board["metrics"] and fresh.keys() == board.keys()


def test_combined_alert_preserves_other_failures_without_summing_overlapping_windows():
    report = _report("grading_failures", "grading_interrupted", "grading_failures", "seat_attention")
    report["grading"]["failed_24h"] = 9
    board = live.overview(report, True)
    assert [item["key"] for item in board["alerts"]] == ["grading_interrupted", "seat_attention"]
    assert "24시간 접수분" in board["alerts"][0]["guidance"] and "9건" in board["alerts"][0]["guidance"]
    assert "겹칠 수 있어 합산하지" in " ".join(board["notes"])
    assert "1,243건" not in json.dumps(board, ensure_ascii=False)
    assert report["alerts"].count("grading_failures") == 2
    report["grading"]["interruptions"] = CLEAR
    report["alerts"].remove("grading_interrupted")
    assert live.overview(report, True)["alerts"][0]["key"] == "grading_failures"


def test_old_observations_do_not_invent_a_zero_or_change_the_historical_alert():
    report = _report("grading_failures")
    del report["grading"]["interruptions"]
    report["grading"]["failed_24h"] = 1
    board = live.overview(report, False)
    assert board["alerts"][0]["key"] == "grading_failures"
    assert "미해결" not in json.dumps(board, ensure_ascii=False)
    assert len(board["metrics"]) == 6 and len(board["health"]) == 10


@pytest.mark.parametrize("counts", [CLEAR, COUNTS])
def test_course_link_is_permanent_for_personal_admin_only(counts):
    report = _report()
    report["grading"]["interruptions"] = counts
    if counts["total"]:
        report["alerts"].append("grading_interrupted")
    path = "/instructor/operations"
    link = 'href="/instructor/operations/interruptions">수업별 채점 중단 확인</a>'
    web = SimpleNamespace(principal=SimpleNamespace(role="admin"),
                          operations=SimpleNamespace(snapshot=lambda: report))
    _, personal = request(web, "GET", path, {}, {})
    assert personal.count(link) == 1
    assert "/operations/interruptions" not in request(web, "GET", path + "/status", {}, {}).body
    web.principal = None
    _, shared = request(web, "GET", path, {}, {})
    assert "/operations/interruptions" not in shared and "수업별 채점 중단 확인" not in shared


@pytest.mark.parametrize("invalid", [
    None, CLEAR, dict(COUNTS, total=True), dict(COUNTS, worker=1), dict(COUNTS, repeated=1235),
    dict(COUNTS, budget=135), dict(COUNTS, worker=PRIVATE), dict(COUNTS, student=PRIVATE),
])
def test_untrusted_interruption_counts_never_get_copied_or_reported_as_clear(invalid):
    report = _report("grading_interrupted")
    report["grading"]["interruptions"] = invalid
    board = live.overview(report, True)
    assert board["flow"]["tone"] == "warning"
    assert "건수 미확인" in board["alerts"][0]["label"]
    assert "미해결 채점 중단 (접수일 무관)  미확인" in board["support_text"]
    assert PRIVATE not in json.dumps(board) and "1,234건" not in json.dumps(board, ensure_ascii=False)


def test_unmarked_positive_counts_require_rechecking_without_inventing_an_alert():
    board = live.overview(_report(), True)
    assert not board["alerts"] and board["flow"]["tone"] == "warning"
    assert "미해결 채점 중단 (접수일 무관)  미확인" in board["support_text"]
    assert "1,234건" not in json.dumps(board, ensure_ascii=False)


def test_all_interruption_counts_fit_copy_limit_with_longest_supported_reasons():
    report = _report(*live.ALERTS, PRIVATE)
    checks = []
    for key, labels in operations_reasons._LABELS.items():
        reasons = sorted(labels, key=lambda code: len(code) + len(labels[code]), reverse=True)
        checks.append(dict(id=key, state="error", reasons=reasons))
    value = 2**63 - 1
    report.update(installation=dict(state="matched", release="a"*12, edition="google", fingerprint="b"*16),
                  submission_pool=dict(live=value, configured=value),
                  readiness=dict(state="attention", checks=checks, checked_at=report["observed_at"]))
    report["grading"].update(queued=value, running=value, failed_24h=value,
                             interruptions=dict(total=value, worker=value//2, sandbox=value//2+1,
                                                budget=value//2, repeated=value))
    text = support_text(report, live.ALERTS)
    assert len(text.encode("utf-16-le")) // 2 <= 4096
    assert "중복 가능" in text and PRIVATE not in text and text.count("[external.") == 8
    assert f"전체 채점 시간 부족 {value//2:,}건" in text


def test_service_faults_stay_first_and_the_largest_note_set_fits_the_polling_client():
    report = _report("queue_wait_high", "grading_interrupted", "workers_unavailable",
                     "storage_low", "database_unavailable")
    report["grading"].update(
        queued=1, running=2, wait_time_unavailable=1, running_time_unavailable=1, graded_unpublished_24h=1,
        receipt_to_graded_24h=dict(samples=1, mean_seconds=1, p95_seconds=1, limit=200, unavailable=1),
    )
    board = live.overview(report, False)
    assert [item["key"] for item in board["alerts"]] == [
        "database_unavailable", "storage_low", "workers_unavailable", "grading_interrupted", "queue_wait_high"]
    assert board["flow"]["label"] == "집계 불가"
    assert len(board["latency"]) == 4 and len(board["notes"]) == 8
    assert all(0 < len(line) <= 600 for line in board["notes"])
    assert "미공개 건수" in board["notes"][-1] and len(board["support_text"]) <= 4096
    report["alerts"].remove("database_unavailable")
    assert live.overview(report, True)["flow"]["label"] == "채점 서비스 점검 필요"
