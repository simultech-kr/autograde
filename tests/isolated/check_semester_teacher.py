"""Check the generated instructor catalog and downloaded bytes in offline Chrome.

PYTHONPATH=src python3.12 -B tests/isolated/check_semester_teacher.py delivery --screens new-dir
Only the locally rendered catalog is opened. The linked archives are opaque downloads.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


BUILD = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester/build_semester.py"
PROFILES = (("desktop", 1400, 980, "light"), ("mobile", 390, 844, "light"),
            ("dark", 820, 1050, "dark"), ("laptop", 1280, 800, "dark"), ("small", 320, 640, "light"))


def stage(delivery, work):
    root = delivery.resolve(strict=True)
    tool = runpy.run_path(str(BUILD))

    def read(path, limit):
        original = root / path
        assert original.resolve(strict=True) == original and original.is_file(), path
        with original.open("rb") as stream:
            data = stream.read(limit + 1)
        assert 0 < len(data) <= limit, path
        return data

    expected = tool["teacher_index"]()
    start = "instructor/START.html"
    assert read(start, 1 << 20) == expected, "The supplied catalog differs from the local instructor template"
    for role in ("student", "instructor"):
        (work / role).mkdir(mode=0o700)
    (work / start).write_bytes(expected)
    lessons = []
    for name, topic in tool["course"].STEPS.items():
        lesson = tool["reviewed"](name)
        doc = tool["_lesson_document"](lesson)
        archives = {}
        for role, file in (("teacher", "instructor/" + name + "-all.zip"),
                           ("student", "student/" + tool["student_filename"](name))):
            data = read(file, 8 << 20)
            if role == "teacher":
                assert data == tool["teacher_archive"](name)
            path = work / file
            path.write_bytes(data)
            archives[role] = (path, sha256(data).hexdigest())
        lessons.append(dict(name=name, topic=topic, doc=doc, starter=lesson["starter.py"], archives=archives))
    assert len(lessons) == 10
    assert len({digest for lesson in lessons for _, digest in lesson["archives"].values()}) == 20
    return (work / start).as_uri(), lessons, sha256(expected).hexdigest()


def fits(page):
    # Check the document as well as panes where wrapping could hide clipped code or labels.
    assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll('main,nav,aside,pre,button,.download,#lesson-select')].every(el =>
           !el.getClientRects().length || (el.getBoundingClientRect().left >= 0 &&
           el.getBoundingClientRect().right <= innerWidth + 0.5 && el.scrollWidth <= el.clientWidth + 1))"""), (
        page.viewport_size, page.locator("#title").inner_text())


def downloads(page, lesson, click):
    for role, (path, expected) in lesson["archives"].items():
        anchor = page.locator(f"#{role}-zip")
        assert anchor.evaluate("a=>a.href") == path.as_uri()
        assert anchor.get_attribute("download") is not None
        if click:
            with page.expect_download() as received:
                anchor.click()
            file = received.value
            assert file.suggested_filename == path.name and file.url == path.as_uri()
            assert file.failure() is None and sha256(file.path().read_bytes()).hexdigest() == expected
            file.delete()


def public_content(get, lesson):
    tests = lesson["doc"]["tests"]
    expect(get("#preview")).to_be_visible()
    expect(get("#rubric")).to_be_hidden()
    assert get("#title").inner_text() == lesson["doc"]["title"]
    assert get("#starter").text_content() == lesson["starter"]
    practice = [case for case in tests if case["public"] and case.get("practice")]
    assert len(practice) == 2
    assert get("#examples .example h3").all_inner_texts() == [case["title"] for case in practice]
    assert get("#examples pre").all_text_contents() == [
        case[key].removesuffix("\n") for case in practice for key in ("input", "output")]
    text = get("body").inner_text()
    for case in tests:
        if not case["public"]:
            assert all(case[key] not in text for key in ("hint", "title", "evaluation"))
    assert "예시 오답" not in text


def exercise(page, url, lessons, screens, label, wide):
    page.goto(url)
    get = page.locator
    page.keyboard.press("Tab")
    expect(get(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(get("#main")).to_be_focused()
    page.keyboard.press("Tab")
    toggle = get("#show-rubric")
    expect(toggle).to_be_focused()
    page.keyboard.press("Space")
    expect(get("#rubric")).to_be_visible()
    page.keyboard.press("Escape")
    expect(toggle).to_be_focused()
    expect(get("#rubric")).to_be_hidden()
    assert get("#lesson-list button").count() == get("#lesson-select option").count() == 10
    assert get("#lesson-select").is_visible() != wide
    assert get("#lesson-list").is_visible() == wide
    for index, lesson in enumerate(lessons):
        name = lesson["name"]
        if wide:
            get(f'button[data-lesson="{name}"]').press("Enter")
        else:
            get("#lesson-select").select_option(name)
        expect(get("#lesson-select")).to_have_value(name)
        expect(get('#lesson-list [aria-current="true"]')).to_have_attribute("data-lesson", name)
        expect(toggle).to_have_attribute("aria-expanded", "false")
        assert get("#criteria").text_content() == get("#misconception").text_content() == ""
        public_content(get, lesson)
        fits(page)
        if index == 0:
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=screens / f"{label}.png", animations="disabled")
        downloads(page, lesson, click=label in {"desktop", "mobile"})
        toggle.click()
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(get("#preview")).to_be_hidden()
        expect(get("#rubric")).to_be_visible()
        assert f'{lesson["doc"]["negative_score"]:g}점' in get("#partial").inner_text()
        explanation = get("#misconception").inner_text()
        assert explanation and explanation != "평가 기준과 오답의 출력을 비교해 보세요."
        cards = get("#rubric .criterion")
        assert cards.count() == 5
        for i, case in enumerate(lesson["doc"]["tests"]):
            text = cards.nth(i).inner_text()
            assert all(case[key] in text for key in ("title", "evaluation", "hint"))
            assert cards.nth(i).locator("pre").all_text_contents() == [
                case[key].removesuffix("\n") for key in ("input", "output")]
        fits(page)
        if index == 0 and label in ("desktop", "mobile"):
            page.evaluate("scrollTo(0,0)")
            page.screenshot(path=screens / f"{label}-rubric.png", animations="disabled")
        # Ctrl+P must show the public lesson even with the private panel expanded.
        page.emulate_media(media="print")
        public_content(get, lesson)
        for selector in ("#files", "nav", ".toolbar", "header"):
            expect(get(selector)).to_be_hidden()
        page.emulate_media(media="screen")
        expect(get("#rubric")).to_be_visible()
    # Exercise the toolbar action separately without a native OS print job.
    page.evaluate("""window.print = () => {
        window.requestedPublicPrint = document.getElementById('rubric').hidden &&
            !document.getElementById('preview').hidden;
    }""")
    get("#print").press("Enter")
    assert page.evaluate("window.requestedPublicPrint") is True
    public_content(get, lessons[-1])
    assert page.url == url + "#main"


def run(delivery, screens):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    with TemporaryDirectory(prefix="ag-semester-ui-") as tmp:
        url, lessons, fingerprint = stage(delivery, Path(tmp).resolve())
        screens.mkdir(mode=0o700)
        allowed = {url, *(path.as_uri() for lesson in lessons for path, _ in lesson["archives"].values())}
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                for label, width, height, scheme in PROFILES:
                    errors = []
                    with browser.new_context(offline=True, service_workers="block", accept_downloads=True, locale="ko-KR",
                                             color_scheme=scheme, viewport=dict(width=width, height=height)) as context:
                        context.set_default_timeout(6500)
                        context.on("request", lambda r: errors.append("unexpected request") if r.url not in allowed else None)
                        context.on("weberror", lambda _: errors.append("browser error"))
                        page = context.new_page()
                        page.on("pageerror", lambda _: errors.append("page error"))
                        page.on("websocket", lambda _: errors.append("socket"))
                        exercise(page, url, lessons, screens, label, width > 860)
                        assert len(context.pages) == 1 and not errors, (label, errors)
                return dict(ok=True, chrome=browser.version, sha256=fingerprint, offline=True, lessons=len(lessons),
                            widths=[w for _, w, _, _ in PROFILES], prints=len(PROFILES)*len(lessons),
                            downloads=len(lessons)*4, unexpected_requests=0)
            finally:
                browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    if os.path.lexists(args.screens):
        parser.error("Specify a new directory for screenshots")
    print(json.dumps(run(args.delivery, args.screens), sort_keys=True))
