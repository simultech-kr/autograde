"""Only complete, allowlisted synthetic recovery records can describe a passing trial."""
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
import runpy

import pytest


render = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/render_recovery_trial.py"))["render"]
SHARED = ["separate_host", "source", "tls", "mfa", "integrity", "repeat",
          "session", "draft", "history", "semester", "material", "logout"]
LATEST = SHARED + ["rotation", "withdrawal"]
LEDGER = SHARED + ["review"]


def record(mode="latest"):
    return dict(schema="autograde.recovery-trial.v1", release="R10.11", mode=mode,
                synthetic=True, production_approved=False, passed=True, kit_sha256="abc01234" * 8,
                source_seconds=12, recovery_seconds=19.75, checks=(LATEST if mode == "latest" else LEDGER).copy())


class OfflinePage(HTMLParser):
    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "a", "link", "img", "object", "embed", "iframe", "form", "base", "video", "audio"}
        for key, value in attrs:
            assert key not in {"src", "href", "srcset", "action", "poster"} and not key.startswith("on")
            assert "javascript:" not in (value or "").lower()


@pytest.mark.parametrize("mode, count", [("latest", 14), ("ledger", 13)])
def test_complete_report_is_order_independent_offline_and_mode_specific(mode, count):
    original = record(mode)
    report = deepcopy(original)
    report["checks"].reverse()
    markup = render(report)
    assert report["checks"] == original["checks"][::-1]
    assert render(original) == markup
    inspector = OfflinePage()
    inspector.feed(markup)
    inspector.close()
    assert '<html lang="ko">' in markup and markup.count("<h1>") == 1
    assert "default-src 'none'" in markup and "url(" not in markup and "@import" not in markup
    assert "@media print" in markup and "prefers-color-scheme:dark" in markup
    assert f"{count}개 항목 통과" in markup and original["kit_sha256"] in markup
    assert "R10.11" in markup and "최신 제출 60점" in markup and "최고점 100점" in markup
    assert markup.index("복원 전 · 첫 제출") < markup.index("복원 전 · 재제출") < markup.index("복원 후 · 재제출")
    for label in ("CSV", "ZIP", "MFA", "이전 IDE 토큰", "Git", "공개 범위", "복원", "운영 승인",
                  "12.0초", "19.8초", "담당자 승인 시간은 제외"):
        assert label in markup
    if mode == "latest":
        assert "최신 자료 대조" in markup and "좌석 인증 정보" in markup
        assert "철회한 강의자료" in markup and "모의 승인" not in markup
    else:
        assert "파기 대장" in markup and "모의 승인" in markup and "확인할 수 없습니다" in markup
        assert "좌석 인증 정보" not in markup and "최신 자료 대조" not in markup


@pytest.mark.parametrize("mode, item", [("latest", key) for key in LATEST] + [("ledger", key) for key in LEDGER])
def test_no_substitute_for_any_required_check(mode, item):
    data = record(mode)
    data["checks"].remove(item)
    with pytest.raises(ValueError):
        render(data)
    data["checks"].append(data["checks"][0])
    with pytest.raises(ValueError):
        render(data)


@pytest.mark.parametrize("key", record())
def test_missing_field_never_defaults_to_success(key):
    data = record()
    del data[key]
    with pytest.raises(ValueError):
        render(data)


@pytest.mark.parametrize("changes", [
    {"schema": "autograde.recovery-trial.v2"}, {"release": "R10.10"}, {"mode": "ledger"},
    {"mode": "latest", "checks": LEDGER}, {"mode": []}, {"mode": "SENSITIVE"},
    {"production_approved": True}, {"production_approved": 0}, {"passed": 1}, {"passed": False},
    {"synthetic": False}, {"synthetic": 1}, {"kit_sha256": "A" * 64}, {"kit_sha256": "a" * 63},
    {"kit_sha256": "0" * 64 + "\n"}, {"kit_sha256": b"0" * 64},
    {"kit_sha256": "<script>SENSITIVE</script>"}, {"host": "SENSITIVE"},
    {"checks": tuple(LATEST)}, {"checks": LATEST + ["review"]}, {"checks": LATEST + ["rotation"]},
    {"checks": LATEST[:-1] + [["withdrawal"]]}, {"checks": LATEST[:-1] + ["SENSITIVE"]},
])
def test_reject_malformed_or_cross_mode_data_without_echoing_it(changes):
    with pytest.raises(ValueError) as error:
        render(record() | changes)
    assert "SENSITIVE" not in str(error.value)


@pytest.mark.parametrize("field", ["source_seconds", "recovery_seconds"])
@pytest.mark.parametrize("value", [None, 0, -1, True, "1.0", float("nan"), float("inf"), float("-inf"), 10**400])
def test_durations_must_be_positive_finite_numbers(field, value):
    with pytest.raises(ValueError):
        render(record() | {field: value})


def test_tiny_duration_does_not_claim_zero_seconds():
    assert "0.1초 미만" in render(record() | {"source_seconds": 0.001})
