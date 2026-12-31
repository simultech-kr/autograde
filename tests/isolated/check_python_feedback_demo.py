"""Check the offline faculty demonstration in Chrome against the real two Python functions."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_python_feedback_demo as demo
sys.path.pop(0)


def compare(student_view):
    values = student_view.evaluate("""() => {
        const fees = [];
        const field = document.querySelector('#mins');
        const price = id => parseInt(document.querySelector(id).textContent.replaceAll(',', ''), 10);
        for (let t = 1; t <= 1440; t++){
            field.value = t;
            field.dispatchEvent(new Event('input'));
            fees.push([price('#first'),price('#expected')]);
        }
        return fees;
    }""")
    functions = [runpy.run_path(str(demo.EXAMPLES / file))["rental_fee"] for file in demo.ANSWERS]
    assert len(values) == 1440
    for minutes, fees in enumerate(values, 1):
        assert fees == [func(minutes) for func in functions], minutes
    for number in ["", "-1", "0", "1.5", "1441"]:
        student_view.fill("#mins", number)
        expect(student_view.locator("#result")).to_be_hidden()
    student_view.get_by_role("button", name="41분", exact=True).click()
    expect(student_view.locator("#expected")).to_have_text("1,000원")


def exercise(page, captures, width):
    def step(index):
        expect(page.locator(f'[data-step="{index}"]')).to_have_attribute("aria-current", "step")
        expect(page.locator("section:visible")).to_have_count(1)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate("Array.from(document.querySelectorAll('pre')).every(el => el.scrollWidth <= el.clientWidth)")
        page.screenshot(path=captures / f"{width}-{index}.png", full_page=True)

    def picture(name):
        page.click(f'[data-shot="{name}"]')
        expect(page.locator("dialog")).to_be_visible()
        page.wait_for_function("document.querySelector('dialog img').naturalWidth > 0")
        page.click("#zoom")
        expect(page.locator("#zoom")).to_have_text("화면에 맞추기")
        page.keyboard.press("Escape")
        expect(page.locator("dialog")).to_be_hidden()

    page.goto(page.url)
    step(0)
    picture("desk")
    page.click("#next")
    page.locator("input[value=C]").check()
    page.click("#preview-btn")
    expect(page.locator("#preview")).to_contain_text("다시 확인")
    page.locator("input[value=C]").uncheck()
    for seat in ("A", "B"):
        page.locator(f"input[value={seat}]").check()
    page.click('[data-step="2"]')
    expect(page.locator("#status")).to_contain_text("전달")
    page.click("#preview-btn")
    expect(page.locator("#preview")).to_contain_text("아직 공개되지")
    expect(page.locator("#status")).to_be_empty()
    page.locator("input[value=C]").check()
    page.click("#next")
    expect(page.locator("#preview")).to_contain_text("다시 확인")
    page.locator("input[value=C]").uncheck()
    page.click("#next")
    step(1)
    picture("compose")
    picture("confirm")
    page.click("#next")
    expect(page.locator("#preview")).to_contain_text("공개했습니다")
    expect(page.locator("input[value=C]")).to_be_disabled()
    picture("student")
    page.click("#next")
    page.click("#next")
    expect(page.locator("#status")).to_contain_text("41분")
    page.click("#fix")
    page.click('[data-step="3"]')
    expect(page.locator("#status")).to_contain_text("연습 결과")
    expect(page.locator("#output")).to_have_text("1,000원")
    expect(page.locator("#score")).to_have_text("공식 점수 60점")
    step(2)
    picture("editor")
    page.click("#next")
    step(3)
    picture("followup")
    picture("diff")
    page.click("#prev")
    expect(page.locator("#score")).to_have_text("공식 점수 100점")
    page.click("#fix")
    expect(page.locator("#output")).to_have_text("500원")
    expect(page.locator("#score")).to_have_text("공식 점수 100점")
    page.click("#next")
    page.click("#next")
    expect(page.locator("#roster :checked")).to_have_count(0)
    expect(page.locator("#score")).to_have_text("공식 점수 60점")
    page.click('[data-step="3"]')
    page.locator("input[value=A]").check()
    page.click("#restart")
    expect(page.locator("#roster :checked")).to_have_count(0)
    expect(page.locator('[data-step="0"]')).to_have_attribute("aria-current", "step")


def verify(path, screens, captures):
    html = demo.render(screens)
    digest = sha256(html).hexdigest()
    demo.checked(path, digest)
    captures.mkdir(parents=True, exist_ok=False)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width, height in ((1366, 768), (1024, 768), (768, 1024), (375, 812), (320, 640)):
            page = browser.new_page(offline=True, viewport={"width": width, "height": height})
            page.set_default_timeout(4500)
            page.on("request", lambda req: errors.append(req.url[:64]) if req.url != path.as_uri() else None)
            page.on("console", lambda msg: errors.append(msg.text[:120]) if msg.type == "error" else None)
            page.on("pageerror", lambda exc: errors.append(str(exc)[:120]))
            page.goto(path.as_uri())
            if width == 1366:
                compare(page)
            exercise(page, captures, width)
            assert not errors, errors
            page.close()
        version = browser.version
        browser.close()
    print(json.dumps(dict(offline=True, chrome=version, sha256=digest, widths=[1366, 1024, 768, 375, 320],
                          layouts=20, minutes_checked=1440, captures=7, requests_to_network=0,
                          simulated=True, passed=True, production_approved=False)))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--page", required=True, type=Path)
    parser.add_argument("--screens", required=True, type=Path)
    parser.add_argument("--captures", required=True, type=Path)
    options = parser.parse_args()
    verify(options.page.absolute(), options.screens.absolute(), options.captures.absolute())
