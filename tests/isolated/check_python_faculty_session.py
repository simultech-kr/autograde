"""Exercise the single-file instructor observation sheet in offline Chrome.

python -IB tests/isolated/check_python_faculty_session.py HTML NEW_SCREENSHOT_DIRECTORY
"""
from argparse import ArgumentParser
from codecs import BOM_UTF8
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


SCREENS = ((1366, 880, "light"), (320, 720, "dark"), (768, 1024, "light"))
LABELS = {"solo": "직접 성공", "help": "도움 후 성공", "failed": "미완료", "unseen": "미관찰"}
ANSWERS = ("solo", "help", "failed", "solo", "help")
PERSONAL = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w+|\b\d{7,}\b|(?:\+82|0)1\d[- .]?\d{3,4}[- .]?\d{4}"
    r"|학번|성명|이메일|연락처|전화번호|(?:student|user)[ _-]?(?:id|key|name)|e-?mail", re.I)


def check_csv(page, answers):
    """Read Chrome's download. Require one observation per task and no extra records."""
    with page.expect_download() as event:
        page.locator("#export").click()
    download = event.value
    try:
        assert download.failure() is None and download.suggested_filename.lower().endswith(".csv")
        data = download.path().read_bytes()
    finally:
        download.delete()
    assert data.startswith(BOM_UTF8)
    text = data.decode("utf-8-sig")
    assert not PERSONAL.search(text), "Possible personal field or identifier in observation CSV"
    header, *rows = csv.reader(StringIO(text, newline=""), strict=True)
    assert len(rows) == len(answers) == 5 and header and all(len(row) == len(header) for row in rows)
    for row in [header, *rows]:
        for cell in row:
            assert not cell.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))
            assert not cell.startswith(("\t", "\n", "\r"))
    # Locate the status column by its values, independent of header text and column order.
    statuses, = [col for col in zip(*rows) if all(value in LABELS.values() for value in col)]
    assert statuses == tuple(LABELS[value] for value in answers)
    counts = Counter(statuses)
    return {key: counts[label] for key, label in LABELS.items()}


def fit_and_check_storage(page):
    assert page.evaluate("""() => {
        const doc = document.documentElement;
        return Math.max(doc.scrollWidth, document.body.scrollWidth) <= doc.clientWidth &&
          [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth);
    }"""), f"horizontal overflow at {page.viewport_size['width']}px"
    assert not page.context.cookies()
    assert page.evaluate("!localStorage.length && !sessionStorage.length && !document.cookie")


def tab_to(page, target):
    """Traverse real tab stops, including radio groups, without setting focus by script."""
    for _ in range(32):
        if target.evaluate("el => el === document.activeElement"):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"Keyboard could not reach {target}")


def exercise(page, source, dest, width):
    page.goto(source)
    tasks = page.locator("fieldset[data-task]")
    expect(tasks).to_have_count(5)
    for task in tasks.all():
        values = task.locator('input[type="radio"]').evaluate_all("items => items.map(el => el.value)")
        assert sorted(values) == sorted(LABELS)
    unseen = ["unseen"] * 5
    answers = unseen.copy()

    def verify(expected):
        count = len(expected) - expected.count("unseen")
        expect(page.locator("#progress")).to_contain_text(f"{count} / 5")
        export = expect(page.locator("#export"))
        if count:
            export.to_be_enabled()
        else:
            export.to_be_disabled()
        assert tasks.evaluate_all("""items => items.map(task =>
            task.querySelector('input[type="radio"]:checked')?.value)""") == expected
        visible = " ".join(page.locator("body").inner_text().split())
        for value, label in LABELS.items():
            assert f"{label} {expected.count(value)}" in visible
        fit_and_check_storage(page)

    def answer(index, value):
        tasks.nth(index).locator(f'input[type="radio"][value="{value}"]').check()
        answers[index] = value
        verify(answers)

    verify(unseen)
    page.mouse.move(0, 0)
    page.evaluate("document.fonts.ready")
    if width == 1366:
        page.screenshot(path=dest / "hero.png", animations="disabled")
    page.screenshot(path=dest / f"sheet-{width}.png", animations="disabled", full_page=True)
    # Complete a separate keyboard-only round, starting at the top of the page.
    details = tasks.first.locator("details").first
    tab_to(page, details.locator("summary"))
    page.keyboard.press("Space")
    expect(details).to_have_js_property("open", True)
    fit_and_check_storage(page)
    page.keyboard.press("Enter")
    expect(details).to_have_js_property("open", False)
    tab_to(page, tasks.first.locator('input[type="radio"]:checked'))
    page.keyboard.press("ArrowLeft")
    selected = tasks.first.locator('input[type="radio"]:checked').input_value()
    assert selected != "unseen"
    verify([selected, *unseen[1:]])
    page.keyboard.press("ArrowRight")
    verify(unseen)
    page.keyboard.press("ArrowLeft")
    tab_to(page, page.locator("#reset"))
    page.keyboard.press("Enter")
    dialog = page.locator("dialog[open]")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    verify([selected, *unseen[1:]])
    page.reload()
    verify(unseen)

    answer(0, "solo")
    partial = check_csv(page, answers)
    answer(0, "help")
    answer(0, "unseen")
    for i, choice in enumerate(ANSWERS):
        answer(i, choice)
    complete = check_csv(page, answers)
    for button in ("#cancel-reset", "#confirm-reset"):
        page.locator("#reset").click()
        expect(dialog).to_be_visible()
        fit_and_check_storage(page)
        dialog.locator(button).click()
        expect(dialog).to_have_count(0)
        verify(answers if button == "#cancel-reset" else unseen)
    answers = unseen.copy()
    answer(3, "failed")
    page.reload()
    verify(unseen)
    assert len(page.context.pages) == 1
    return {"partial": partial, "complete": complete}


def check(html, dest):
    html = html.resolve(strict=True)
    assert html.is_file() and html.suffix.lower() == ".html"
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    uri = html.as_uri()
    digest = sha256(html.read_bytes()).hexdigest()
    errors, results = [], []
    with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", chromium_sandbox=True, headless=True) as chrome:
        for width, height, theme in SCREENS:
            with chrome.new_context(viewport={"width": width, "height": height}, color_scheme=theme,
                                    locale="ko-KR", offline=True, service_workers="block",
                                    accept_downloads=True) as context:
                context.on("request", lambda r: errors.append("unexpected request") if
                           r.url != uri and not r.url.startswith(("blob:null/", "data:")) else None)
                context.on("weberror", lambda _: errors.append("uncaught script error"))
                context.on("console", lambda m: errors.append("console error") if m.type == "error" else None)
                context.on("page", lambda p: p.on("websocket", lambda _: errors.append("WebSocket")))
                results.append(exercise(context.new_page(), uri, dest, width))
            assert not errors, errors
        assert all(result == results[0] for result in results)
        assert sha256(html.read_bytes()).hexdigest() == digest
        return dict(chrome=chrome.version, sha256=digest, offline=True, viewports=SCREENS,
                    external_requests=0, cookies=0, storage_keys=0, overflow=False,
                    csv_files_checked=len(SCREENS) * 2, status_counts=results[0],
                    keyboard=["Tab", "Space", "Enter", "ArrowLeft", "ArrowRight", "Escape"],
                    reset_cancelled=True, reset_confirmed=True, reload_cleared=True,
                    screenshots=sorted(p.name for p in dest.glob("*.png")))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("html", type=Path)
    parser.add_argument("screenshots", type=Path)
    if not __debug__:
        parser.error("Run without Python optimization.")
    args = parser.parse_args()
    print(json.dumps(check(args.html, args.screenshots), sort_keys=True))
