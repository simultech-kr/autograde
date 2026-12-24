"""Check the instructor-only Python rehearsal offline in a fresh Chrome profile.

PYTHONPATH=src python3.12 -B tests/isolated/check_faculty_preview.py PREVIEW.html \
    --template Autograde-Python-Lab.zip --screens NEW_DIRECTORY
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from autograde import python_semester


SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester"
FIRST = "02-signal"
CASES = "#results details[data-case]"
PROFILES = (("desktop", 1280, "light"), ("mobile", 390, "dark"))


def stage(html, template, folder):
    """Open only the reviewed bytes, irrespective of subsequent changes to the supplied file."""
    expected = runpy.run_path(str(SOURCE / "build_preview.py"))["render"](template)
    if html.is_symlink() or not html.is_file() or html.stat().st_size != len(expected):
        raise ValueError("Unexpected Python instructor preview file")
    with html.open("rb") as original:
        if original.read(len(expected) + 1) != expected:
            raise ValueError("Instructor preview differs from the local rehearsal build")
    local = folder / "preview.html"
    local.write_bytes(expected)
    return local.as_uri(), sha256(expected).hexdigest()


def fits(page, name, *, screens=None, label=None):
    for profile, width, scheme in PROFILES:
        page.set_viewport_size(dict(width=width, height=860))
        page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, profile)
        if screens:
            page.screenshot(path=screens / f"{profile}-{label}.png", full_page=True, animations="disabled")
    page.set_viewport_size(dict(width=1280, height=860))
    page.emulate_media(color_scheme="light")


def score(page, points, previous):
    get = page.locator
    get("#run").click()
    expect(get("#score")).to_have_attribute("data-score", str(points), timeout=25_000)
    expect(get("#best")).to_have_attribute("data-best", str(previous))
    expect(get("#run")).to_be_enabled()
    expect(get(CASES)).to_have_count(5)
    expect(get("#stop")).to_be_hidden()


def examples(page, screens):
    get = page.locator
    names = tuple(python_semester.STEPS)
    assert len(names) == 10
    options = get("#lesson option").evaluate_all("items => items.map(item => item.value)")
    assert sorted(options) == sorted(names)
    expect(get("#lesson")).to_have_value(FIRST)
    expect(get("header")).to_contain_text("교수자 전용")
    expect(get("#trial")).to_contain_text("모의 채점")
    completed = {}
    for name in (FIRST, *(key for key in names if key != FIRST)):
        material = python_semester.lesson(name)
        if name != FIRST:
            get("#lesson").select_option(name)
        expect(get("#title")).to_contain_text(material["README.md"].splitlines()[0].removeprefix("# "))
        expect(get("#code")).to_have_value(material["negative.py"])
        if not get("#task").evaluate("node => node.open"):
            get("#task summary").click()
        expect(get("#task article")).to_be_visible()
        fits(page, name)
        get("#task summary").click()
        expected = material["tests.json"]["negative_score"]
        score(page, expected, "")
        feedback = " ".join(get("#results").text_content().split())
        checks = material["tests.json"]["tests"]
        hints = [c for c in checks if " ".join(c["hint"].split()) in feedback]
        assert hints and any(not case["public"] for case in hints), name
        if name == FIRST:
            assert checks[3] in hints
        capture = screens if name == FIRST else None
        fits(page, name, screens=capture, label="first")
        get("#solution").click()
        expect(get("#code")).to_have_value(material["solution.py"])
        score(page, 100, expected)
        change = get("#results .change")
        expect(change).to_contain_text(f"직전 대비 +{100 - expected}점")
        expect(change).to_contain_text(f"새로 통과 {(100 - expected) // 20}개")
        if name == FIRST:
            expect(change.locator(".added")).to_be_visible()
            expect(change.locator(".added")).to_contain_text("current = 0")
        fits(page, name, screens=capture, label="corrected")
        completed[name] = dict(first=expected, revised=100, previous_best=expected)
    return completed


def recovery(page):
    get = page.locator
    material = python_semester.lesson(FIRST)
    get("#lesson").select_option(FIRST)
    expect(get("#code")).to_have_value(material["solution.py"])
    # Changing code between runs must exercise the interpreter, not return fixture scores.
    draft = 'print("edited draft")\n'
    get("#code").fill(draft)
    assert not get("#score").get_attribute("data-score")
    expect(get("#best")).to_have_attribute("data-best", "100")
    get("#lesson").select_option("01-studio")
    expect(get("#code")).to_have_value(python_semester.lesson("01-studio")["solution.py"])
    get("#lesson").select_option(FIRST)
    expect(get("#code")).to_have_value(draft)
    score(page, 0, 100)
    expect(get("#results .change")).to_contain_text("다시 확인 5개")
    get("#starter").click()
    expect(get("#code")).to_have_value(material["starter.py"])
    get("#negative").click()
    expect(get("#code")).to_have_value(material["negative.py"])
    get("#code").fill("while True:\n    pass\n")
    get("#run").click()
    expect(get("#run")).to_be_disabled()
    get("#stop").click()
    expect(get("#run")).to_be_enabled()
    get("#code").fill("if :\n    pass\n")
    get("#run").click()
    expect(get("body")).to_contain_text(re.compile("SyntaxError|구문 오류|문법 오류"), timeout=25_000)
    expect(get("#run")).to_be_enabled()
    get("#solution").click()
    score(page, 100, 100)
    get("#clear-all").click()
    for name in python_semester.STEPS:
        get("#lesson").select_option(name)
        expect(get("#code")).to_have_value(python_semester.lesson(name)["negative.py"])
        assert not get("#score").get_attribute("data-score"), name
        assert not get("#best").get_attribute("data-best"), name
    get("#lesson").select_option(FIRST)
    score(page, material["tests.json"]["negative_score"], "")
    # The footer promises that even edited source goes away on reload.
    get("#code").fill(draft)
    page.reload()
    expect(get("#lesson")).to_have_value(FIRST)
    expect(get("#code")).to_have_value(material["negative.py"])
    assert not get("#score").get_attribute("data-score")
    assert not get("#best").get_attribute("data-best")


def run(html, template, screens):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="ag-faculty-") as temp:
        url, fingerprint = stage(html, template, Path(temp).resolve())
        screens.mkdir(mode=0o700)
        errors = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                with browser.new_context(offline=True, accept_downloads=False, service_workers="block",
                                         locale="ko-KR", reduced_motion="reduce") as context:
                    context.set_default_timeout(8_000)
                    context.on("weberror", lambda _: errors.append("uncaught browser error"))
                    context.on("request", lambda req: errors.append("unexpected request")
                               if req.url.partition("#")[0] != url and not req.url.startswith(("blob:", "data:")) else None)
                    page = context.new_page()
                    page.on("websocket", lambda _: errors.append("unexpected WebSocket"))
                    page.on("dialog", lambda dialog: dialog.accept())
                    # A click on a link to a large self-contained file can resolve before
                    # its final inline script is parsed. Never lose the first Run action.
                    page.goto(url, wait_until="commit")
                    score(page, 60, "")
                    get_first = page.locator("#clear-all")
                    get_first.click()
                    page.goto(url)
                    lessons = examples(page, screens)
                    recovery(page)
                    assert page.url == url and len(context.pages) == 1
                    assert not page.evaluate("navigator.onLine")
                    for fragment, expected in (("10-summary", "10-summary"), ("bad%3Ctag%3E", FIRST)):
                        page.goto("about:blank")
                        page.goto(url + "#" + fragment)
                        expect(page.locator("#lesson")).to_have_value(expected)
                        expect(page.locator("#code")).to_have_value(python_semester.lesson(expected)["negative.py"])
                        if fragment != expected:
                            expect(page.get_by_text("이 링크의 실습을 찾지 못해", exact=False)).to_be_visible()
                        page.locator("#lesson").select_option("03-route")
                        page.locator("#clear-all").click()
                        expect(page.locator("#lesson")).to_have_value(expected)
                assert not errors, errors
                return dict(ok=True, chrome=browser.version, sha256=fingerprint, offline=True,
                            unexpected_requests=0, profiles=[dict(width=w, scheme=s) for _, w, s in PROFILES],
                            lessons=lessons, linked_entry=True, unknown_lesson_notice=True,
                            draft_preserved=True, stop_retry=True, syntax_retry=True,
                            first_click=True, clear_all=True, reload_cleared=True, synthetic=True, official_grades=False)
            finally:
                browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("html_path", type=Path)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    if os.path.lexists(args.screens):
        parser.error("Use a new directory for screenshots")
    print(json.dumps(run(args.html_path, args.template, args.screens), ensure_ascii=False))
