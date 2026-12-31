"""Exercise the student lab, instructor editor, teaching examples and individual ZIPs offline."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

TEMPLATE = Path(__file__).resolve().parents[2] / "scripts/python_coaching_start.html"
TEACHER = "professor/Autograde-Instructor-Python.zip"
EDITOR = "professor/MAKE-LESSON.html"
NOTICES = "professor/Browser-Notices.zip"
STUDENT = "student/Autograde-Python-Lab.zip"
LAB = "professor/visit/TRY.html"
COACH = "professor/Coaching.html"
INPUTS = {
    TEACHER: "7cf82a8e6ea05c5c04ed173a8c64162b75a17787b68d82bbb7d36afd260e781a",
    EDITOR: "ebd36ce49a88a4e4bb1b9fe4d0ec9dee3dc074180c1dc485c7aa66aa373144ac",
    NOTICES: "809e67e4bbbcc623951375012ce97d814a2f62be0f371e669333f8318351dfb6",
    STUDENT: "3507f796a75099c0afe2b162adb2717b18b3baf6c32bd09c39e11d1fe7bab2cc",
    LAB: "dcec618444aff6a94e287123bd8aa93179ee89f23cabed2782185350e1dc5ced",
    COACH: "416b1a125c0c26efd40e1b90fe8c314018257d4f9f338859c4b019b9714470f9",
}


def _copy(start, destination):
    """Run only reviewed standalone files, in a Unicode path without other kit contents."""
    destination.mkdir()
    assert start.name == "START.html" and start.read_bytes() == TEMPLATE.read_bytes()
    assert not list((start.parent / "professor").glob("Autograde-Python-Visit-*.zip"))
    (destination / "START.html").write_bytes(TEMPLATE.read_bytes())
    for name, pin in INPUTS.items():
        source = start.parent / name
        assert source.resolve(strict=True) == source and source.stat().st_size < 48 << 20
        raw = source.read_bytes()
        assert sha256(raw).hexdigest() == pin, name
        path = destination / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(raw)
    with ZipFile(destination / TEACHER) as z:
        assert set(z.namelist()) == {"document.json", "download-info.json", "starter.zip",
                                     "solution.zip", "negative.zip", "grading.zip"}
        assert z.testzip() is None


def _access(home, enabled):
    expect(home.locator("#private")).to_be_checked(checked=enabled)
    assert home.locator("#coach a").evaluate_all("links => links.map(a => a.inert)") == [not enabled] * 3
    expect(home.locator("a:not([inert])")).to_have_count(5 if enabled else 2)
    if not enabled:
        assert home.locator("#coach a").evaluate_all("""links => links.every(link => {
            link.focus();
            return document.activeElement !== link && getComputedStyle(link).pointerEvents === 'none';
        })""")


def _screen(home, screenshots):
    for width, height in ((1366, 768), (812, 768), (768, 1024), (375, 812), (320, 700)):
        home.set_viewport_size({"width": width, "height": height})
        for theme in ("light", "dark"):
            home.emulate_media(color_scheme=theme)
            for enabled in (False, True):
                home.locator("#private").set_checked(enabled)
                _access(home, enabled)
                assert home.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width == 1366:
                    assert home.evaluate("document.documentElement.scrollHeight <= innerHeight")
                if screenshots and (width, theme, enabled) in {
                        (1366, "light", False), (1366, "light", True), (320, "dark", False)}:
                    name = f"start-{width}-{'ready' if enabled else 'locked'}.png"
                    home.screenshot(path=str(screenshots / name), full_page=True)
            home.locator("#private").uncheck()
    home.set_viewport_size({"width": 1366, "height": 768})
    home.locator("#private").check()
    home.emulate_media(color_scheme="light", media="print")
    expect(home.locator("a:visible")).to_have_count(0)
    expect(home.locator(".print").first).to_contain_text(STUDENT)
    assert home.pdf(format="A4").startswith(b"%PDF")
    home.emulate_media(media="screen")
    _access(home, False)


def _launch(home, folder, action):
    with home.expect_popup() as event:
        home.locator(f'a[href="{action}"]').press("Enter")
    page = event.value
    page.wait_for_load_state()
    assert page.url == (folder / action).as_uri() and page.evaluate("window.opener === null")
    return page


def _actions(home, folder):
    # The keyboard reaches only the student links before acknowledgment.
    home.reload()
    _access(home, False)
    for selector in ('a[href="' + LAB + '"]', 'a[href="' + STUDENT + '"]', "#private"):
        home.keyboard.press("Tab")
        expect(home.locator(selector)).to_be_focused()
    home.keyboard.press("Space")
    _access(home, True)
    home.keyboard.press("Tab")
    expect(home.locator('#coach a').first).to_be_focused()
    home.reload()
    _access(home, False)

    lab = _launch(home, folder, LAB)
    expect(lab.locator("#source")).to_have_value("s = input()\nprint(s[:409] + '!' + s[410:])\n")
    lab.locator("#run").click()
    expect(lab.locator("#feedback")).to_contain_text("첫 차이 1행 410열", timeout=45000)
    expect(lab.locator("#actual mark")).to_have_text("!")
    expect(lab.locator("#expected mark")).to_have_text("가")
    lab.locator("#source").fill("s = input()\nprint(s)\n")
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("1 / 1 통과", timeout=45000)
    lab.close()

    home.locator("#private").check()
    coach = _launch(home, folder, COACH)
    expect(coach.locator("#mismatch")).to_be_visible()
    coach.locator('button[aria-controls="resolved"]').click()
    expect(coach.locator("#resolved")).to_contain_text("100점")
    coach.close()
    # A real tab switch is not guaranteed to change visibility in headless mode.
    home.evaluate("""() => {
        Object.defineProperty(document,'hidden',{value:true,configurable:true});
        document.dispatchEvent(new Event('visibilitychange'));
        delete document.hidden;
    }""")
    _access(home, False)
    for archive in (STUDENT, TEACHER):
        if archive == TEACHER:
            home.locator("#private").check()
        with home.expect_download() as event:
            home.locator(f'a[href="{archive}"]').click()
        saved = event.value
        assert saved.suggested_filename == Path(archive).name
        assert sha256(saved.path().read_bytes()).hexdigest() == INPUTS[archive]
        if archive == TEACHER:
            ready = folder / Path(TEACHER).name
            saved.save_as(ready)
            assert ready.stat().st_size == 10928
            home.locator("#private").check()
            editor = _launch(home, folder, EDITOR)
            expect(editor.locator("#title")).to_be_editable()
            editor.locator("#file").set_input_files(ready)
            expect(editor.locator("#saved")).to_contain_text("과제를 열었습니다")
            expect(editor.locator("#title")).to_have_value("문자열 한 줄을 그대로 출력하기")
            editor.locator("#title").fill("나의 첫 Python 실습")
            expect(editor.locator("#title")).to_have_value("나의 첫 Python 실습")
            editor.close()
        if archive == STUDENT:
            with ZipFile(saved.path()) as z:
                assert z.namelist() == ["Autograde-Python-Lab.html"]
                entry = Path(z.extract("Autograde-Python-Lab.html", folder))
            practice = home.context.new_page()
            practice.goto(entry.as_uri())
            expect(practice.locator("#source")).to_have_value("line = input()\n# 한 줄을 출력하세요.\n")
            practice.locator("#source").fill("line = input()\nprint(line)\n")
            practice.locator("#run").click()
            expect(practice.locator("#count")).to_have_text("1 / 1 통과", timeout=45000)
            practice.close()


def check(start, screenshots=None):
    if not __debug__:
        raise ValueError("Run with assertions enabled.")
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp).resolve() / "교수자 시연"
        _copy(start, folder)
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, browser.new_context(
            locale="ko-KR", offline=True, service_workers="block", accept_downloads=True
        ) as context:
            context.set_default_timeout(10000)
            context.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
            context.on("weberror", lambda _: errors.append("script"))
            context.on("console", lambda m: errors.append("CSP") if "Content Security Policy" in m.text else None)
            home = context.new_page()
            home.goto((folder / "START.html").as_uri())
            links = home.locator("a").evaluate_all("a => a.map(i => i.getAttribute('href'))")
            assert sorted(links) == sorted(set(INPUTS) - {NOTICES})
            expect(home.locator("#coach")).to_contain_text("과제 가져오기")
            _screen(home, screenshots)
            _actions(home, folder)
            assert not context.cookies() and not errors, errors
            assert not home.evaluate("localStorage.length || sessionStorage.length")
    print("Offline Chrome passed · keyboard, projector notice, 5 widths, both themes, print, "
          "2 Python labs, coaching, 2 verified ZIP downloads and editable teacher ZIP")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("start", type=Path)
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    check(options.start.resolve(strict=True), options.screenshots)
