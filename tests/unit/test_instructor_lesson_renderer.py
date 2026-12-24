"""The classroom tab projects a single student-facing topic and no dashboard data."""
from html import escape
from html.parser import HTMLParser

import pytest

from autograde.instructor_teaching import render_lesson


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def elements(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]

    def markers(self):
        return [(name, attrs["data-testid"]) for name, attrs in self.tags if "data-testid" in attrs]


def topic(index, *, hint="몫과 나머지를 비교해 보세요.", example=None):
    return {"index": index, "evaluation": f"연습 조건 {index}의 경계를 확인합니다.",
            "hint": hint, "example": example}


def test_selected_topic_only_and_progressive_disclosure():
    cases = [
        topic(1, hint="다른 항목 힌트", example={"input": "OTHER-IN", "output": "OTHER-OUT"}),
        topic(3, example={"input": "31\n", "output": "500\n"}),
        topic(5),
    ]
    html = render_lesson("자전거 대여료 계산", cases, 3)
    page = Page(html)
    assert html.startswith("<!doctype html>") and page.elements("html") == [{"lang": "ko"}]
    assert len(page.elements("main")) == len(page.elements("article")) == len(page.elements("h1")) == 1
    assert "자전거 대여료 계산" in html and "수업 설명" in html and "이 탭만 공유하세요" in html
    assert cases[1]["evaluation"] in html and cases[1]["hint"] in html
    assert "무엇이 출력될까요?" in html and "<code>31\n</code>" in html
    assert page.markers() == [("h1", "lesson-topic"), ("pre", "lesson-input"),
                              ("details", "lesson-hint"), ("details", "lesson-output")]
    assert not any("open" in attrs for attrs in page.elements("details"))
    assert "<summary>힌트 보기</summary>" in html and "<summary>예상 출력 보기</summary>" in html
    assert html.index("힌트 보기") < html.index(cases[1]["hint"]) < html.index("예상 출력 보기")
    assert html.index("예상 출력 보기") < html.index("<code>500\n</code>")
    links = page.elements("a")
    assert [link["href"] for link in links] == ["1", "3", "5"]
    assert [link["href"] for link in links if link.get("aria-current") == "page"] == ["3"]
    assert all("target" not in link and "aria-label" in link for link in links)
    for forbidden in (cases[0]["evaluation"], cases[2]["evaluation"], "다른 항목 힌트", "OTHER-IN", "OTHER-OUT"):
        assert forbidden not in html


def test_receipt_fields_and_non_practice_io_never_reach_the_document():
    case = dict(topic(4), input="SECRET-IN", output="SECRET-OUT", title="TEACHER-ONLY",
                student_key="990001", name="SYNTHETIC-NAME", count=999, status="failed")
    html = render_lesson("함수 연습", [case], 4)
    assert Page(html).markers() == [("h1", "lesson-topic"), ("details", "lesson-hint")]
    assert "어떤 입력을 선택해야 할까요?" in html
    for token in ("SECRET", "TEACHER-ONLY", "990001", "SYNTHETIC-NAME", "999명", "failed", "미제출",
                  "통과", "실패", "미검사", "비공개", "숨김", "연습 입력", "예상 출력"):
        assert token not in html


def test_topic_without_example_or_hint_has_no_empty_disclosures():
    html = render_lesson("경계값", [topic(1, hint=" \n")], 1)
    assert not Page(html).elements("details")
    assert "힌트 보기" not in html and "예상 출력 보기" not in html
    assert Page(html).markers() == [("h1", "lesson-topic")]


def test_empty_input_and_output_are_legitimate_examples():
    case = topic(2, hint="", example={"input": "", "output": ""})
    html = render_lesson("기본 동작", [case], 2)
    assert "입력 없이 실행" in html and "아무것도 출력하지 않습니다." in html
    assert Page(html).markers() == [("h1", "lesson-topic"), ("pre", "lesson-input"), ("details", "lesson-output")]
    assert "힌트 보기" not in html


def test_projection_preserves_whitespace_and_treats_markup_as_text():
    title = '문제 </p><iframe src="x"></iframe>'
    evaluation = 'a < b && x > y </h1><script>alert(1)</script>'
    hint = '연습 </details><img src="x" onerror="x">'
    example = {"input": "\n\t  3 < 4\n", "output": '"<&>"</code><a href="3">연결</a>\n'}
    case = dict(topic(1, hint=hint, example=example), evaluation=evaluation)
    html = render_lesson(title, [case], 1)
    page = Page(html)
    for text in (title, evaluation, hint):
        assert escape(text) in html
    for text in example.values():
        assert f"<code>{escape(text)}</code>" in html
    for tag in ("iframe", "script", "base", "form", "img", "link", "object", "embed"):
        assert not page.elements(tag)
    assert len(page.elements("a")) == 1
    assert all("src" not in attrs and not any(k.startswith("on") for k in attrs) for _, attrs in page.tags)
    assert "default-src 'none'" in html and "no-referrer" in html
    assert "url(" not in html and "@import" not in html


def test_many_topics_are_in_a_compact_keyboard_accessible_picker():
    cases = [topic(i) for i in range(1, 51)]
    html = render_lesson("반복문", cases, 49)
    page = Page(html)
    assert "<summary>다른 항목 선택</summary>" in html
    links = page.elements("a")
    assert [link["href"] for link in links] == [str(i) for i in range(1, 51)]
    assert [link["href"] for link in links if link.get("aria-current")] == ["49"]
    assert all(c["evaluation"] not in html for c in cases if c["index"] != 49)
    assert "prefers-color-scheme: dark" in html and ":focus-visible" in html
    assert "viewport" in html and "@media(max-width:" in html


@pytest.mark.parametrize("indices,selected", [
    ([], 1), ([1], True), ([1], "1"), ([1, 3], 2), ([0], 0), ([51], 51), ([2, 1], 2),
    ([1, 1], 1), ([1, "2?secret"], 1), ([True], 1), (list(range(1, 52)), 50),
])
def test_invalid_or_ambiguous_selection_never_falls_back_to_a_different_topic(indices, selected):
    with pytest.raises(ValueError):
        render_lesson("연습 과제", [topic(n) for n in indices], selected)
