"""Exercise the exact faculty handoff in an offline Chrome profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from check_teaching_demo import activate, classroom, excel, fit, follow, practice, shot, workshop
finally:
    sys.path.pop(0)

PIN = "cd150457c2d2cf2e35f86716b391124bc3767fdcee2d9b4af190cdcb5cf795f7"
BOOK_PIN = "f8ec8ad8253162bcac07078d1685b70728189e35f4168abab26236563212f92f"
BATCH_PIN = "1cb5ae6ced2d584e87090f5b7bf0f1af8200042b466bf6f3137a5ac210fa20eb"
NAME = "Autograde-Python-Teaching-Demo"
SCREENS = {1366: "light", 800: "dark", 375: "dark", 320: "light"}


def scores(page, root, dest):
    activate(page, "scores")
    expect(page.locator("#excel")).to_be_hidden()
    expect(page.locator("#student-score")).to_have_text("미공개")
    for lesson in ("sections", "basic", "institution", "offline"):
        page.locator("#lesson").select_option(lesson)
        expect(page.locator(f'[data-lesson="{lesson}"]')).to_be_visible()
        assert page.locator("#scores").is_visible() == (lesson in ("basic", "offline"))
        assert page.locator("#excel").is_visible() == (lesson == "basic")
        if lesson == "basic":
            excel(page, "#excel")
            tab = follow(page, "scores", root)
            expect(tab.locator("header")).to_contain_text("Mac 1.10 기본 수업")
            for width in SCREENS:
                tab.set_viewport_size({"width": width, "height": 780})
                fit(tab)
            tab.get_by_role("link", name="성적 공개 시연으로").click()
            expect(tab.locator("#panel-scores")).to_be_visible()
            tab.close()
    page.locator("#publish").press("Enter")
    expect(page.locator("#student-score")).to_have_text("100점")
    expect(page.locator("#absent")).to_have_text("미입력")
    shot(page, dest, "scores")
    page.locator("#publish").click()
    expect(page.locator("#absent")).to_have_text("미공개")


def exercise(page, root, dest):
    page.goto((root / "START.html").as_uri())
    workshop(page, root, dest, 1366)
    activate(page, "practice")
    for name, check in (("practice", practice), ("classroom", classroom)):
        tab = follow(page, name, root)
        check(tab, dest)
        tab.close()
    scores(page, root, dest)
    activate(page, "results")
    expect(page.locator("#worst")).to_have_text("31.654초")
    page.locator("#wave").select_option("final")
    expect(page.locator("#worst")).to_have_text("29.011초")
    tab = follow(page, "results", root)
    tab.locator("#back-demo").click()
    expect(tab.locator("#panel-results")).to_be_visible()
    tab.close()
    for width, scheme in SCREENS.items():
        page.set_viewport_size({"width": width, "height": 780})
        page.emulate_media(color_scheme=scheme)
        for name in ("workshop", "practice", "scores", "results"):
            activate(page, name)
            if name == "scores":
                for option in ("basic", "institution", "sections", "offline"):
                    page.locator("#lesson").select_option(option)
                    fit(page)
                    if option == "basic" and width in (375, 1366):
                        shot(page, dest, f"excel-{width}")


def check_class_example(page, root, dest):
    page.goto((root / "START.html").as_uri())
    shot(page, dest, "first")
    for width in SCREENS:
        page.set_viewport_size({"width": width, "height": 768})
        fit(page)
        with page.expect_popup() as pop:
            page.locator("#open-pack").click()
        editor = pop.value
        editor.set_viewport_size({"width": width, "height": 768})
        expect(editor.locator("#pack-count")).to_have_text("3문제 선택 · 공개 예제 9개")
        for kind, value in (("count", 75), ("streak", 80), ("best", 4)):
            expect(editor.locator("#value-" + kind)).to_have_value(str(value))
        editor.locator("#close").click()
        expect(editor.locator("#parameter")).to_have_value("75")
        editor.locator("#workbook").click()
        editor.locator("#value-count").select_option("85")
        editor.keyboard.press("Escape")
        expect(editor.locator("#parameter")).to_have_value("85")
        editor.close()
    page.set_viewport_size({"width": 1366, "height": 780})


def check(package, dest):
    digest = sha256(package.read_bytes()).hexdigest()
    if digest not in {PIN, BOOK_PIN, BATCH_PIN} or not __debug__:
        raise ValueError("Use a reviewed faculty handoff with assertions enabled.")
    dest.mkdir(mode=0o700)
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as playwright:
        with ZipFile(package) as archive:
            archive.extractall(tmp)
        root = Path(tmp).resolve() / NAME
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1366, "height": 780}, locale="ko-KR",
                                  offline=True, accept_downloads=True, service_workers="block")
        try:
            ctx.on("request", lambda r: errors.append("external request")
                   if not r.url.startswith(("file:", "blob:", "data:", "about:")) else None)
            ctx.on("weberror", lambda e: errors.append(str(e.error)[:120]))
            ctx.on("console", lambda m: errors.append(m.text[:120]) if m.type == "error" else None)
            ctx.on("page", lambda tab: tab.on("websocket", lambda _: errors.append("WebSocket")))
            page = ctx.new_page()
            if digest in {BOOK_PIN, BATCH_PIN}:
                check_class_example(page, root, dest)
            exercise(page, root, dest)
            assert not errors and not ctx.cookies(), errors
            report = dict(chrome=browser.version, zip_sha256=digest, class_example=digest in {BOOK_PIN, BATCH_PIN}, offline=True, server_mutations=False,
                          external_requests=0, cookies=0, web_errors=0, viewports=SCREENS,
                          threshold=[60, 100], bicycle=[60, 100], previous_best=60, delta=40,
                          student_zip=["README.md", "main.py"], instructor_tests=5,
                          workbook_matched=True, workbook_mode="basic", scenes=6)
            (dest / "check.json").write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(report))
        finally:
            ctx.close()
            browser.close()


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.package, args.output)
