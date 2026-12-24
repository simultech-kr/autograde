"""Exercise the single-file Python lab offline and without adjacent files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


# Pin the edits and expected outputs here, independently of the page generator.
LESSONS = (
    ("가장 긴 연속 수신 기록", "            current += 1\n",
     "            current += 1\n        else:\n            current = 0\n", "3", "2"),
    ("녹음실 예약 판정", "if people >= seats:", "if people > seats:", "FULL", "OK"),
    ("셔틀 정류장 기록 정리", "if stop in result:", "if result and stop == result[-1]:", "4 9", "4 9 4"),
    ("사진전 관객 투표 집계", "max(scores.get(code, 0), points)", "scores.get(code, 0) + points", "A 4", "C 5"),
)
VIEWPORTS = ((320, 700, "dark"), (390, 844, "light"), (820, 1024, "dark"),
             (1280, 800, "dark"), (1366, 768, "light"))


def layout(page, screenshots, stage):
    for width, height, theme in VIEWPORTS:
        page.set_viewport_size(dict(width=width, height=height))
        page.emulate_media(color_scheme=theme)
        overflow = page.evaluate("""() => {
            const parts = 'html, header, #lessons, .panels, section, .toolbar, .actions, #cases';
            return [...document.querySelectorAll(parts)]
                .filter(e => e.scrollWidth > e.clientWidth + 1)
                .map(e => [e.id || e.className || e.tagName, e.scrollWidth, e.clientWidth]);
        }""")
        assert not overflow, (stage, width, overflow)
        if screenshots:
            path = screenshots / f"signal-{stage}-{width}-{theme}.png"
            # Do not inject a style to hide the caret.
            path.write_bytes(page.screenshot(full_page=True, caret="initial"))


def select(page, index):
    button = page.locator("#lessons button").nth(index)
    button.click()
    expect(button).to_have_attribute("aria-current", "true")
    expect(page.locator("#title")).to_have_text(LESSONS[index][0])


def execute(page, expected_count, *, shortcut=False):
    run = page.locator("#run")
    expect(page.locator("#count")).to_have_text("")
    if shortcut:
        page.locator("#source").press("Control+Enter")
    else:
        run.click()
    expect(run).to_be_enabled(timeout=30_000)
    expect(page.locator("#count")).to_have_text(expected_count)
    expect(page.locator("#history")).to_be_enabled()


def trace(page, corrected, screenshots):
    page.locator("#trace").click()
    rows = page.locator("#body tbody tr")
    expect(rows).to_have_count(4)
    observed = rows.evaluate_all("rows => rows.map(row => [...row.cells].map(cell => cell.textContent))")
    if corrected:
        assert observed[2:] == [["3초", "20", "2 → 0", "2"], ["4초", "99", "3 → 1", "3 → 2"]]
        expect(rows.nth(2)).to_have_attribute("data-tone", "ok")
    else:
        assert observed[2:] == [["3초", "20", "2", "2"], ["4초", "99", "3", "3"]]
        expect(rows.nth(2)).to_have_attribute("data-tone", "warn")
    expect(page.locator("#body")).to_contain_text("3초")
    if screenshots:
        page.screenshot(path=screenshots / ("comparison.png" if corrected else "diagnosis.png"),
                        caret="initial")
    page.keyboard.press("Escape")


def download_and_restore(page, code, original):
    source = page.locator("#source")
    page.locator("#export").click()
    expect(page.locator("#body")).to_contain_text("공용 PC")
    with page.expect_download() as saved:
        page.locator("#modal .solid").click()
    assert saved.value.suggested_filename == "main.py"
    assert saved.value.path().read_bytes() == code.encode("utf-8")
    saved.value.delete()
    page.locator("#history").click()
    page.locator("#body button").nth(1).click()
    expect(page.locator("#body pre")).to_have_text(original)
    page.locator("#modal .solid").click()
    expect(source).to_have_value(original)
    expect(page.locator("#actual")).to_have_text("—")
    expect(page.locator("#trace")).to_be_hidden()
    execute(page, "2 / 3 통과")
    expect(page.locator("#status")).to_contain_text("이전 최고 3 / 3")
    page.locator("#replace").click()
    page.locator("#body button").nth(1).click()
    assert "return -1" in source.input_value()
    expect(page.locator("#count")).to_have_text("")


def exercise(page, screenshots):
    expect(page.locator("#lessons button")).to_have_count(len(LESSONS))
    source = page.locator("#source")
    original, corrected = [], []
    for index, (title, before, after, wrong, right) in enumerate(LESSONS):
        select(page, index)
        expect(page.locator("#history")).to_be_disabled()
        code = source.input_value()
        assert code.count(before) == 1, title
        original.append(code)
        corrected.append(code.replace(before, after))
        execute(page, "2 / 3 통과")
        expect(page.locator("#cases button")).to_have_count(3)
        expect(page.locator("#cases button").first).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#expected")).to_have_text(right)
        expect(page.locator("#actual")).to_have_text(wrong)
        if index == 0:
            expect(page.locator("#given")).to_have_text("4 75 80 20 99")
            page.locator("#cases button").nth(1).click()
            expect(page.locator("#given")).to_have_text("5 75 70 99 62 35")
            expect(page.locator("#expected")).to_have_text("3")
            expect(page.locator("#actual")).to_have_text("3")
            page.locator("#cases button").first.click()
            expect(page.locator("#expected")).to_have_text(right)
            expect(page.locator("#actual")).to_have_text(wrong)
            layout(page, screenshots, "before")
            trace(page, False, screenshots)
            end = code.index(before) + len(before) - 1
            source.focus()
            source.evaluate("(e,i) => e.setSelectionRange(i,i)", end)
            source.press("Enter")
            source.press("Backspace")
            source.press_sequentially("else:")
            source.press("Enter")
            source.press_sequentially("current = 0")
            expect(source).to_have_value(corrected[index])
            expect(page.locator("#trace")).to_be_hidden()
        else:
            source.fill(corrected[index])
        # fill() leaves the cursor at EOF. Keep the actual edit in view for projection.
        cursor = code.index(before) + len(after)
        source.evaluate("(field, pos) => {field.setSelectionRange(pos, pos); field.scrollTop = 0}", cursor)
        execute(page, "3 / 3 통과", shortcut=index == 0)
        expect(page.locator("#status")).to_contain_text("이전 최고 2 / 3")
        expect(page.locator("#actual")).to_have_text(right)
        if index == 0:
            layout(page, screenshots, "after")
            trace(page, True, screenshots)

    # Switching assignments restores both the edited answer and its previous result.
    for index, code in enumerate(corrected):
        select(page, index)
        expect(source).to_have_value(code)
        expect(page.locator("#count")).to_have_text("3 / 3 통과")
        expect(page.locator("#status")).to_contain_text("이전 최고 2 / 3")
        expect(page.locator("#actual")).to_have_text(LESSONS[index][-1])
        expect(page.locator("#history")).to_be_enabled()

    select(page, 0)
    download_and_restore(page, corrected[0], original[0])
    source.fill("value = 1\nif value\n    print(value)\n")
    execute(page, "0 / 3 통과", shortcut=True)
    expect(page.locator("#error")).to_contain_text("SyntaxError")
    page.locator("#jump").click()
    expect(source).to_be_focused()
    assert source.evaluate("e => e.value.slice(0, e.selectionStart).split('\\n').length") == 2

    source.fill("while True:\n    pass\n")
    page.locator("#run").click()
    expect(page.locator("#run")).to_be_disabled()
    page.locator("#stop").click()
    expect(page.locator("#run")).to_be_enabled()
    expect(page.locator("#stop")).to_be_hidden()
    expect(source).to_be_editable()
    expect(page.locator("#count")).to_have_text("")

    page.locator("#clear").click()
    page.locator("#modal .solid").click()
    expect(page.locator("#modal")).to_be_hidden()
    for index, code in enumerate(original):
        select(page, index)
        expect(source).to_have_value(code)
        expect(page.locator("#history")).to_be_disabled()
        expect(page.locator("#count")).to_have_text("")
        expect(page.locator("#issue")).to_be_hidden()


def run(path: Path, screenshots: Path | None = None, engine: str = "chrome") -> dict:
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    data = path.read_bytes()
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    with TemporaryDirectory() as scratch, sync_playwright() as pw:
        single = Path(scratch).resolve() / "Python 실습실.html"
        single.write_bytes(data)
        url = single.as_uri()
        browser = (pw.chromium.launch(channel="chrome", headless=True) if engine == "chrome" else
                   getattr(pw, engine).launch(headless=True))
        with browser.new_context(offline=True, locale="ko-KR", service_workers="block",
                                 viewport={"width": 1366, "height": 768}) as context:
            context.set_default_timeout(8_000)
            context.on("request", lambda req: errors.append("unexpected request: " + req.url[:120])
                       if req.url != url and not req.url.startswith(("blob:", "data:")) else None)
            context.on("weberror", lambda error: errors.append(str(error.error)[:300]))
            context.on("console", lambda msg: errors.append(msg.text[:300]) if msg.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: errors.append("websocket"))
            page.goto(url)
            assert not page.evaluate("navigator.onLine")
            try:
                exercise(page, screenshots)
            except Exception:
                if errors:
                    raise AssertionError(errors)
                raise
            assert page.url == url and len(context.pages) == 1
        browser.close()
        assert not errors, errors
        return dict(ok=True, sha256=hashlib.sha256(data).hexdigest(), engine=engine, version=browser.version,
                    offline=True, lessons=len(LESSONS), widths=[width for width, _, _ in VIEWPORTS],
                    syntax_jump=True, shortcut=True, stopped=True, cleared=True,
                    typed_edit=True, saved_code=True, restored=True, iteration_trace=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--engine", choices=("chrome", "webkit", "firefox"), default="chrome")
    options = parser.parse_args()
    if options.engine == "webkit" and options.screenshots:
        parser.error("WebKit screenshots inject an inline style rejected by the lab CSP. "
                     "Run WebKit without --screenshots and capture the same views with Chrome.")
    print(json.dumps(run(options.page, options.screenshots, options.engine)))
