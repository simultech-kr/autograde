"""Exercise the student-only café ZIPs and combined lab in offline Chrome."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


FIXTURES = Path(__file__).resolve().parents[2] / "examples/python-first-class"
LESSONS = ("01-functions", "02-validation", "03-receipt")
PAGE = "Autograde-Python-Lab.html"
# The same independently reviewed public runtime, notices, worker, CSP and controls
# as in test_python_lesson_export. Never execute arbitrary extracted HTML.
SHELL = "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c"
COMBINED_SHELL = "a34a89d459d104106e07cc7589edcd166940966bd5d111f92e6c828d408017d9"
TOPICS = ("함수", "예외 처리", "정산")
PREFIX = b'<script type="application/json" id="data">{"lessons":'


def public_lesson(folder):
    task = (folder / "README.md").read_text(encoding="utf-8").strip()
    starter = (folder / "starter.py").read_text(encoding="utf-8")
    tests = json.loads((folder / "tests.json").read_bytes())["tests"]
    cases = [dict(name=t["title"], input=t["input"], output=t["output"]) for t in tests
             if t["public"] is True and t.get("practice") is True]
    assert len(cases) == 2 and len(tests) == 5
    return dict(id="assigned", topic="수업 과제", title=task.splitlines()[0].removeprefix("# "),
                task=task, starter=starter, cases=cases)


def checked_html(data, lesson):
    with ZipFile(BytesIO(data)) as archive:
        assert archive.namelist() == [PAGE] and not archive.comment
        info = archive.getinfo(PAGE)
        assert not info.comment and not info.extra and info.header_offset == 0
        assert 0 < info.file_size <= 24 << 20
        html = archive.read(info)
    verify_page(html, [lesson], SHELL)
    return html


def verify_page(html, lessons, shell):
    # Match the entire escaped JSON rather than a blacklist of private values:
    # no hidden tests, example answers, duplicates or lesson from a different ZIP.
    encoded = json.dumps(lessons, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c").encode()
    assert html.count(PREFIX) == 1
    start = html.index(PREFIX) + len(PREFIX)
    assert html.startswith(encoded + b',"worker":', start)
    digest = sha256(memoryview(html)[:start])
    digest.update(memoryview(html)[start + len(encoded):])
    assert digest.hexdigest() == shell


def check_cases(find, cases, *, ran=False):
    expect(find("#cases button")).to_have_count(len(cases))
    for n, case in enumerate(cases):
        button = find("#cases button").nth(n)
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        assert find("#case-title").text_content() == case["name"]
        assert find("#given").text_content() == case["input"]
        assert find("#expected").text_content() == case["output"]
        if ran:
            expect(find("#issue")).to_be_hidden()
            assert find("#actual").text_content() == case["output"]
            expect(button).to_have_attribute("aria-label", f"예제 {n + 1} · 통과")


def import_and_save(page, cases, code, *, windows=False):
    find = page.locator
    before = find("#source").input_value()
    find("#replace").click()
    data = code.encode()
    if windows:
        # A failed import must preserve the editor and allow an immediate retry.
        find("#codeFile").set_input_files(dict(name="main.py", mimeType="text/plain", buffer=b"\xff"))
        expect(find("#importMessage")).to_contain_text("UTF-8")
        expect(find("#applyImport")).to_be_disabled()
        assert find("#source").input_value() == before
        data = code.replace("\n", "\r\n").encode("utf-8-sig")
    find("#codeFile").set_input_files(dict(name="main.py", mimeType="text/plain", buffer=data))
    expect(find("#applyImport")).to_be_enabled()
    assert find("#importPreview").text_content() == code
    assert find("#source").input_value() == before
    find("#applyImport").click()
    expect(find("#source")).to_have_value(code)
    expect(find("#count")).to_be_empty()
    find("#run").click()
    expect(find("#count")).to_have_text("2 / 2 통과", timeout=25_000)
    check_cases(find, cases, ran=True)
    expect(find("#feedback")).to_contain_text("아직 제출되지 않았습니다")
    find("#export").click()
    with page.expect_download() as event:
        find("#modal .solid").click()
    download = event.value
    assert download.suggested_filename == "main.py" and download.path().read_bytes() == code.encode()
    download.delete()


def layout(page, evidence, name):
    # Evidence only shows starter code. Never capture instructor answers.
    for width, scheme in [(320, "dark"), (1366, "light")]:
        page.set_viewport_size(dict(width=width, height=840))
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for item in page.locator("button:visible").all():
            box = item.bounding_box()
            assert box and box["x"] >= -1 and box["x"] + box["width"] <= width + 1
        page.screenshot(path=evidence / f"{name}-{width}.png", full_page=True, animations="disabled")


def exercise(page, lesson, folder, evidence):
    find = page.locator
    assert not page.evaluate("navigator.onLine")
    expect(find("#lessons")).to_be_hidden()
    expect(find("#title")).to_have_text(lesson["title"])
    expect(find("#source")).to_have_value(lesson["starter"])
    expect(find("#count")).to_be_empty()
    expect(find("#history")).to_be_disabled()
    find("#rules").click()
    find("#body .problem summary").click()
    assert find("#body .problem details pre").text_content() == lesson["task"]
    page.keyboard.press("Escape")
    check_cases(find, lesson["cases"])
    find("#run").click()
    expect(find("#count")).to_have_text("0 / 2 통과", timeout=25_000)
    layout(page, evidence, folder.name)
    for role in ("negative.py", "solution.py"):
        import_and_save(page, lesson["cases"], (folder / role).read_text(encoding="utf-8"),
                        windows=role == "negative.py")
    find("#clear").click()
    find("#modal .solid").click()
    expect(find("#source")).to_have_value(lesson["starter"])
    expect(find("#count")).to_be_empty()
    expect(find("#history")).to_be_disabled()
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")


def combined(context, target, lessons, evidence):
    url = target.as_uri()
    page = context.new_page()
    page.goto(url + "#02-validation")
    find = page.locator
    tabs = find("#lessons button")
    expect(tabs).to_have_count(3)
    expect(tabs.nth(1)).to_have_attribute("aria-current", "true")
    expect(find("#title")).to_have_text(lessons[1]["title"])
    layout(page, evidence, "combined")
    drafts = []
    for i, lesson in enumerate(lessons):
        tab = tabs.nth(i)
        expect(tab).to_contain_text(lesson["topic"])
        tab.click()
        expect(tab).to_have_attribute("aria-current", "true")
        expect(find("#title")).to_have_text(lesson["title"])
        expect(find("#source")).to_have_value(lesson["starter"])
        expect(find("#history")).to_be_disabled()
        check_cases(find, lesson["cases"])
        draft = f"# draft {i + 1}\n" + lesson["starter"]
        drafts.append(draft)
        find("#source").fill(draft)
        find("#run").click()
        expect(find("#count")).to_have_text("0 / 2 통과", timeout=25_000)
    find("#clear").click()
    expect(find("#body")).to_contain_text("세 실습")
    page.keyboard.press("Escape")
    for i in reversed(range(3)):
        tabs.nth(i).click()
        expect(find("#source")).to_have_value(drafts[i])
        expect(find("#history")).to_be_enabled()
        expect(find("#count")).to_have_text("0 / 2 통과")
    find("#clear").click()
    find("#modal .solid").click()
    for i, lesson in enumerate(lessons):
        tabs.nth(i).click()
        expect(find("#source")).to_have_value(lesson["starter"])
        expect(find("#count")).to_be_empty()
        expect(find("#history")).to_be_disabled()
    assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")
    find("#source").fill(drafts[2])
    page.close()
    reopened = context.new_page()
    reopened.goto(url + "#03-receipt")
    expect(reopened.locator("#title")).to_have_text(lessons[2]["title"])
    expect(reopened.locator("#source")).to_have_value(lessons[2]["starter"])
    expect(reopened.locator("#history")).to_be_disabled()


@contextmanager
def offline(browser, target):
    failures = []

    def observe(request):
        if request.url.split("#")[0] != target.as_uri() and not request.url.startswith(("blob:", "data:")):
            failures.append("external request")

    with browser.new_context(offline=True, accept_downloads=True, locale="ko-KR",
                             service_workers="block", reduced_motion="reduce") as context:
        context.set_default_timeout(6_000)
        context.on("request", observe)
        context.on("weberror", lambda _: failures.append("script"))
        context.on("page", lambda p: p.on("websocket", lambda _: failures.append("websocket")))
        yield context
        assert not failures, failures
        assert not context.cookies() and len(context.pages) == 1
        assert context.pages[0].url.split("#")[0] == target.as_uri()
        assert not context.pages[0].evaluate("navigator.onLine")


def check(delivery, evidence):
    student = delivery / "student"
    evidence.mkdir(mode=0o700)
    hashes = {}
    with TemporaryDirectory() as work, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for name in LESSONS:
            path = student / f"Autograde-{name}.zip"
            assert path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 8 << 20
            data = path.read_bytes()
            lesson = public_lesson(FIXTURES / name)
            target = Path(work).resolve() / name / PAGE
            target.parent.mkdir()
            target.write_bytes(checked_html(data, lesson))
            with offline(browser, target) as context:
                page = context.new_page()
                page.goto(target.as_uri())
                exercise(page, lesson, FIXTURES / name, evidence)
            assert data == path.read_bytes()
            hashes[path.name] = sha256(data).hexdigest()
            print(f"Verified {name} offline, public cases, import, export and reset.", flush=True)
        room = student / "Autograde-Cafe.html"
        assert room.resolve(strict=True) == room and room.is_file() and room.stat().st_size <= 24 << 20
        html = room.read_bytes()
        lessons = [public_lesson(FIXTURES / name) | dict(id=name, topic=topic)
                   for name, topic in zip(LESSONS, TOPICS, strict=True)]
        verify_page(html, lessons, COMBINED_SHELL)
        target = Path(work).resolve() / room.name
        target.write_bytes(html)
        with offline(browser, target) as context:
            combined(context, target, lessons, evidence)
        assert room.read_bytes() == html
        print("Verified three public tabs, direct entry, draft retention, cancellation and reset.", flush=True)
        browser.close()
    report = dict(passed=True, synthetic=True, production_approved=False, shell_sha256=SHELL,
                  archives_sha256=hashes, external_requests=0, widths=[320, 1366], public_cases=6,
                  combined_sha256=sha256(html).hexdigest(), combined_shell_sha256=COMBINED_SHELL,
                  direct_entry=True, drafts_retained=True, all_tabs_cleared=True, reopen_clean=True,
                  public_payload_verified=True, practice_passes=dict(starter=0, negative=6, solution=6),
                  invalid_utf8_retry=True, utf8_bom_crlf_normalized=True,
                  main_py_roundtrips=6, reset_verified=True, official_submission=False)
    (evidence / "lab.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    check(args.delivery.absolute(), args.evidence.absolute())
