"""Synthetic, aggregate-only examples for both operator handoffs."""
from html.parser import HTMLParser

import pytest

from scripts.grading_check import report


def sample():
    """One interrupted class with mixed evidence, suitable for offline layout checks."""
    return dict(
        release="7e38d1d20d87", edition="standard", platform="ubuntu", scope="course",
        status="interrupted", log="tail", checked_at="2026-12-31T01:02:03Z",
        counts=dict(worker_interrupted=2, sandbox_execution_failed=6, budget_exhausted=1,
                    waiting=3, running=2, other_failures=0, blocked=0, older=1, latest=7,
                    repeated=1, graded=0, published=0),
        events=dict(sandbox_create_failed=2, sandbox_cleanup_failed=0, fixed_stdio_execution_failed=0,
                    fixed_stdio_protocol_error=0, fixed_stdio_toolchain_unavailable=0,
                    fixed_stdio_input_permissions=1, fixed_stdio_invalid_recipe=0,
                    sandbox_execution_failed=0, unknown=0, ambiguous=1),
    )


def _one(**counts):
    row = sample()
    row.update(scope="receipt", release="3d1ca87cd4ba", platform="macos", edition="google",
               status="clear", log="not_needed")
    row["counts"] = {key: counts.get(key, 0) for key in row["counts"]}
    row["events"] = dict.fromkeys(row["events"], 0)
    return row


class Page(HTMLParser):
    def __init__(self, raw):
        super().__init__()
        self.tags = []
        self.targets = set()
        self.links = []
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for name, value in attrs:
            assert not name.startswith("on") and name not in {"src", "srcset"}
            if name == "id":
                assert value not in self.targets
                self.targets.add(value)
            if name == "href":
                assert value.startswith("#")
                self.links.append(value[1:])


def test_self_contained_document():
    html = report.render(sample())
    page = Page(html)
    assert not {"script", "form", "iframe", "object", "link", "img"}.intersection(page.tags)
    assert page.tags.count("main") == page.tags.count("h1") == 1
    assert page.links and set(page.links) <= page.targets
    for marker in ('lang="ko"', "default-src 'none'", "@media print", "prefers-color-scheme", ":focus-visible"):
        assert marker in html
    assert "url(" not in html


@pytest.mark.parametrize("display", [report.render, report.describe])
def test_evidence_and_next_steps(display):
    text = display(sample())
    for word in ("채점 중단 8건", "선택한 수업", "표준판", "Ubuntu", "7e38d1d20d87", "2026-12-31 10:02:03 KST",
                 "작업자 중단", "격리 실행 오류", "전체 채점 시간 부족", "이전 접수", "복구 이력",
                 "bundle_sandbox_create_failed", "bundle_fixed_stdio_input_permissions", "구분 불가",
                 "끝부분", "첫 채점", "교수자 수업 개요 → 중단된 채점 확인", "재제출", "이전 실행"):
        assert word in text
    assert "bundle_sandbox_cleanup_failed" not in text


@pytest.mark.parametrize("display", [report.render, report.describe])
def test_receipt_and_institution_scope(display):
    row = _one(graded=1)
    text = display(row)
    for word in ("접수 한 건", "macOS", "Google 연동판", "3d1ca87cd4ba", "공개 대기"):
        assert word in text
    assert "중단된 채점 확인" not in text
    published = display(_one(published=1))
    assert "결과 공개 기록 있음" in published and "학생 화면" in published and "공개 완료" not in published
    assert "확인란" in display(sample())
    assert "채점 중" in display(_one(running=1))
    assert "채점 대기" in display(_one(waiting=1))
    row = _one()
    row.update(scope="institution")
    text = display(row)
    assert "기관 전체" in text and "기간 제한 없이" in text
    assert "공개 대기" not in text and "정상입니다" not in text


@pytest.mark.parametrize("display", [report.render, report.describe])
def test_recovery_restrictions_and_missing_evidence(display):
    row = _one(sandbox_execution_failed=1, blocked=1)
    row.update(status="review", log="unavailable")
    row["events"]["unknown"] = 1
    text = display(row)
    assert "복구 보류" in text and "확인할 수 없습니다" in text and "단계 미확인" in text
    assert "이 접수로 채점 복구" not in text
    row = _one(sandbox_execution_failed=1, latest=1, repeated=1)
    row.update(status="interrupted")
    assert "복구 이력" in display(row) and "bundle_" not in display(row)


@pytest.mark.parametrize("display", [report.render, report.describe])
def test_all_worker_hints_are_labeled_separately_from_other_failures(display):
    row = sample()
    row.update(log="complete", status="review")
    row["events"] = dict.fromkeys(row["events"], 1)
    row["counts"].update(worker_interrupted=0, sandbox_execution_failed=10, budget_exhausted=0,
                         latest=9, repeated=0, other_failures=2)
    text = display(row)
    assert "채점 중단 10건" in text and "기타 실패" in text
    assert "현재 로그 파일 전체" in text and "원인을 확정할 수 없습니다" in text
    for phase in row["events"].keys() - {"unknown", "ambiguous"}:
        assert "bundle_" + phase in text
    assert "bundle_unknown" not in text and "bundle_ambiguous" not in text
    review = _one(other_failures=1)
    review.update(status="review")
    text = display(review)
    assert "기타 실패" in text and "중단된 채점 확인" not in text


@pytest.mark.parametrize("display", [report.render, report.describe])
def test_never_echo_arbitrary_payloads(display):
    row = sample()
    secret = "PRIVATE <script>student()</script> /home/secrets bsub_PRIVATE"
    row.update(receipt=secret, course=secret, message=secret)
    row["counts"]["student"] = secret
    row["events"][secret] = 1
    assert display(row) == display(sample())
    for field in ("checked_at", "release", "scope", "edition", "platform", "status", "log"):
        with pytest.raises(ValueError, match="점검") as caught:
            display(dict(row, **{field: secret}))
        assert "PRIVATE" not in str(caught.value)
    for target, key in (("counts", "running"), ("events", "sandbox_create_failed")):
        for value in (secret, True, -1):
            with pytest.raises(ValueError, match="점검"):
                display(dict(row, **{target: dict(row[target], **{key: value})}))
