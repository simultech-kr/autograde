"""Separate the three pre-submission examples from the five teaching projections."""
from base64 import b64encode
from hashlib import sha256
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
import re
import runpy
import subprocess
import sys

import pytest

from autograde.assignment_admin import practice_examples
from autograde.instructor_case_insights import lesson_topics
from autograde.instructor_teaching import render_lesson, render_practice as practice_page, render_python_precheck
from autograde.python_workshop import build_workshop


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/build_python_lesson.py"
builder = runpy.run_path(str(SCRIPT))
render = builder["render"]
render_practice = builder["render_practice"]


class Page(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.elements = []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))

    def find(self, tag):
        return [attrs for name, attrs in self.elements if name == tag]


def test_offline_switcher_uses_only_the_public_server_articles():
    document = build_workshop()["document"]
    page = render().decode()
    parsed = Page(page)
    assert page.startswith("<!doctype html>") and parsed.find("html") == [{"lang": "ko"}]
    assert "수업 예시" in page.split("<main", 1)[1] and escape(document["title"]) in page
    buttons = parsed.find("button")
    assert [b["data-topic"] for b in buttons] == list("12345")
    assert [b["data-topic"] for b in buttons if b["aria-pressed"] == "true"] == ["3"]
    assert all(b["aria-controls"] == "lesson-stage" and b["type"] == "button" for b in buttons)
    assert [t["data-panel"] for t in parsed.find("template")] == list("1245")
    assert all("open" not in d for d in parsed.find("details"))
    articles = re.findall(r"<article .*?</article>", page, re.S)
    for n, body in zip((3, 1, 2, 4, 5), articles, strict=True):
        live = render_lesson(document["title"], lesson_topics(document, n), n)
        assert body == re.search(r"<article .*?</article>", live, re.S)[0]
        test = document["tests"][n-1]
        assert escape(test["evaluation"]) in body and escape(test["hint"]) in body
        assert escape(test["title"]) not in page
        assert 'data-testid="lesson-hint"' in body
        if n <= 3:
            assert test["public"] and test["practice"]
            assert re.findall("<code>(.*?)</code>", body, re.S) == [test["input"], test["output"]]
            assert 'data-testid="lesson-input"' in body and 'data-testid="lesson-output"' in body
        else:
            assert "<code>" not in body and "예상 출력" not in body and "연습 입력" not in body


def test_before_submission_uses_the_three_ide_examples_in_order_and_starts_closed():
    document = build_workshop()["document"]
    examples = practice_examples(document)
    page = render_practice().decode()
    parsed = Page(page)
    assert all(text in page for text in ("제출 전 연습", escape(document["title"]), "처음 30분은 무료",
                                         "10분 단위로 올림", "500원", "최대 요금은 3,000원"))
    assert all(text not in page for text in ("평가 요소", "힌트", "lesson-hint", "비공개", "main.py"))
    buttons = parsed.find("button")
    assert [b["aria-label"] for b in buttons] == ["연습 예제 1", "연습 예제 2", "연습 예제 3"]
    assert [b["data-topic"] for b in buttons if b["aria-pressed"] == "true"] == ["1"]
    assert [t["data-panel"] for t in parsed.find("template")] == ["2", "3"]
    assert parsed.find("details") == [{"data-testid": "lesson-output"}] * 3
    articles = re.findall(r"<article .*?</article>", page, re.S)
    for n, (example, body) in enumerate(zip(examples, articles, strict=True), 1):
        live = practice_page(document["title"], examples, n)
        assert body == re.search(r"<article .*?</article>", live, re.S)[0]
        assert re.findall("<code>(.*?)</code>", body, re.S) == [example["input"], example["output"]]
    # Keep keyboard navigation, initial selection and disclosure reset identical.
    assert re.findall(r"<script>(.*?)</script>", page, re.S) == [builder["SCRIPT"]]


def test_practice_ignores_instructor_only_material_even_inside_templates(monkeypatch):
    expected = render_practice()
    workshop = build_workshop()
    workshop.update(grading=b"grade code", starter=b"starter code")
    document = workshop["document"]
    document["description"] = "instructor-only text"
    for test in document["tests"]:
        test.update(evaluation="graded evaluation", hint="graded hint")
        if not test.get("practice"):
            test.update(title="hidden name", input="private input", output="private output")
    monkeypatch.setitem(render_practice.__globals__, "build_workshop", lambda: workshop)
    assert render_practice() == expected


@pytest.mark.parametrize("change", [
    lambda cases: cases[0].update(public=False),
    lambda cases: cases[1].update(practice=False),
    lambda cases: cases[3].update(public=True, practice=True),
    lambda cases: cases.reverse(),
])
def test_practice_never_falls_back_to_nonapproved_cases(monkeypatch, change):
    workshop = build_workshop()
    change(workshop["document"]["tests"])
    monkeypatch.setitem(render_practice.__globals__, "build_workshop", lambda: workshop)
    with pytest.raises(ValueError):
        render_practice()


def test_ignores_all_non_projected_material_including_the_inert_templates(monkeypatch):
    expected = render()
    workshop = build_workshop()
    workshop.update(grading=b"private grading archive", starter=b"other starter")
    document = workshop["document"]
    document["description"] = "unrelated instructions"
    for test in document["tests"]:
        test["title"] = "internal case name"
        if not test.get("practice"):
            test.update(input="restricted input", output="restricted output")
    monkeypatch.setitem(render.__globals__, "build_workshop", lambda: workshop)
    assert render() == expected


@pytest.mark.parametrize("change", [
    lambda cases: cases[3].update(public=True, practice=True),
    lambda cases: cases[0].update(public=False),
    lambda cases: cases.pop(),
    lambda cases: cases.append(cases[-1]),
])
def test_unreviewed_practice_set_requires_review(monkeypatch, change):
    workshop = build_workshop()
    change(workshop["document"]["tests"])
    monkeypatch.setitem(render.__globals__, "build_workshop", lambda: workshop)
    with pytest.raises(ValueError):
        render()


@pytest.mark.parametrize("handout", [render, render_practice])
def test_text_is_escaped_and_only_the_fixed_script_is_authorized(monkeypatch, handout):
    workshop = build_workshop()
    payload = '</template><script>alert(1)</script><img src="private.invalid">'
    workshop["document"]["tests"][0].update(hint=payload, evaluation=payload, input=payload)
    workshop["document"]["tests"][2].update(title=payload, output=payload)
    monkeypatch.setitem(handout.__globals__, "build_workshop", lambda: workshop)
    page = handout().decode()
    assert escape(payload) in page and payload not in page
    parsed = Page(page)
    assert not any(parsed.find(tag) for tag in ("a", "link", "base", "img", "form", "iframe", "object", "embed"))
    assert not any("href" in attrs or "src" in attrs or any(k.startswith("on") for k in attrs)
                   for _, attrs in parsed.elements)
    assert parsed.find("script") == [{}]
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    digest = b64encode(sha256(script.encode()).digest()).decode("ascii")
    policy, = [m["content"] for m in parsed.find("meta") if m.get("http-equiv") == "Content-Security-Policy"]
    assert "default-src 'none'" in policy and f"script-src 'sha256-{digest}'" in policy
    assert "script-src 'unsafe-inline'" not in policy
    for forbidden in ("innerHTML", "fetch(", "XMLHttpRequest", "location.", "localStorage", "document.cookie"):
        assert forbidden not in script
    assert "url(" not in page and "@import" not in page


def test_precheck_is_the_same_static_board_and_contains_checked_python_pairs():
    source = builder["render_precheck"]().decode()
    assert source == render_python_precheck()
    page = Page(source)
    assert not any(page.find(name) for name in ("script", "a", "form", "iframe", "img", "link", "object"))
    assert all("open" not in details for details in page.find("details"))
    assert [item["type"] for item in page.find("input")] == ["radio"] * 4
    pairs = [unescape(code) for code in re.findall(r"<code>(.*?)</code>", source, re.S)]
    assert len(pairs) == 8
    for bad, fixed in zip(pairs[:6:2], pairs[1:6:2], strict=True):
        with pytest.raises(SyntaxError):
            compile(bad, "example.py", "exec")
        compile(fixed, "example.py", "exec")
    assert pairs[-2].endswith("main.py.txt") and pairs[-1].endswith("main.py")


@pytest.mark.parametrize(("options", "handout", "pin"), [
    (["--precheck"], builder["render_precheck"], "37891153a7865273acd60f096bd8424416fa4c100bbe37f61cb556bd72042e9b"),
    ([], render, "bfe1c32278960b3a532ca9be97992ce48802ab1966c04d6b356195c454bc798f"),
    (["--practice"], render_practice, "d71ea6c8e9638f0336d8dbda841b5a9912a1f7bbeec4a2988433b7bf13354bbc"),
])
def test_cli_creates_only_one_reproducible_file_and_never_replaces_it(tmp_path, options, handout, pin):
    output = tmp_path / "교수자 자료" / "수업 예시.html"
    command = [sys.executable, "-IB", SCRIPT, *options, "--output", output]
    receipt = subprocess.run(command, capture_output=True, cwd=tmp_path, check=True, timeout=20)
    contents = output.read_bytes()
    assert contents == handout() and receipt.stdout.decode().strip() == sha256(contents).hexdigest() == pin
    assert not receipt.stderr and list(output.parent.iterdir()) == [output]
    output.write_bytes(b"previous")
    refused = subprocess.run(command, capture_output=True, cwd=tmp_path, timeout=20)
    assert refused.returncode and not refused.stdout and output.read_bytes() == b"previous"
