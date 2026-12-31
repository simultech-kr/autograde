"""Check student edits in Chrome using only reviewed offline teaching files.

python3.12 -B tests/isolated/check_python_offline_edits.py \
    --student <check_studio_case_isolation output>/student/Autograde-Python-Lab.zip \
    --delivery <build_python_first_class output> --evidence NEW_DIRECTORY
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from check_python_first_lab import (
    COMBINED_SHELL, FIXTURES, LESSONS, PAGE, TOPICS, checked_html, offline, public_lesson, verify_page,
)

DECIMAL = "75ef3a22956715cfe16fb3bd998c21cb52dc078ccd7259d9f31ff234bf031498"


def pages(student, delivery):
    assert student.is_file() and student.stat().st_size < 8 << 20
    data = student.read_bytes()
    assert sha256(data).hexdigest() == DECIMAL
    with ZipFile(BytesIO(data)) as archive:
        yield "studio", archive.read(PAGE)
    course = delivery / "student" / "Autograde-01-functions.zip"
    assert course.is_file() and course.stat().st_size < 8 << 20
    yield "course", checked_html(course.read_bytes(), public_lesson(FIXTURES / "01-functions"))
    combined = delivery / "student" / "Autograde-Cafe.html"
    assert combined.is_file() and combined.stat().st_size < 24 << 20
    html = combined.read_bytes()
    lessons = [public_lesson(FIXTURES / name) | dict(id=name, topic=topic)
               for name, topic in zip(LESSONS, TOPICS, strict=True)]
    verify_page(html, lessons, COMBINED_SHELL)
    yield "cafe", html


def protect_edits(page, cafe):
    code = page.locator("#source")
    tabs = page.locator("#lessons button")
    starter = code.input_value()
    code.click()
    code.select_text()
    page.keyboard.insert_text("#" + "a" * 24_000 + "\nprint('required line')")
    expect(code).to_have_value(starter)
    expect(page.locator("#status")).to_contain_text("24,000자")
    # Exercise native paste event handling without touching the machine clipboard.
    assert code.evaluate("""box => {
      const clip = new DataTransfer();
      clip.setData('text/plain','a'.repeat(24001));
      return !box.dispatchEvent(new ClipboardEvent('paste',{bubbles:true,cancelable:true,clipboardData:clip}));
    }""")
    code.select_text()
    page.keyboard.insert_text("a" * 24_000)
    assert len(code.input_value()) == 24_000
    page.locator("#custom").click()
    text = page.locator("#body textarea")
    sample = text.input_value()
    text.select_text()
    page.keyboard.insert_text("b" * 24_001)
    expect(text).to_have_value(sample)
    expect(page.locator("#body [role=status]")).to_contain_text("24,000자")
    page.keyboard.press("Escape")
    code.fill("print('ran')")
    page.locator("#run").click()
    expect(page.locator("#history")).to_be_enabled(timeout=30_000)
    edited = "print('edited draft')"
    code.fill(edited)
    page.locator("#history").click()
    page.get_by_role("button", name="실행 1회").click()
    page.get_by_role("button", name="코드 가져오기").click()
    expect(page.locator("#dialog-title")).to_have_text("실행 기록을 가져올까요?")
    page.get_by_role("button", name="취소").click()
    expect(code).to_have_value(edited)
    if cafe:
        tabs.nth(1).click()
    prompts = []

    def cancel(dialog):
        prompts.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", cancel)
    with page.expect_event("dialog"):
        page.evaluate("() => { location.reload(); }")
    if cafe:
        tabs.nth(0).click()
    expect(code).to_have_value(edited)
    page.locator("#clear").click()
    page.get_by_role("button", name="취소").click()
    expect(code).to_have_value(edited)
    page.locator("#clear").click()
    page.get_by_role("button", name="전체 초기화").click()
    expect(code).to_have_value(starter)
    expect(page.locator("#history")).to_be_disabled()
    page.reload()
    assert prompts == ["beforeunload"]
    expect(code).to_have_value(starter)
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")


def run(student, delivery, evidence):
    report = {}
    evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True) as browser:
        for name, html in pages(student, delivery):
            target = Path(tmp).resolve() / (name + ".html")
            target.write_bytes(html)
            with offline(browser, target) as context:
                page = context.new_page()
                page.goto(target.as_uri())
                protect_edits(page, name == "cafe")
            report[name] = dict(sha256=sha256(html).hexdigest(), bulk_edit_guard=True,
                                cancelled_reload=True, cancelled_history=True, clean_exit=True)
            print("Offline edits verified:", name, flush=True)
        record = dict(synthetic=True, browser=browser.version, external_requests=0, pages=report)
    (evidence / "verified.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    parser = ArgumentParser(description=__doc__)
    for key in ("student", "delivery", "evidence"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    run(args.student, args.delivery, args.evidence)
