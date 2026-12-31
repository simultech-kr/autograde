"""Offline, synthetic Chrome check. Run with Python 3.12 -IB from any directory."""
from codecs import BOM_UTF8
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from autograde.semester_results import semester_csv


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
GUIDE = ROOT / "docs/guide/class-scores.html"
SLOTS = ("first", "latest", "best")
WIDTHS = (360, 1366)
THEMES = ("light", "dark")


def scores(count, slot, fault=None):
    rows = []
    for i in range(count):
        value = {"first": (60, 100), "latest": (100, 60), "best": (100, 100)}[slot][i % 2]
        if i == 0:
            value = {"wrong": 160 - value, "blank": None, "invalid": "60점"}.get(fault, value)
        rows.append(dict(student_key=str(998000 + i), name='합성, "학생"' if i % 2 else "",
                         cells=[dict(score=value)], total=value))
    if fault == "unknown":
        rows[0]["student_key"] = "997999"
    elif fault == "duplicate":
        rows[0]["student_key"] = rows[2]["student_key"]
    elif fault == "missing":
        rows.pop()
    elif fault == "total":
        rows[0]["total"] = 160 - rows[0]["total"]
    # The export order must not decide which seat owns a score.
    if slot == "latest":
        rows.reverse()
    title = "다른 실습" if fault == "title" else "실습 수업"
    raw = semester_csv(dict(assignments=[dict(title=title)], students=rows))
    assert raw.startswith(BOM_UTF8)
    return raw


def select(page, count, slot, fault=None):
    page.locator("#" + slot).set_input_files(dict(
        name=slot + ".csv", mimeType="text/csv", buffer=scores(count, slot, fault)))


def state(page, expected):
    expect(page.locator("#verdict")).to_have_attribute("data-state", expected)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Horizontal page overflow"


def reset(page):
    page.locator("#reset").click()
    state(page, "waiting")
    for slot in SLOTS:
        assert page.locator("#" + slot).evaluate("el => el.type === 'file' && !el.files.length")
    expect(page.locator("#issues")).not_to_contain_text("1번")


def roster(page, count):
    with page.expect_download() as event:
        page.locator("#roster").click()
    file = event.value
    try:
        assert not file.failure() and file.suggested_filename.lower().endswith(".csv")
        lines = file.path().read_text(encoding="utf-8-sig").splitlines()
        assert lines == ["student_key", *(str(998000 + i) for i in range(count))]
    finally:
        file.delete()


def rejection(page, count, slot, fault):
    # Capture the event synchronously. Waiting for async file reads alone would
    # miss a stale green result left on screen after changing a selection.
    page.evaluate("""() => {
        window.selectionState = null;
        window.addEventListener('change', () => {
            window.selectionState = document.querySelector('#verdict').dataset.state;
        }, {once: true});
    }""")
    select(page, count, slot, fault)
    assert page.evaluate("window.selectionState") in ("waiting", "fail"), "Stale pass during file change"
    state(page, "fail")
    if fault == "wrong":
        issues = page.locator("#issues")
        expect(issues).to_contain_text("1번")
        expect(issues).to_be_visible()
        page.emulate_media(media="print")
        expect(issues).to_be_hidden()
        expect(page.locator("#verdict")).to_be_visible()
        page.emulate_media(media="screen")
    select(page, count, slot)
    state(page, "pass")
    expect(page.locator("#issues")).not_to_contain_text("1번")


def invalid_inputs(page, count):
    raw = scores(count, "first")
    malformed = [b"", b"\xff", raw + b'"unterminated', raw + b"\x00", b"x" * 65537,
                 raw.replace(b",60,60", b",60,60,", 1)]
    for data in malformed:
        assert data != raw
        page.locator("#first").set_input_files(dict(name="first.csv", mimeType="text/csv", buffer=data))
        state(page, "fail")
        select(page, count, "first")
        state(page, "pass")

    # A late completion must not resurrect an earlier, correct comparison.
    page.evaluate("""() => {
        const saved = File.prototype.arrayBuffer;
        File.prototype.arrayBuffer = function () {
            File.prototype.arrayBuffer = saved;
            const delayed = new Promise(resolve => {
                window.releaseRead = () => resolve(saved.call(this));
            });
            window.waitRead = delayed;
            return delayed;
        };
    }""")
    select(page, count, "first")
    state(page, "waiting")
    select(page, count, "first", "wrong")
    state(page, "fail")
    page.evaluate("async () => { window.releaseRead(); await window.waitRead; }")
    state(page, "fail")
    select(page, count, "first")
    state(page, "pass")
    return len(malformed)


def check_view(page, width, theme, count):
    page.set_viewport_size(dict(width=width, height=860))
    page.emulate_media(media="screen", color_scheme=theme)
    page.goto(GUIDE.as_uri())
    chooser = page.locator("select#count")
    expect(chooser).to_have_value("40")
    state(page, "waiting")
    if count != 40:
        chooser.select_option(str(count))
    roster(page, count)
    for slot in SLOTS:
        select(page, count, slot)
        state(page, "pass" if slot == "best" else "waiting")
    cases = [("first", "wrong")]
    if width == 1366 and theme == "dark":
        cases.extend([("latest", "wrong"), ("best", "wrong"), ("first", "unknown"),
                      ("latest", "blank"), ("first", "invalid"), ("best", "duplicate"),
                      ("first", "missing"), ("latest", "title"), ("best", "total")])
    for slot, fault in cases:
        rejection(page, count, slot, fault)
    extra = invalid_inputs(page, count) if width == 1366 and theme == "dark" else 0
    assert page.evaluate("!localStorage.length && !sessionStorage.length")
    assert not page.evaluate("indexedDB.databases()")
    assert not page.context.cookies()
    if count == 40:
        # Reset from a fully populated comparison, before a count change could
        # clear the file inputs for us.
        reset(page)
        for slot in SLOTS:
            select(page, count, slot)
        state(page, "pass")
    chooser.select_option("20" if count != 20 else "60")
    expect(page.locator("#verdict")).not_to_have_attribute("data-state", "pass")
    return len(cases) + extra


def run():
    if not __debug__ or not os.access(CHROME, os.X_OK):
        raise RuntimeError("Use Python with assertions enabled and Google Chrome installed")
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(executable_path=CHROME, chromium_sandbox=True) as browser:
        with browser.new_context(offline=True, locale="ko-KR", service_workers="block", accept_downloads=True) as ctx:
            ctx.set_default_timeout(5000)
            ctx.on("request", lambda r: errors.append("external") if r.url != GUIDE.as_uri()
                   and not r.url.startswith(("blob:", "data:")) else None)
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            page = ctx.new_page()
            page.on("websocket", lambda _: errors.append("websocket"))
            views = [(360, "light", 40), (360, "dark", 60), (1366, "light", 20), (1366, "dark", 40)]
            rejected = sum(check_view(page, *view) for view in views)
            assert ctx.pages == [page] and not ctx.cookies()
        assert not errors, errors[:3]
        print(json.dumps(dict(passed=True, synthetic=True, offline=True, chrome=browser.version,
                              widths=WIDTHS, themes=THEMES, counts=[20, 40, 60], views=len(views),
                              rejected=rejected, external_requests=0, print_hides_issues=True, stale_read_ignored=True,
                              production_approved=False), sort_keys=True))


if __name__ == "__main__":
    run()
