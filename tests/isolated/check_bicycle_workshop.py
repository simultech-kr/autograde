"""Exercise the complete offline professor workshop in headless Chrome.

Usage: python -IB tests/isolated/check_bicycle_workshop.py FILE.html --screenshots DIR
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.bicycle_workshop_inputs import INSTRUCTOR_SHA256, PAGE, PINS
finally:
    sys.path.pop(0)


DESKTOP = {"width": 1366, "height": 880}
ORIGINAL = "extra_minutes // 15"
CORRECTED = "(extra_minutes + 14) // 15"


def _layout(page, screenshots, name):
    """Allow scrolling inside editors, diffs and the photo, never across the document."""
    for width, height, theme in ((320, 720, "dark"), (375, 812, "light"),
                                 (768, 1024, "light"), (1366, 880, "light")):
        page.set_viewport_size({"width": width, "height": height})
        page.emulate_media(color_scheme=theme)
        page.mouse.move(0, 0)
        actual, available = page.evaluate("""() => {
          window.scrollTo(0, 0);
          const root = document.documentElement;
          return [Math.max(root.scrollWidth, document.body.scrollWidth), root.clientWidth];
        }""")
        assert actual <= available, f"{name} at {width}px overflows by {actual - available}px"
        if width == 320 and name == "start":
            page.screenshot(path=screenshots / "mobile.png", full_page=True, animations="disabled")
        if width == DESKTOP["width"]:
            page.screenshot(path=screenshots / f"{name}.png", full_page=name != "start", animations="disabled")


def _grade(page, number, score):
    get = page.locator
    get("#run").click()
    # Wait for a new record, not just a displayed score left over from a prior run.
    expect(get("#recordNumber")).to_have_text(str(number), timeout=75_000)
    expect(get("#historyCount")).to_have_text(str(number))
    expect(get("#score")).to_be_visible()
    expect(get("#score")).to_have_text(str(score))
    expect(get("#stop")).to_be_hidden()
    expect(get("#source")).to_be_editable()
    expect(get("#dirty")).to_be_hidden()
    expect(get("iframe")).to_have_count(0)
    cases = get("#publicCases button")
    expect(cases).to_have_count(3)
    assert cases.evaluate_all("buttons => buttons.map(b => b.dataset.state)") == [
        "pass", "pass", "fail" if score == 60 else "pass"
    ]
    assert get("#feedback").inner_text().strip(), "Expected guidance after grading"


def _private_results(page):
    get = page.locator
    rows = get("#privateCases [data-state]")
    get("#openPrivate").click()
    expect(get("#privateCheck")).not_to_be_checked()
    expect(get("#viewPrivate")).to_be_disabled()
    expect(rows).to_have_count(0)
    get("#privateCheck").check()
    get("#viewPrivate").click()
    expect(rows).to_have_count(2)
    for index, state in enumerate(("fail", "pass")):
        expect(rows.nth(index)).to_be_visible()
        expect(rows.nth(index)).to_have_attribute("data-state", state)
    get("#privateClose").click()
    expect(get("#popup")).to_be_hidden()
    expect(get("#privateCases")).to_have_count(0)
    expect(get("#recordNumber")).to_have_text("1")


def _download(page, selector, expected, filename=None):
    with page.expect_download(timeout=15_000) as event:
        page.locator(selector).click()
    download = event.value
    try:
        assert download.failure() is None, f"Download failed for {selector}"
        if filename:
            assert download.suggested_filename == filename
        else:
            assert download.suggested_filename.lower().endswith(".zip")
        data = download.path().read_bytes()
        assert sha256(data).hexdigest() == expected, f"Unexpected bytes from {selector}"
        return data
    finally:
        download.delete()


def _student_handoff(browser, archive, partial, corrected, screenshots):
    # Use only the actual downloaded public archive, separate from the instructor context.
    with ZipFile(BytesIO(archive)) as zf, TemporaryDirectory() as work:
        assert zf.namelist() == [PAGE]
        file = Path(work) / PAGE
        file.write_bytes(zf.read(PAGE))
        assert sha256(file.read_bytes()).hexdigest() == PINS["student/practice.html"]
        context = browser.new_context(offline=True, service_workers="block", viewport=DESKTOP,
                                      color_scheme="light", accept_downloads=True)
        try:
            errors = []
            context.on("request", lambda req: errors.append("network") if req.url.startswith(
                ("http:", "https:", "ws:", "wss:")) else None)
            page = context.new_page()
            page.on("pageerror", lambda exc: errors.append(str(exc)[:160]))
            page.on("websocket", lambda ws: errors.append("websocket"))
            page.goto(file.as_uri())
            get = page.locator
            expect(get("#source")).to_be_editable()
            assert "TODO" in get("#source").input_value()
            for code, expected in ((None, 0), (partial, 2), (corrected, 3)):
                if code:
                    get("#source").fill(code)
                get("#run").click()
                expect(get("#count")).to_have_text(f"{expected} / 3 통과", timeout=60_000)
            expect(get("#feedback")).to_contain_text("아직 제출되지 않았습니다")
            expect(get("#status")).to_contain_text("이전 최고 2 / 3")
            page.screenshot(path=screenshots / "student.png", full_page=True, animations="disabled")
            get("#export").click()
            expect(get("#modal")).to_contain_text("공용")
            _download(page, '#buttons button:text-is("파일 저장")', PINS["instructor-only/2-100.py"], "main.py")
            page.get_by_role("button", name="파일 확인했어요").click()
            assert not errors, errors
        finally:
            context.close()


def _materials(page, screenshots, downloads):
    get = page.locator
    get('[data-panel="materials"]').click()
    expect(get("#materials")).to_be_visible()
    student = _download(page, "#studentZip", PINS["student/practice.zip"])
    get("#instructorZip").click()
    expect(get("#privateCheck")).not_to_be_checked()
    expect(get("#savePrivate")).to_be_disabled()
    assert len(downloads) == 2, "Instructor ZIP started before confirmation"
    get("#privateCheck").check()
    expect(get("#savePrivate")).to_be_enabled()
    _download(page, "#savePrivate", INSTRUCTOR_SHA256)
    if get("#popup").is_visible():
        get("#dismiss").click()
    assert len(downloads) == 3, "Expected one code file and two ZIP downloads"

    images = set()
    photo = get("#portalPhoto")
    for key in ("queue", "improvement", "teacher"):
        button = get(f'#evidence [data-photo="{key}"]')
        if key != "queue":
            button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(get('#evidence [aria-pressed="true"]')).to_have_count(1)
        expect(photo).to_be_visible()
        photo.evaluate("image => image.decode()")
        assert photo.evaluate("image => image.naturalWidth > 0 && image.naturalHeight > 0 && image.alt.trim() !== ''")
        src = photo.get_attribute("src")
        assert src and src.startswith("data:image/"), "Portal evidence must use embedded images"
        images.add(sha256(src.encode()).hexdigest())
        assert get("#explain").inner_text().strip(), "Missing image caption"
    assert len(images) == 3, "Each portal selection should load a different image"
    _layout(page, screenshots, "materials")
    return student


def _try_inputs(page, screenshots):
    """Custom cases must use the new source without updating the last graded score."""
    get = page.locator
    get("#concept").click()
    expect(get("#minutes")).to_have_value("40")
    for invalid in ("0", "1441", "2.5", "", "1e2"):
        get("#minutes").fill(invalid)
        get("#runTrial").click()
        expect(get("#minutes")).to_have_attribute("aria-invalid", "true")
        expect(get("iframe")).to_have_count(0)
    for minutes, expected in ((40, 700), (41, 1400), (1, 0), (1440, 4200)):
        if minutes in (40, 41):
            get(f'#modalBody button[value="{minutes}"]').click()
        else:
            get("#minutes").fill(str(minutes))
        expect(get("#tryResult")).to_be_empty()
        get("#runTrial").click()
        expect(get("#tryResult .guide")).to_be_visible(timeout=16_000)
        assert get("#tryResult pre").all_text_contents() == [str(minutes), str(expected), str(expected)]
        if minutes == 41:
            page.screenshot(path=screenshots / "input.png", animations="disabled")
    get("#dismiss").click()
    expect(get("#score")).to_have_text("60")
    expect(get("#historyCount")).to_have_text("1")
    expect(get("#dirty")).to_be_visible()


def exercise(page, screenshots, downloads):
    get = page.locator
    source = get("#source")
    expect(source).to_be_editable()
    expect(get("#prediction")).to_be_visible()
    expect(get("#run")).to_be_in_viewport()
    expect(get("#historyCount")).to_have_text("0")
    initial = source.input_value()
    assert sha256(initial.encode()).hexdigest() == PINS["instructor-only/1-60.py"]
    _layout(page, screenshots, "start")

    get("#tryInput").click()
    get("#minutes").press("Enter")
    expect(get("#tryResult .notice")).to_be_visible(timeout=16_000)
    assert get("#tryResult pre").all_text_contents() == ["26", "700", "0"]
    page.keyboard.press("Escape")
    expect(get("#historyCount")).to_have_text("0")

    choice = get('[data-choice="700"]')
    guess = get("#guess").inner_text()
    choice.click()
    expect(choice).to_have_attribute("aria-pressed", "true")
    expect(get("#guess")).not_to_have_text(guess)
    _grade(page, 1, 60)
    _layout(page, screenshots, "result")
    _private_results(page)
    get("#locate").click()
    expect(source).to_be_focused()
    assert source.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == ORIGINAL
    get("#repair").click()
    get("#applyRepair").click()
    expect(get("#dirty")).to_be_visible()
    expect(get("#score")).to_have_text("60")
    expect(get("#recordNumber")).to_have_text("1")
    corrected = initial.replace(ORIGINAL, CORRECTED)
    expect(source).to_have_value(corrected)
    assert sha256(corrected.encode()).hexdigest() == PINS["instructor-only/2-100.py"]
    _try_inputs(page, screenshots)

    _grade(page, 2, 100)
    expect(get("#best")).to_contain_text("60")
    _download(page, "#saveCode", sha256(source.input_value().encode()).hexdigest(), "main.py")
    get("#compareNow").click()
    expect(get("#history")).to_be_visible()
    expect(get("#delta")).to_contain_text("+40")
    expect(get("#before .minus")).to_contain_text(ORIGINAL)
    expect(get("#after .plus")).to_contain_text(CORRECTED)
    _layout(page, screenshots, "compare")

    get('[data-panel="work"]').click()
    source.fill("while True:\n    pass\n")
    get("#tryInput").click()
    get("#runTrial").click()
    expect(get("iframe")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(get("iframe")).to_have_count(0)
    get("#run").click()
    expect(get("#stop")).to_be_visible()
    expect(get("iframe")).to_have_count(1)
    get("#stop").click()
    expect(get("#stop")).to_be_hidden()
    expect(get("iframe")).to_have_count(0)
    expect(source).to_be_editable()
    expect(get("#historyCount")).to_have_text("2")
    expect(get("#recordNumber")).to_have_text("2")
    source.fill(corrected)
    _grade(page, 3, 100)
    expect(get("#best")).to_contain_text("100")

    student = _materials(page, screenshots, downloads)
    get("#reset").click()
    get("#confirmReset").click()
    expect(get("#prediction")).to_be_visible()
    expect(get("#results")).to_be_hidden()
    expect(get("#historyCount")).to_have_text("0")
    expect(get('[data-choice][aria-pressed="true"]')).to_have_count(0)
    expect(source).to_have_value(initial)
    expect(source).to_be_editable()
    expect(get("#privateCases")).to_have_count(0)
    expect(get("iframe")).to_have_count(0)
    assert page.evaluate("!localStorage.length && !sessionStorage.length"), "Workshop state persisted"
    _student_handoff(page.context.browser, student, initial, corrected, screenshots)


def verify(html, screenshots):
    if not __debug__:
        raise RuntimeError("Run the checks without -O")
    if not html.is_file() or html.suffix.lower() != ".html":
        raise ValueError("Specify the local professor workshop HTML file")
    screenshots.mkdir(parents=True, exist_ok=True)
    errors, downloads = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True,
                                                     headless=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", viewport=DESKTOP,
                                      color_scheme="light", reduced_motion="reduce", accept_downloads=True)
        context.on("request", lambda r: errors.append("network request")
                   if r.url.startswith(("http:", "https:", "ws:", "wss:")) else None)
        context.on("console", lambda msg: errors.append("console error: " + msg.text[:160])
                   if msg.type == "error" else None)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append("page error: " + str(error)[:160]))
        page.on("websocket", lambda ws: errors.append("websocket"))
        page.on("download", lambda download: downloads.append(download.suggested_filename))
        page.goto(html.resolve().as_uri())
        try:
            exercise(page, screenshots, downloads)
        except Exception as exc:
            raise AssertionError(f"Workshop flow failed. Browser diagnostics: {errors}") from exc
        finally:
            context.close()
        assert not errors, errors
        print(json.dumps(dict(status="PASS", chrome=browser.version, offline=True, scores=[60, 100, 100],
                              instructor_downloads=len(downloads), screenshots=7, widths=[320, 375, 768, 1366],
                              student_public_checks=[0, 2, 3], student_main_py=True,
                              custom_inputs=5, rejected_inputs=5,
                              portal_images=3, errors=errors)))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--screenshots", type=Path, required=True)
    args = parser.parse_args()
    verify(args.html, args.screenshots)
