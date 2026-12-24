"""Offline class delivery evidence is read-only and can never approve a release."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
from pathlib import Path
import re
import runpy

import pytest


RENDER = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/python_class_review_ui.py"))["render"]
NOTICE = "notices/browser/license.txt"


def _sample():
    return dict(
        release="R10.2", production_approved=False, limits=["설치 기종별 확인이 필요합니다."],
        artifacts=[dict(name="teacher/private.zip", scope="교수자 전용", bytes=1234, sha256="4" * 64)],
        rows=[
            dict(group="학생 실습실", name="Pyodide", version="0.27.7", location="browser/runtime.js",
                 label="MPL-2.0", status="동봉", links=[["라이선스", NOTICE]]),
            dict(group="교수자 서버", name="Autograde", version="0.1.0", location="server",
                 label="교수자용", status="자체 제품", links=[]),
            dict(group="격리 채점기", name="CPython", version="3.12", location="/usr/local",
                 label="CPython", status="원문 확인", links=[]),
            dict(group="pip 내장", name="package", version="0.1", location="pip/vendor",
                 label="내장 라이브러리", status="소스 원문", links=[["고지", NOTICE]]),
        ],
    )


def test_pinned_search_controls_and_complete_static_catalog():
    report = _sample()
    evidence = {NOTICE: b"license text", "private.txt": b"PRIVATE"}
    body = RENDER(report, evidence)
    assert body == RENDER(report, evidence)
    html = body.decode()
    assert 'id="filters"' in html and 'id="query"' in html and 'id="status"' in html
    assert 'id="inventory"' in html and 'id="empty"' in html and 'id="result"' in html
    assert 'aria-pressed="true"' in html and 'role="status"' in html
    assert "평가용 · 출시 승인 전" in html and "원문 확인 필요</dt><dd>1건" in html
    assert "연결한 원문 파일</dt><dd>1개" in html
    assert all(item["name"] in html for item in report["rows"])
    assert "PRIVATE" not in html and "license text" not in html
    assert set(re.findall(r'href="([^"]+)"', html)) == {
        "#catalog", "#files", NOTICE, "report.json", "SBOM.cdx.json", "SHA256SUMS"}
    assert "prefers-color-scheme:dark" in html and "@media print" in html
    assert "default-src 'none'" in html and "'unsafe-inline'" not in html
    for tag in ("script", "style"):
        content, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(content.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    for forbidden in ("innerHTML", "localStorage", "sessionStorage", "fetch(", "eval(", "document.write"):
        assert forbidden not in html


def test_inert_data_even_for_html_like_text():
    marker = '</script><img src="https://example.test" onerror=alert(1)>'
    report = _sample()
    report.update(release=marker, limits=[marker], private="DO_NOT_INCLUDE")
    report["artifacts"][0].update(name=marker, scope=marker)
    report["rows"][0].update(name=marker, version=marker, location=marker, label=marker, links=[[marker, NOTICE]])
    body = RENDER(report, {NOTICE: b"text"}).decode()
    assert "<img" not in body and "DO_NOT_INCLUDE" not in body
    assert body.count("<script>") == body.count("</script>") == 1
    assert unescape(body).count(marker) >= 9


def test_parent_package_notices_require_a_link_and_keep_their_own_filter():
    report = _sample()
    row = report["rows"][0]
    row.update(group="서버 내장 명세", status="상위 원문", label="상위 패키지 원문 · 적용 범위 확인")
    html = RENDER(report, {NOTICE: b"text"}).decode()
    assert 'button data-group="서버 내장 명세"' in html
    assert 'option value="상위 원문"' in html
    assert "상위 패키지 원문 · 적용 범위 확인" in html
    row["links"] = []
    with pytest.raises(ValueError, match="고지 상태"):
        RENDER(report, {NOTICE: b"text"})


@pytest.mark.parametrize("path", [
    "https://example.test/notices/license.txt", "//server/notices/license.txt",
    "/notices/license.txt", "notices/../private.txt", "notices/%2e%2e/private.txt",
    "notices/./license.txt", "notices//license.txt", "notices/a\\b.txt",
    "notices/license.txt?token=1", "notices/license.txt#link", "notices/review.html",
    "notices/javascript:alert.txt", 'notices/a" onclick="bad.txt', "notices/a\nb.txt",
    "notice/license.txt", "notices/license.txt ",
])
def test_notices_must_be_canonical_relative_text_paths(path):
    report = _sample()
    report["rows"][0]["links"] = [["원문", path]]
    with pytest.raises(ValueError, match="고지 원문"):
        RENDER(report, {NOTICE: b"text", path: b"x"})


@pytest.mark.parametrize("evidence", [{}, {NOTICE: b""}, {NOTICE: b" "}, {NOTICE: "not bytes"}])
def test_missing_original_cannot_be_described_as_bundled(evidence):
    with pytest.raises(ValueError, match="고지 원문"):
        RENDER(_sample(), evidence)


@pytest.mark.parametrize("change", [
    dict(production_approved=True), dict(production_approved=0), dict(license_review_complete=True),
    dict(rows=[]), dict(artifacts=[]),
])
def test_missing_or_approved_review_is_rejected(change):
    with pytest.raises(ValueError):
        RENDER(_sample() | change, {NOTICE: b"text"})


@pytest.mark.parametrize("edit", [dict(links=[]), dict(group="unknown"), dict(status="승인 완료")])
def test_mismatched_notice_state_or_unknown_filter_is_rejected(edit):
    report = _sample()
    report["rows"][0].update(edit)
    with pytest.raises(ValueError):
        RENDER(report, {NOTICE: b"text"})
