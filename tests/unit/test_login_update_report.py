"""Render synthetic in-memory examples only. No VM output or public files are written."""
from copy import deepcopy
from html.parser import HTMLParser
import os

import pytest

if os.name != "posix":
    pytest.skip("The Ubuntu evidence reader uses the POSIX trial tools", allow_module_level=True)

from scripts.portal_installer.login_update_report import render
from test_login_update_proof import audit, fixture


def _inputs():
    first, second = fixture(), fixture("google")
    second["overlap"].update(before=dict(pending=37, running=1), after=dict(pending=0, running=0),
                             p95_ms=1832, max_ms=2394)
    for row in (first, second):
        audit.validate(row, row["operator_zip"])
    return first, second


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.edition = self.metric = self.csp = None
        self.metrics = {}
        self.language = None

    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "link", "iframe", "img", "form", "object", "embed", "audio", "video"}
        assert not any(k.startswith("on") or k in ("src", "href", "action") for k, _ in attrs)
        attributes = dict(attrs)
        if tag == "html":
            self.language = attributes["lang"]
        elif attributes.get("http-equiv") == "Content-Security-Policy":
            self.csp = attributes["content"]
        elif tag == "article":
            self.edition = attributes["data-edition"]
            assert self.edition not in self.metrics
            self.metrics[self.edition] = {}
        elif "data-metric" in attributes:
            self.metric = attributes["data-metric"]
            self.metrics[self.edition][self.metric] = []

    def handle_endtag(self, tag):
        if tag in ("tr", "dd"):
            self.metric = None
        elif tag == "article":
            self.edition = None

    def handle_data(self, data):
        if self.metric and data.strip():
            self.metrics[self.edition][self.metric].append(data.strip())


def test_offline_report_maps_distinct_latency_and_inclusive_counts_without_mutation():
    pair = _inputs()
    original = deepcopy(pair)
    raw = render(*pair)
    assert isinstance(raw, bytes) and raw == render(*pair) and original == pair
    document = raw.decode("utf-8")
    page = Page()
    page.feed(document)
    page.close()
    assert page.language == "ko" and "default-src 'none'" in page.csp and "form-action 'none'" in page.csp
    assert all(key not in document.lower() for key in ("@import", "url(", "https://", "http://"))
    assert "@media print" in document and "prefers-color-scheme:dark" in document
    assert page.metrics == {
        "standard": dict(p95_ms=["232 ms"], max_ms=["260 ms"], before=["로그인 직전", "40건", "2건"],
                         after=["응답 직후", "28건", "1건"]),
        "google": dict(p95_ms=["1,832 ms"], max_ms=["2,394 ms"], before=["로그인 직전", "37건", "1건"],
                       after=["응답 직후", "0건", "0건"]),
    }
    for text in ("Mac 한 대", "Ubuntu 24.04 ARM64", "채점 작업자 2개", "합성 학번·비밀번호",
                 "실제 Google 인증", "외부 실습실 PC", "시험하지 않았습니다", "전산 담당자", "교수자",
                 "최신 점수와 이전 최고점", "실행 중인 건도 포함", "합친 요청 수", "재시도는 0건"):
        assert text in document


def test_never_echo_guest_identifiers_or_arbitrary_payloads():
    pair = _inputs()
    expected = render(*pair)
    for report in pair:
        for private in (report["guest"]["boot_id"], report["guest"]["checker_sha256"],
                        report["wheel_sha256"], report["target_sha256"], report["image"]):
            assert private.encode() not in expected
        # These malformed inputs must be rejected upstream. Presentation must not
        # start echoing new fields even if the schema grows later.
        for node in (report, report["guest"], report["overlap"], report["overlap"]["after"]):
            node["private"] = "<script>never-export</script>"
    assert render(*pair) == expected


@pytest.mark.parametrize("path,bad", [
    (("operator_zip",), "google"), (("synthetic",), False), (("production_approved",), True),
    (("passed",), False), (("stopped",), False), (("originals_matched",), False),
    (("upgrade", "status"), "failed"), (("rollback", "receipts"), 79),
    (("rollback", "configuration_and_databases_unchanged"), False),
    (("cross_student_denials",), 39), (("final_backup_receipts",), 79),
    (("overlap", "before", "pending"), 2), (("overlap", "after", "running"), 3),
    (("overlap", "after", "pending"), 0), (("overlap", "after", "pending"), 41),
    (("overlap", "retries"), 1), (("overlap", "login_successes"), 39),
    (("overlap", "p95_ms"), "<script>bad</script>"), (("overlap", "p95_ms"), 261),
    (("overlap", "max_ms"), True), (("overlap", "max_ms"), 60_001), (("overlap",), None),
])
def test_no_success_page_for_incomplete_or_mixed_display_data(path, bad):
    standard, google = _inputs()
    node = standard
    for field in path[:-1]:
        node = node[field]
    node[path[-1]] = bad
    with pytest.raises(ValueError):
        render(standard, google)
