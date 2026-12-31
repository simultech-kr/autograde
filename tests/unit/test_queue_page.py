"""The queue handoff uses only anonymous totals and a closed error vocabulary."""
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path

import pytest

from scripts.portal_setup import queue_page as page


SECRET = '/private/untrusted-student/<script>alert(99)</script>'


def sample(**fields):
    row = dict(schema="autograde.queue.v1", release="R10.49.62", code="interrupted", ok=False,
               scope="course", checked_at="2026-12-28T18:40:51+00:00", samples=3,
               elapsed_seconds=20, engine="ready", production_approved=False,
               counts=dict(waiting=2, running=1, latest=3, older=4, blocked=0, other_failures=0),
               follow=dict(tracked=18, completed=8, published=7, held=1, unresolved=10))
    return row | fields


class _Offline(HTMLParser):
    def __init__(self):
        super().__init__()
        self.visible = []
        self.csp = None
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "a", "link", "form", "iframe", "img", "object", "embed", "button", "base"}
        assert not any(k.startswith("on") or k in ("href", "src", "action") for k, _ in attrs)
        if tag == "style":
            self.in_style = True
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.csp = dict(attrs)["content"]

    def handle_data(self, data):
        if not self.in_style:
            self.visible.append(data)

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False


def outputs(row):
    previous = deepcopy(row)
    html = page.render(row)
    console = page.text(row)
    assert row == previous
    assert "untrusted-student" not in html + console
    check = _Offline()
    check.feed(html)
    check.close()
    assert all(v in check.csp for v in ("default-src 'none'", "base-uri 'none'", "form-action 'none'"))
    assert all(v in html for v in ('lang="ko"', 'name="viewport"', "@media print", "prefers-color-scheme:dark"))
    assert "url(" not in html and "@import" not in html
    return "".join(check.visible), console


def test_aggregate_counts_and_handoff_match_the_instructor_ui():
    row = sample(student_key=SECRET, message=SECRET, course_key=SECRET)
    row["counts"]["submission_id"] = row["follow"]["path"] = SECRET
    root = Path(__file__).resolve().parents[2] / "src/autograde"
    original = (root / "instructor_grading_recovery.py").read_text("utf-8")
    labels = ["중단된 채점 확인", "답안·복구 확인", "이 접수로 채점 복구", "선택한 접수로 채점 복구", "제출·채점 현황"]
    assert all(label in original for label in labels)
    for report in outputs(row):
        assert report.index("대기열 현황") < report.index("접수 추적 결과") < report.index("교수자 인계")
        for label in (*labels, "수업 개요", "선택한 수업", "2026-12-29 03:40:51 KST",
                      "2026-12-28 18:40:51 UTC", "3회 · 20초", "최대 50건", "기관이 결정합니다"):
            assert label in report
        flat = report.replace(" ", "")
        for expected in ("채점대기2건", "채점중1건", "최신접수중단3건", "이전접수중단4건", "추적대상18건",
                         "채점완료8건", "공개됨7건", "공개대기1건", "미완료10건"):
            assert expected in flat


@pytest.mark.parametrize("code,count", [("quiet", 0), ("resolved", 1200)])
def test_quiet_and_completed_are_distinct_from_release_approval(code, count):
    row = sample(code=code, ok=True, scope="site", samples=1, elapsed_seconds=0, engine="not_checked",
                 counts=dict.fromkeys(sample()["counts"], 0),
                 follow=dict(tracked=count, completed=count, published=0, held=count, unresolved=0))
    for report in outputs(row):
        assert "기관 전체" in report and "1회 · 0초" in report and "점검 안 함" in report
        assert "이 접수로 채점 복구" not in report
        if count:
            assert "공개대기1,200건" in report.replace(" ", "")
            assert "공개 시점" in report and "채점이 끝났습니다" in report
        else:
            assert "처리할 접수가 없습니다" in report and "공개 시점" not in report


def test_waiting_is_not_a_recovery_request():
    row = sample(code="waiting", counts=dict(sample()["counts"], latest=0, older=0),
                 follow=dict(tracked=3, completed=0, published=0, held=0, unresolved=3))
    for report in outputs(row):
        assert "진행 중인 채점" in report and "다시 점검" in report
        assert "이 접수로 채점 복구" not in report


@pytest.mark.parametrize("code,state,label", [
    ("engine", "offline", "연결 안 됨"), ("engine", "needs_grader", "채점기 등록 필요"),
    ("engine", "unknown", "확인 불가"), ("attention", "ready", "준비됨"),
])
def test_hold_recovery_until_environment_verified(code, state, label):
    for report in outputs(sample(code=code, engine=state)):
        assert "복구를 보류" in report and label in report
        assert "이 접수로 채점 복구" not in report and "선택한 접수로 채점 복구" not in report


@pytest.mark.parametrize("code", [
    "configuration", "installation", "stopped", "changed", "database", "mismatch", "limit", "cancelled", "internal",
])
def test_errors_render_only_fixed_instructions(code):
    row = sample(code=code, message=SECRET, checked_at=SECRET, engine=SECRET)
    assert outputs(row) == outputs(dict(code=code, counts=None, follow=None, samples=0))
    for report in outputs(row):
        assert code in report and "추적 결과" not in report
        assert "접수로 채점 복구" not in report and "처리할 접수가 없습니다" not in report


@pytest.mark.parametrize("bad", [
    {"code": SECRET}, {"code": []}, {"release": SECRET}, {"scope": SECRET}, {"checked_at": SECRET},
    {"engine": SECRET}, {"production_approved": True}, {"samples": False}, {"elapsed_seconds": -1},
    {"counts": dict(sample()["counts"], waiting=SECRET)}, {"counts": None}, {"follow": None},
    {"follow": dict(sample()["follow"], completed=9)}, {"follow": dict(sample()["follow"], tracked=19)},
    {"code": "quiet", "ok": True}, {"code": "resolved", "ok": True}, {"ok": 0},
])
def test_invalid_values_cannot_leak_or_produce_success(bad):
    assert outputs(sample(**bad)) == outputs({"code": "internal"})
