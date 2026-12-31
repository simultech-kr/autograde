"""The field runner validates exact receipts before invoking this portable renderer."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re

import pytest

from scripts.station61_report import render


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"


def sample(edition="standard"):
    return json.loads((ASSETS / "ubuntu-dr71" / f"{edition}.json").read_bytes())


@pytest.mark.parametrize("edition,title", [("standard", "표준판"), ("google", "Google 연동판")])
@pytest.mark.parametrize("cpu,device", [("arm64", "ARM64"), ("amd64", "x86-64")])
def test_report_is_self_contained_and_labels_the_rehearsal(edition, title, cpu, device):
    data = sample(edition)
    if cpu == "amd64":
        # Simulate the field reader's architecture substitution, not completion of a real PC run.
        data.update(target="ubuntu-amd64", grader="example-grader", kit_sha256="1" * 64)
    raw = render(data)
    assert 0 < len(raw) < 15 * 1024
    text = raw.decode()
    assert text.startswith('<!doctype html>\n<html lang="ko">')
    assert f"R10.49.61 · {title} · Ubuntu 24.04 {device}" in text
    assert ("시험용 Google 계정" in text) == (edition == "google")
    assert re.findall(r"<dd>(\d+)점</dd>", text) == ["60", "100", "60"]
    for label in ("이전 최고점", "최신 점수", "복원·재제출 통과", "거부한 요청 7건",
                  "실제 수업 전에 직접 확인할 일", "최신 원본을 대조하지 않았습니다", "운영 승인은 별도"):
        assert label in text
    assert not re.search(r"<(?:link|script|iframe|form|img)\b|(?:href|src|style)=|https?:|url\(", text, re.I)
    style, = re.findall(rb"<style>(.*?)</style>", raw, flags=re.S)
    digest = b64encode(sha256(style).digest()).decode()
    assert f"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'" in text
    assert all(token in style for token in (b"@media print", b"prefers-color-scheme:dark", b"max-width:"))


def test_report_does_not_reflect_raw_fields_or_diagnostics():
    data = sample()
    expected = render(data)
    attack = '<script>alert("not part of a report")</script>'
    data.update(detail=attack, kit_sha256=attack, elapsed_seconds=attack, student_name=attack)
    data["detached"]["supplement"] = attack
    assert render(data) == expected
    for key in ("edition", "target"):
        with pytest.raises(ValueError) as error:
            render(dict(data, **{key: attack}))
        assert attack not in str(error.value)


@pytest.mark.parametrize("change", [
    {"external_google_account_tested": True}, {"production_approved": True}, {"tcg": True},
    {"synthetic": 1}, {"restored": False}, {"ok": False}, {"student_latest_and_previous_best": [100, 60]},
    {"previous_best": 60}, {"portal_and_api_history": [60, 100]}, {"previous_ide_session_revoked": False},
    {"edition": "google"}, {"release": "R10.49.60"}, {"detached": None},
])
def test_never_label_inconsistent_summary_as_passed(change):
    with pytest.raises(ValueError):
        render(dict(sample(), **change))


def test_all_seven_rejections_and_synthetic_confirmation_are_required():
    data = sample()
    rejected = data["detached"]["rejected"]
    for index in range(7):
        proof = dict(data["detached"], rejected=rejected[:index] + rejected[index + 1:])
        with pytest.raises(ValueError):
            render(dict(data, detached=proof))
    for field, value in (("synthetic_confirmation", False), ("latest_data_compared", True),
                         ("original_unreadable_during_recovery", False), ("access_review_required", False)):
        with pytest.raises(ValueError):
            render(dict(data, detached=dict(data["detached"], **{field: value})))
