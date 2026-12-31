"""Offline exercise report layouts and boundaries. No live classroom is required."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

import pytest

from scripts.station61_capacity_report import render


ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets"


def fixture(edition="standard", students=40, cpu="arm64"):
    # Only the 40-seat ARM64 rows are measured .61 output. Simulate alternate
    # layout inputs with earlier 20-seat timings and explicit sample refresh data.
    subfolder = "ubuntu-68/capacity40" if students == 40 else "ops-linux58/capacity"
    data = json.loads((ASSETS / subfolder / f"{edition}.json").read_bytes())
    data["target"] = f"ubuntu-{cpu}"
    if students == 20:
        data.update(release="R10.49.61", refresh=dict(
            samples=40, published_after_minute=0, late_publication_to_visible_seconds=None,
            publication_to_visible_seconds=dict(max=2, p95=1)))
    return data


@pytest.mark.parametrize("edition", ("standard", "google"))
@pytest.mark.parametrize("students", (20, 40))
@pytest.mark.parametrize("cpu", ("arm64", "amd64"))
def test_offline_layout_has_one_edition_two_waves_and_distinct_measurements(edition, students, cpu):
    data = fixture(edition, students, cpu)
    original = deepcopy(data)
    raw = render(data)
    assert data == original and 0 < len(raw) < 64 * 1024
    html = raw.decode()
    label = "표준판" if edition == "standard" else "Google 연동판"
    arch = "ARM64" if cpu == "arm64" else "x86-64"
    assert f"{label} · Ubuntu 24.04 {arch}" in html
    assert ("실제 Google 로그인" in html) == (edition == "google")
    assert f"{students}명 모의 동시 제출 결과" in html
    assert f"점수 응답 {2 * students} / {2 * students}건 확인" in html
    assert f"회차별 {students}건 중 {students * 95 // 100}번째" in html
    assert f"전체 {students * 2}건 중 {students * 95 // 50}번째" in html
    assert "운영을 승인하지 않습니다" in html
    refresh = data["refresh"]
    lag = refresh["publication_to_visible_seconds"]
    assert f'P95는 {lag["p95"]:.3f}초, 최대는 {lag["max"]:.3f}초' in html
    assert f'{refresh["published_after_minute"]} / {2 * students}건' in html
    if students == 20:
        assert "이상 걸린 0건" not in html
    else:
        assert f'최대 {refresh["late_publication_to_visible_seconds"]["max"]:.3f}초' in html
    for key in ("first", "final"):
        wave = data["waves"][key]
        for pair in (wave["receipt_to_running_seconds"], wave["running_to_graded_seconds"],
                     wave["graded_to_publication_seconds"], wave["receipt_to_publication_seconds"],
                     data["metrics"][key + "_visible_seconds"], data["metrics"][key + "_receipt_seconds"]):
            assert f'<b>{pair["p95"]:.3f}</b><span>{pair["max"]:.3f}</span>' in html
        assert f'최대 대기 {wave["queue_peak"]}건 · 채점 중 최대 {wave["running_peak"]}건' in html
    assert html.count("<svg ") == html.count('<path class="queue"') == html.count('<path class="running"') == 2
    assert "대기 0건, 채점 중 0건" in html


def test_exact_stylesheet_policy_and_no_external_urls_or_raw_telemetry():
    data = fixture()
    raw = render(data)
    css, = re.findall(rb"<style>(.*?)</style>", raw, re.S)
    pin = b64encode(sha256(css).digest())
    assert b"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-" + pin + b"'" in raw
    assert not re.search(rb"<(?:script|img|link|iframe|form)\b|(?:href|src|style)=|url\(|https?:", raw, re.I)
    assert b"@media print" in css and b"prefers-color-scheme:dark" in css
    injected = "<script>unexpected()</script>"
    data.update(support_message=injected, server_sha256=injected, wheel_sha256=injected, elapsed_seconds=injected)
    assert render(data) == raw


@pytest.mark.parametrize("key,value", [
    ("students", 60), ("edition", "public"), ("target", "windows"), ("workers", 2),
    ("clean_stop", False), ("production_approved", True), ("physical_seats", True),
    ("metrics.portal_results", 79), ("refresh.publication_to_visible_seconds.max", float("inf")),
    ("refresh.published_after_minute", 0), ("metrics.retries.web_busy", True),
    ("waves.first.queue_peak", 20), ("metrics.first_visible_seconds.p95", float("nan")),
    ("waves.final.timeline", [[0, 0, 0, 0, 0], [9, 1, 0, 0, 39]]),
    ("waves.first.timeline", [[0, 0, 0, 0, 0], ["<script>", 0, 0, 0, 40]]),
])
def test_unsafe_plot_or_unfinished_run_never_becomes_a_report(key, value):
    row = fixture()
    parent = row
    *keys, field = key.split(".")
    for name in keys:
        parent = parent[name]
    parent[field] = value
    with pytest.raises(ValueError) as error:
        render(row)
    assert "<script>" not in str(error.value)


def test_interpretation_tracks_the_actual_slowest_stage():
    data = fixture()
    claim = "두 회차 모두 채점 시작 전 대기 구간의 P95가 가장 컸습니다."
    assert claim in render(data).decode()
    data["waves"]["first"]["receipt_to_running_seconds"]["p95"] = 1
    assert claim not in render(data).decode()
