"""Author a changed rubric and try it in the same editor without a file exchange."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import faculty_pack_notices as notices
finally:
    sys.path.pop(0)


def capture(page, destination, name):
    if destination:
        page.screenshot(path=destination / (name + ".png"))


def score_mismatch(page):
    get = page.locator
    expect(get("#approve")).to_be_disabled()
    expect(get("#try-lesson")).to_be_hidden()
    get("[data-step=grading]").click()
    for i, points in enumerate(["70", "30"]):
        case = get("#cases details").nth(i)
        if not case.evaluate("e=>e.open"):
            case.locator("summary").click()
        case.locator("[name=weight]").fill(points)
    expect(get("#partial")).to_have_text("60점")
    get("#studio-check").click()
    get("#studio-start").click()
    expect(get("#studio-message")).to_contain_text("오답 예상 60점 · 실행 결과 70점", timeout=60000)
    expect(get("#studio-try")).to_be_hidden()
    get("#studio-close").click()
    for selector in ("approve", "download", "student-export"):
        expect(get("#" + selector)).to_be_disabled()
    get("#studio-check").click()
    get("#studio-apply").click()
    expect(get("#expected")).to_have_value("70")
    get("#studio-start").click()
    expect(get("#studio-try")).to_be_visible(timeout=60000)
    expect(get(".trial-metrics strong")).to_have_text(["100점", "70점", "0점"])
    print("PASS · 60 expected / 70 measured blocks both handoffs, adjusted and rerun", flush=True)


def exercise(page, destination):
    get = page.locator
    title = "1주차 실습 · 두 정수의 합"
    get("#title").fill(title)
    get("#align-title").click()
    # Angle brackets and example HTML are ordinary text in a teaching prompt.
    prompt = get("#task").input_value() + "\n예시 범위 · 0 < x < 1000 & 문자열 <code>\n"
    get("#task").fill(prompt)
    score_mismatch(page)
    capture(page, destination, "rubric")
    get("#studio-try").click()
    frame = page.frame_locator("#lesson-frame")
    room = frame.locator
    expect(get("#lesson-frame")).to_have_attribute("sandbox", "allow-scripts")
    expect(room("#title")).to_have_text(title)
    expect(room("#rubric")).to_contain_text("연습 1개 · 전체 2개 · 100점 만점")
    expect(room("#open")).to_be_hidden()
    expect(room("#tools")).to_be_hidden()
    room("#description").click()
    expect(room("#sheet")).to_contain_text("0 < x < 1000 & 문자열 <code>")
    room("#close").click()
    expect(room("#code")).to_have_value(get("#negative").input_value())
    room("#examples").click()
    expect(room("#passed")).to_have_text("1 / 1", timeout=33000)
    expect(room("#count")).to_have_text("0")
    room("#submit").click()
    expect(room("#current")).to_have_text("70점", timeout=33000)
    expect(room("#passed")).to_have_text("1 / 2")
    expect(room("#results")).to_contain_text("비공개 항목의 입력과 출력은 표시하지 않습니다")
    capture(page, destination, "partial")
    get("#room-back").click()
    get("#room-keep").click()
    expect(room("#count")).to_have_text("1")
    room("#samples").click()
    room("#solution").click()
    room("#accept").click()
    expect(room("#code")).to_have_value(get("#solution").input_value())
    room("#submit").click()
    expect(room("#current")).to_have_text("100점", timeout=33000)
    expect(room("#previous")).to_have_text("70점")
    room("#history").click()
    expect(room("#diff .minus")).to_contain_text("print(abs(x + y))")
    expect(room("#diff .plus")).to_contain_text("print(x + y)")
    capture(page, destination, "comparison")
    for width in (320, 375, 768, 1366):
        page.set_viewport_size({"width": width, "height": 820})
        page.emulate_media(color_scheme="dark" if width in (320, 768) else "light")
        for target in (get("html"), room("html")):
            assert target.evaluate("el=>el.scrollWidth<=el.clientWidth+1"), width
        if width == 375:
            capture(page, destination, "comparison-mobile")
    get("#room-back").click()
    get("#room-leave").click()
    expect(get("#lesson-frame")).to_have_count(0)
    expect(get("#title")).to_have_value(title)
    expect(get("#task")).to_have_value(prompt)
    expect(get("#try-lesson")).to_be_visible()
    expect(get("#download")).to_be_disabled()
    get("#preview").click()
    get("#close").click()
    get("#approve").check()
    expect(get("#download")).to_be_enabled()
    get("#try-lesson").click()
    expect(room("#count")).to_have_text("0")
    expect(room("#current")).to_have_text("—")
    room("#submit").click()
    expect(room("#stop")).to_be_visible()
    get("#room-back").click()
    get("#room-leave").click()
    expect(get("iframe")).to_have_count(0)
    get("[data-step=problem]").click()
    get("#title").fill("다른 과제")
    expect(get("#try-lesson")).to_be_hidden()
    for selector in ("approve", "download", "student-export", "student-verify"):
        expect(get("#" + selector)).to_be_disabled()
    assert not get("#approve").is_checked()
    print("PASS · public 1/1; 70 → 100; history and diff; close, discard, rerun, cancel and edit", flush=True)


def check(editor, destination):
    if not __debug__ or sha256(editor.read_bytes()).hexdigest() != notices.WORKSHOP_EDITOR:
        raise ValueError("Expected verified instructor editor with assertions enabled")
    if destination:
        destination.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR",
                                      viewport={"width": 1366, "height": 835})
        errors = []
        context.on("weberror", lambda error: errors.append(str(error.error)))
        context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = context.new_page()
        page.on("download", lambda _: errors.append("unexpected download"))
        page.on("console", lambda m: errors.append(m.text[:200]) if m.type == "error" else None)
        page.set_default_timeout(10000)
        page.goto(editor.resolve().as_uri())
        exercise(page, destination)
        assert not errors, errors
        assert len(context.pages) == 1
        print(f"PASS · offline Chrome {browser.version}, one tab, no download or network", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--editor", type=Path, required=True)
    parser.add_argument("--screens", type=Path)
    args = parser.parse_args()
    check(args.editor, args.screens)
