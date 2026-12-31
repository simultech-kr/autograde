"""Small, explicit support vocabulary, independent of the full diagnostics format."""
import pytest

from autograde import operations
from autograde.operations_live_view import ALERTS
from autograde.operations_support import panel, support_text

STAMP = "2026-08-31T19:01:02Z"
SECRET = "private-school-17"
MATCH = dict(state="matched", release="ac34029ae9c2", edition="google", fingerprint="1ed77ef87cd56a25")


def test_only_approved_aggregates_are_copied_and_times_are_local():
    report = dict(observed_at=STAMP, installation=dict(MATCH, release_id=SECRET),
                  alerts=["storage_low", SECRET, SECRET], grading=dict(queued=1234, running=2, failed_24h=0),
                  submission_pool=dict(live=3, configured=4, host=SECRET),
                  seats=[dict(label=SECRET)], diagnostic_id=SECRET, credentials=SECRET,
                  readiness=dict(state="attention", checked_at=STAMP, checks=[
                      dict(id="backup", title=SECRET, state="error", summary=SECRET, actions=[SECRET]),
                      dict(id="workers", state="ok", details=[SECRET]),
                      dict(id="validation", state=SECRET), dict(id=SECRET, state="ok")]))
    text = support_text(report, ALERTS)
    assert SECRET not in text and SECRET not in panel(report, text)
    assert text.count("2026-09-01 04:01:02 KST") == 2
    assert text.count("기타 운영 경고") == 1 and "저장 공간 부족" in text
    assert "1,234건" in text and "처리 실패  0건" in text and "가동 3개 / 설정 4개" in text
    assert "백업  문제 확인" in text and "채점 서비스  정상" in text and "과제 검증  미확인" in text
    assert MATCH["fingerprint"] in text and "ac34029ae9c2 · Google 연동판" in text


@pytest.mark.parametrize("state,stale", [("checking", False), ("not_checked", False),
                                         ("ready", True), ("stale", False), (SECRET, False)])
def test_expired_or_incomplete_checks_do_not_report_an_earlier_success(state, stale):
    data = dict(state=state, checked_at=STAMP, stale=stale, checks=[dict(id="portal", state="ok")])
    text = support_text(dict(readiness=data), ALERTS)
    assert "정상" not in text and "최근 점검" not in text and SECRET not in text
    if stale or state == "stale":
        assert "유효 시간 경과" in text


@pytest.mark.parametrize("number", [True, -1, 1.5, 2**63, SECRET, None])
def test_unknown_counts_and_invalid_fingerprint_cannot_enter_support_text(number):
    report = dict(observed_at=SECRET, grading=dict(queued=number), installation=dict(MATCH, fingerprint=SECRET))
    text = support_text(report, ALERTS)
    assert SECRET not in text and "대기  미확인" in text and "서버 집계 시각  미확인" in text
    assert MATCH["release"] not in text and "기록 확인 필요" in text


def test_unlisted_installation_has_only_fingerprint_and_preview_escapes_markup():
    data = dict(installation=dict(MATCH, release=None, edition=None))
    text = support_text(data, ALERTS)
    assert MATCH["fingerprint"] in text and "판 이름 미등록" in text and "Google" not in text
    assert "</textarea><script>" not in panel(data, "</textarea><script>")
    assert "설치 기록 없음" in support_text({}, ALERTS)


def test_polling_and_diagnostics_do_not_rescan_installed_files(monkeypatch, tmp_path):
    from types import SimpleNamespace
    reads = []
    monkeypatch.setattr(operations, "installation_identity", lambda root: reads.append(root) or MATCH.copy())
    service = operations.OperationsService(SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(service, "_read", lambda: dict(seats=[], alerts=[]))
    monkeypatch.setattr(service.readiness, "snapshot", lambda _: {})
    service.snapshot()["installation"].clear()
    assert service.snapshot(force=True)["installation"] == service.diagnostics()["installation"] == MATCH
    assert reads == [tmp_path]
