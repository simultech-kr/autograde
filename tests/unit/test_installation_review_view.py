"""Offline report invariants, no installed packages or live servers required."""
from base64 import b64encode
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from pathlib import Path
import re
import runpy

import pytest


render = runpy.run_path(str(Path(__file__).resolve().parents[2] /
                           "scripts/installation_review/view.py"))["render"]


def sample():
    components = [dict(ecosystem=system, status=status, name=name, version="1.0", path="path/" + name,
                       license="MIT", manifest_sha256="e" * 64 if status in ("present", "tool") else None,
                       dev=False, optional=status == "optional_absent", first_party=name == "school-autograde")
                  for system, status, name in (("python", "present", "school-autograde"),
                                               ("npm", "present", "react"),
                                               ("npm", "optional_absent", "@next/swc-linux-arm64-gnu"),
                                               ("python", "tool", "pip"))]
    return dict(release="R9.8", kit_sha256="f" * 64, source_commit="c" * 40, trial=True, production_approved=False,
                passed=True, source_count=310, changed_sources=[], components=components)


class Inspector(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.elements = []
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


def test_static_inventory_embeds_filters_and_preserves_source_identity():
    data = sample()
    page = render(data).decode()
    assert "점검 범위에서 차이가 없습니다" in page and "기관 평가판 · R9.8" in page
    assert "정식 배포에는 별도 승인이 필요합니다" in page
    assert data["kit_sha256"] in page and data["source_commit"] in page
    assert "설치 도구 (1)" in page and "선택 미설치 (1)" in page and "확인 필요 (0)" in page
    assert '<section id="source-changes"' not in page
    assert page.count("<details>") == 4 and page.count('data-status="present"') == 2
    assert "<noscript>" in page and "@media print" in page and "prefers-color-scheme:dark" in page
    assert render(data) == render(dict(data, components=list(reversed(data["components"]))))


def test_issue_summary_and_priority_keep_sources_separate_from_components():
    data = sample()
    data.update(passed=False, changed_sources=["src/server.py", "src/b.py"])
    data["components"].extend(dict(data["components"][0], name=name, status=status)
                              for name, status in (("xxx", "missing"), ("yyy", "mismatch"), ("zzz", "unexpected")))
    page = render(data).decode()
    assert "설치 상태를 확인하세요" in page and "점검 범위에서 차이가 없습니다" not in page
    assert 'id="source-changes"' in page and "변경되거나 누락된 원본 파일 2개" in page
    assert "src/server.py" in page and "src/b.py" in page
    assert "확인 필요 (3)" in page and "전체 7개 중 확인이 필요한 항목 3개만 인쇄" in page
    assert page.index('data-status="unexpected"') < page.index('data-status="present"')
    assert "tbody tr.issue{display:table-row}" in page


def test_escaped_data_preserves_exact_csp_and_never_loads_any_network_resources():
    raw = """<script>alert('x')</script></style><svg onload="alert(1)">${style} & >"""
    data = sample()
    for key in ("kit_sha256", "release", "source_commit"):
        data[key] = raw
    data["changed_sources"] = [raw]
    data["practice_lab"] = dict(path=raw, matched=False, page=raw, expected_sha256=raw, expected_page_sha256=raw)
    for key in ("name", "version", "path", "license", "manifest_sha256"):
        data["components"][0][key] = raw
    page = render(data).decode()
    assert raw not in page and page.count(escape(raw)) >= 13
    elements = Inspector(page).elements
    assert all(tag not in ("svg", "img", "iframe", "object", "link", "base") for tag, _ in elements)
    assert all(not key.startswith("on") and key not in ("src", "action", "style")
               and (key != "href" or value.startswith("#")) for _, attrs in elements for key, value in attrs.items())
    csp, = [attrs["content"] for tag, attrs in elements if tag == "meta" and "http-equiv" in attrs]
    assert "default-src 'none'" in csp and "base-uri 'none'" in csp and "form-action 'none'" in csp
    assert "unsafe-" not in csp
    for tag in ("style", "script"):
        content, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(content.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in csp
        assert content in render(sample()).decode()


@pytest.mark.parametrize("token", ["status", "ecosystem"])
def test_unrecognised_control_tokens_never_enter_attributes(token):
    report = sample()
    report["components"][0][token] = '" onmouseover="alert(1)'
    with pytest.raises(KeyError):
        render(report)
