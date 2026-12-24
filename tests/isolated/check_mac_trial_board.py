"""Check only the public, standalone teaching board in a disposable offline Chrome context."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


LAYOUTS = ((1366, "light"), (768, "light"), (375, "dark"), (320, "dark"))
PRIVATE = re.compile(r"99000[1-3]|연습생 [가나다]|시연 교수자|bsub_|csrf|student_key|"
                     r"submission_id|instructor_id|/Users/|/courses/|127\.0\.0\.1", re.I)


def concealed(page):
    for selector in ("#answer", "#feedback"):
        field = page.locator(selector)
        assert not field.is_visible() or not field.inner_text().strip(), "Result revealed too early"


def screenshot(page, evidence, name, width, scheme):
    page.set_viewport_size({"width": width, "height": 840})
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    for control in page.locator("button:visible, input:visible, textarea:visible, select:visible").all():
        box = control.bounding_box()
        assert box and box["x"] >= -1 and box["x"] + box["width"] <= width + 1
    assert not PRIVATE.search(page.content())
    page.screenshot(path=evidence / f"{name}-{width}.png", full_page=True, animations="disabled")


def run(page, steps, result, *, rewind=False):
    find = page.locator
    concealed(page)
    find("#begin").press("Enter")
    expect(find("#steps-current")).to_be_visible()
    progress = find("#steps-current")
    if re.search(r"\b0\s*/", progress.inner_text()):
        concealed(page)
        find("#next").click()
    for n in range(1, steps + 1):
        expect(progress).to_have_text(re.compile(rf"(?<!\d){n}\s*/\s*{steps}(?!\d)"))
        if n != steps:
            concealed(page)
            find("#next").click()
    expect(find("#answer")).to_be_visible()
    expect(find("#answer")).to_have_text(result)
    expect(find("#feedback")).to_be_visible()
    assert re.search("[가-힣]", find("#feedback").inner_text())
    if rewind:
        find("#previous").press("Enter")
        expect(progress).to_have_text(re.compile(rf"(?<!\d){steps - 1}\s*/\s*{steps}(?!\d)"))
        concealed(page)
        find("#next").press("Enter")
        expect(find("#answer")).to_have_text(result)


def reject(page, value):
    find = page.locator
    find("#input").fill(value)
    find("#input").press("Tab")
    if find("#begin").is_enabled():
        find("#begin").click()
    expect(find("#issue")).to_be_visible()
    assert re.search("[가-힣]", find("#issue").inner_text())
    concealed(page)
    assert not find("#board-injection").count()


def exercise(page, evidence):
    find = page.locator
    assert page.evaluate("document.documentElement.lang.startsWith('ko')")
    expect(find("#topic")).to_have_value("bike")
    expect(find("#input")).to_have_value("31")
    concealed(page)
    screenshot(page, evidence, "question", 1366, "light")
    find("#prediction").fill("0")
    run(page, 4, "500", rewind=True)
    expect(find("#feedback")).to_contain_text("몫만 곱하면")
    find("#previous").press("ArrowLeft")
    concealed(page)
    find("#next").press("ArrowRight")
    expect(find("#answer")).to_have_text("500")
    screenshot(page, evidence, "bike", 1366, "light")
    find("#prediction").fill("500")
    concealed(page)
    find("#prediction").press("ArrowRight")
    expect(find("#begin")).to_be_enabled()
    run(page, 4, "500")
    find("#reset").click()
    concealed(page)
    expect(find("#prediction")).to_have_value("")
    for raw, expected in (("30", "0"), ("40", "500"), ("41", "1000"), ("1440", "3000")):
        find("#input").fill(raw)
        run(page, 4, expected)
    reject(page, "1441")
    reject(page, "0")
    find("#input").fill("31")
    run(page, 4, "500")
    expect(find("#issue")).not_to_be_visible()

    find("#topic").select_option("signal")
    expect(find("#input")).to_have_value("82 91 50 77")
    find("#prediction").fill("3")
    run(page, 4, "2")
    expect(find("#feedback")).to_contain_text("모두 더한 값")
    screenshot(page, evidence, "signal", 768, "light")
    reject(page, "69 101")
    expect(find("#prediction")).to_have_value("")
    find("#input").fill("69 70 100 70 1")
    run(page, 5, "3")
    screenshot(page, evidence, "signal", 375, "dark")
    find("#input").fill("69")
    run(page, 1, "0")

    find("#topic").select_option("votes")
    expect(find("#input")).to_have_value("C 3, A 5, C 2")
    find("#prediction").fill("C 5")
    run(page, 4, "A 5", rewind=True)
    expect(find("#feedback")).to_contain_text("총점이 맞습니다")
    screenshot(page, evidence, "votes", 320, "dark")
    reject(page, "B 11, A 1")
    reject(page, '<img id="board-injection" src="x">')
    find("#input").fill("B 2, A 1, B 5")
    run(page, 4, "B 7")
    expect(find("#issue")).not_to_be_visible()
    find("#reset").click()
    concealed(page)


def check(board: Path, evidence: Path):
    assert board.resolve(strict=True) == board and board.is_file() and board.suffix == ".html"
    content = board.read_bytes()
    assert not PRIVATE.search(content.decode("utf-8")), "Unexpected private classroom reference"
    evidence.mkdir(mode=0o700)
    traffic, failures = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      permissions=[], locale="ko-KR", reduced_motion="reduce")
        context.on("request", lambda request: traffic.append(request.url))
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda _: failures.append("script"))
        page.on("console", lambda msg: failures.append("console") if msg.type == "error" else None)
        for event in ("popup", "download", "websocket", "dialog"):
            page.on(event, lambda _, kind=event: failures.append(kind))
        page.goto(board.as_uri())
        exercise(page, evidence)
        assert not failures, failures
        assert traffic == [board.as_uri()] and len(context.pages) == 1
        assert not page.locator('input[type="password"],input[type="file"],iframe').count()
        assert not context.cookies()
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
        context.close()
        browser.close()
    assert board.read_bytes() == content
    summary = dict(passed=True, synthetic=True, automated=True, production_approved=False,
                   board_sha256=sha256(content).hexdigest(), offline=True, external_requests=0,
                   topics=["bike", "signal", "votes"], widths=[w for w, _ in LAYOUTS],
                   optional_prediction=True, rewind_hides_result=True, reset_clears_prediction=True,
                   feedback_by_prediction=True, keyboard_navigation=True,
                   edited_inputs_checked=True, invalid_input_recovery=True, no_web_storage=True)
    (evidence / "board.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Verified public offline board, prediction, steps, edited inputs, recovery and four layouts.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--board", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    check(args.board.absolute(), args.evidence)
