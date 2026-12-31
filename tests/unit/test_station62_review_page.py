"""Synthetic inputs only. The offline review page must never certify deployment."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import re

import pytest

from scripts.station62_review_page import render


def sample(**kwargs):
    pins = {key: sha256(key.encode()).hexdigest()
            for key in ("plan", "station", "classroom", "rehearsal", "capacity")}
    row = dict(release="R10.49.62", cpu="arm64", edition="standard", enrollment=20, students=20,
               limits_ms=dict(p95=2500, max=4200), within_limits=True,
               waves=dict(first=dict(p95=2500, max=4200), final=dict(p95=2000, max=3001)),
               sha256=pins, synthetic=True, production_approved=False)
    row.update(kwargs)
    return row


class Offline(HTMLParser):
    def __init__(self):
        super().__init__()
        self.policy = []
        self.columns = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        assert tag not in {"a", "script", "link", "iframe", "img", "form", "object", "base", "embed"}
        assert all(not key.startswith("on") and key not in {"src", "href", "action", "style"} for key, _ in attrs)
        data = dict(attrs)
        if tag == "meta" and "http-equiv" in data:
            assert data["http-equiv"] == "Content-Security-Policy"
            self.policy.append(data["content"])
        if tag == "th":
            assert data["scope"] in {"col", "row"}
            (self.columns if data["scope"] == "col" else self.rows).append(tag)


def test_one_static_page_with_exact_styles_and_named_pins_only():
    row = sample()
    raw = render(row)
    assert isinstance(raw, bytes) and raw == render(dict(row, private="untrusted", path="/tmp/user"))
    assert raw == render(dict(row, sha256=dict(row["sha256"], extra="unknown")))
    html = raw.decode()
    page = Offline()
    page.feed(html)
    page.close()
    assert len(page.columns) == 4 and len(page.rows) == 2
    css, = re.findall(r"<style>(.*?)</style>", html, re.S)
    digest = b64encode(sha256(css.encode()).digest()).decode("ascii")
    policy, = page.policy
    assert set(policy.split("; ")) == {"default-src 'none'", "connect-src 'none'", "script-src 'none'",
                                      "form-action 'none'", "base-uri 'none'", f"style-src 'sha256-{digest}'"}
    assert "url(" not in css and "@import" not in css
    assert all(key in css for key in ("prefers-color-scheme:dark", "@media print", "max-width:31rem"))
    assert all(html.count(pin) == 1 for pin in row["sha256"].values())
    assert all(text in html for text in ("시험 전에 합의", "같은 장비", "원본과 대조", "실제 장비", "교내망",
                                          "결과의 진위", "보증하지 않습니다", "별도 승인", "실제 수업"))
    assert "최신 점수 60점" in html and "이전 최고점 100점" in html


@pytest.mark.parametrize("enrollment, students", [(1, 20), (20, 20), (21, 40), (40, 40)])
def test_equality_is_within_both_limits(enrollment, students):
    html = render(sample(enrollment=enrollment, students=students)).decode()
    assert '<strong class="badge">기준 이내</strong>' in html and "RESULT.html" not in html
    assert "표준판 · arm64" in html and f"수강 예정 {enrollment}명" in html
    assert f"모의 학생 {students}명 · 1명당 2회 제출 · 채점 작업자 4명" in html
    assert html.count("<small>기준 이내</small>") == 4
    assert html.count("2.500초") == html.count("4.200초") == 2
    assert "2.000초" in html and "3.001초" in html


@pytest.mark.parametrize("wave", ["first", "final"])
@pytest.mark.parametrize("metric", ["p95", "max"])
def test_a_single_millisecond_in_any_cell_is_not_rounded_away(wave, metric):
    row = sample(cpu="amd64", edition="google", within_limits=False)
    row["waves"][wave][metric] = row["limits_ms"][metric] + 1
    html = render(row).decode()
    assert '<strong class="badge over">기준 초과</strong>' in html
    assert "Google 연동판 · amd64" in html and "외부 Google 계정 로그인은 확인하지 않았습니다" in html
    assert "RESULT.html" in html and "같은 기준으로 다시 시험" in html
    cells = re.findall(r"<td[^>]*>([^<]*)<small>([^<]*)</small></td>", html)
    pos = (0 if metric == "p95" else 2) + (0 if wave == "first" else 1)
    assert len(cells) == 4 and cells[pos] == ("2.501초" if metric == "p95" else "4.201초", "0.001초 초과")
    assert sum(status == "기준 이내" for _, status in cells) == 3


def test_duration_boundaries_and_independent_excess_values():
    row = sample(limits_ms=dict(p95=1, max=86_400_000),
                 waves=dict(first=dict(p95=1, max=1), final=dict(p95=1, max=86_399_999)))
    html = render(row).decode()
    assert "86400.000초" in html and "86399.999초" in html
    html = render(sample(limits_ms=dict(p95=1000, max=2000), within_limits=False)).decode()
    assert re.findall(r"<small>([^<]+) 초과</small>", html) == ["1.500초", "1.000초", "2.200초", "1.001초"]


@pytest.mark.parametrize("changes", [
    dict(release="R10.49.61"), dict(cpu="<script>"), dict(edition="other"),
    dict(synthetic=1), dict(production_approved=True), dict(enrollment=True), dict(enrollment=21),
    dict(enrollment=41), dict(students=20.0), dict(within_limits=False), dict(within_limits=1),
    dict(limits_ms=dict(p95=True, max=4000)), dict(limits_ms=dict(p95=4201, max=4200)),
    dict(limits_ms=dict(p95=1, max=86_400_001)), dict(limits_ms=dict(p95=1, max=1)),
    dict(sha256={}), dict(sha256=dict(sample()["sha256"], station="a" * 63 + "<")),
])
def test_unverified_or_inconsistent_summary_is_not_rendered(changes):
    with pytest.raises(ValueError):
        render(sample(**changes))


@pytest.mark.parametrize("p95, maximum", [(0, 1), (1, 86_400_000), (2, 1), (1.2, 20), (1, True)])
def test_invalid_wave_does_not_become_a_success_report(p95, maximum):
    row = sample(within_limits=maximum <= 4200)
    row["waves"]["final"] = dict(p95=p95, max=maximum)
    with pytest.raises(ValueError):
        render(row)
