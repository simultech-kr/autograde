"""Exercise the actual offline classroom preview, including Python, in Chrome."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
NOTICE_ZIP = "Autograde-Python-Notices.zip"
NOTICE_DIGEST = "40ce3caf1d297a8a29604deb964316e51974e7854255a734b8f90f01e1f951ff"


def inspect_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for selector in ("#code", ".grid", "#checks", "#minutes"):
        assert page.locator(selector).first.evaluate("el => el.scrollWidth <= el.clientWidth + 1 || el.tagName === 'TBODY'")


def readiness(page):
    get = page.locator
    expect(get("#run")).to_be_enabled()
    assert len(page.frames) == 1
    assert not page.evaluate("window.localStorage.length || window.sessionStorage.length")


def notice_panel(page, selector, notices, *, include_url):
    """Open every disclosure on a narrow screen and compare unnormalized text."""
    page.set_viewport_size({"width": 320, "height": 820})
    assert not page.evaluate("navigator.onLine")
    summary = page.locator(f"{selector} > summary")
    entries = page.locator(f"{selector} > details")
    summary.click()
    expect(entries).to_have_count(14)
    for index, notice in enumerate(notices):
        entry = entries.nth(index)
        title = entry.locator(":scope > summary")
        text = entry.locator(":scope > pre")
        assert title.text_content() == notice["title"]
        title.click()
        expect(text).to_be_visible()
        prefix = notice["url"] + "\n" if include_url else ""
        # Exact whitespace matters, including the leading newline in bzip2.
        assert text.text_content() == prefix + notice["text"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        title.click()
        expect(text).not_to_be_visible()


def download_notices(page, files):
    link = page.locator(f'#runtime-notices > a[download="{NOTICE_ZIP}"]')
    with page.expect_download() as event:
        link.click()
    download = event.value
    assert download.suggested_filename == NOTICE_ZIP
    path = download.path()
    with ZipFile(path) as archive:
        assert sorted(archive.namelist()) == sorted(files)
        for name, expected in files.items():
            assert archive.getinfo(name).file_size == len(expected)
            assert archive.read(name) == expected
    return sha256(path.read_bytes()).hexdigest()


def exercise(page, directory, evidence, notices, files):
    get = page.locator
    go = get("nav button")
    page.goto((directory / "START.html").as_uri())
    notice_panel(page, "#runtime-notices", notices, include_url=False)
    zip_digest = download_notices(page, files)
    get("#runtime-notices > summary").click()
    page.set_viewport_size({"width": 1366, "height": 820})
    page.get_by_role("link", name="Python 코드 직접 실행하기", exact=False).click()
    readiness(page)
    notice_panel(page, "#credits", notices, include_url=True)
    get("#credits > summary").click()
    page.set_viewport_size({"width": 1366, "height": 820})
    page.evaluate("window.scrollTo(0, 0)")
    inspect_layout(page)
    expect(get("#duration")).to_have_value("41")
    editor = get("#code")
    original = editor.input_value()
    assert "blocks = extra // 10" in original
    editor.press("ArrowRight")
    expect(get("#counter")).to_have_text("1 / 5")
    get("#run").click()
    expect(get("#status")).to_have_text("2 / 3 통과")
    expect(get("#hint")).to_contain_text("31분")
    expect(get("#custom")).to_have_text("500원")
    expect(get("#right")).to_have_text("1,000원")
    readiness(page)
    page.screenshot(path=evidence / "first.png", full_page=True)
    get("#minutes button").nth(2).click()
    expect(get("#duration")).to_have_value("40")
    expect(get("#custom")).to_have_text("—")
    get("#duration").press("Enter")
    expect(get("#status")).to_have_text("2 / 3 통과")
    expect(get("#custom")).to_have_text("500원")
    expect(get("#right")).to_have_text("500원")
    get("#minutes button").nth(3).click()
    get("#apply").click()
    revised = editor.input_value()
    assert "extra % 10" in revised
    expect(get("#checks")).not_to_contain_text("통과")
    editor.press("Control+Enter")
    expect(get("#status")).to_have_text("3 / 3 통과")
    expect(get("#custom")).to_have_text("1,000원")
    expect(get("#progress")).to_contain_text("이전 최고 2/3")
    get("#original").click()
    expect(get("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    go.nth(1).click()
    expect(get("section:visible")).to_contain_text("모의 수업 기록")
    go.nth(2).click()
    expect(get("#latest")).to_have_text("60점")
    expect(get("#before")).to_have_text("100점")
    go.nth(3).click()
    expect(get("#case-feedback > div:visible")).to_contain_text("학생 힌트")
    go.nth(4).click()
    expect(get("#policy")).to_have_text("60점")
    get("#basis button").last.click()
    expect(get("#policy")).to_have_text("100점")
    go.first.click()
    expect(editor).to_have_value(revised)
    for n in ("0", "1441", "abc"):
        get("#duration").fill(n)
        get("#run").click()
        expect(get("#duration")).to_be_focused()
        expect(get("#duration")).to_have_attribute("aria-invalid", "true")
        readiness(page)
    get("#duration").fill("1440")
    get("#run").click()
    expect(get("#custom")).to_have_text("3,000원")
    # A program can pass all public cases and fail the independently chosen input.
    editor.fill("n = int(input())\nprint({30:0, 50:1000, 31:500}.get(n, 0))")
    get("#run").click()
    expect(get("#status")).to_have_text("3 / 3 통과")
    expect(get("#hint")).to_contain_text("1440분")
    expect(get("#custom")).to_have_text("0원")
    editor.fill("print(")
    get("#run").click()
    expect(get("#status")).to_have_text("0 / 3 통과")
    expect(get("#hint")).to_contain_text("1행")
    editor.fill("print('<b>sample</b>')")
    get("#run").click()
    expect(get("#checks")).to_contain_text("<b>sample</b>")
    assert not get("#checks b").count()
    page.once("dialog", lambda d: d.dismiss())
    get("#restart").click()
    assert "sample" in editor.input_value()
    editor.fill("while True: pass")
    get("#run").click()
    get("#stop").click()
    expect(get("#status")).to_have_text("실행 중지")
    readiness(page)
    get("#run").click()
    go.nth(2).click()
    go.first.click()
    expect(get("#status")).to_have_text("실행 중지")
    readiness(page)
    page.once("dialog", lambda d: d.accept())
    get("#restart").click()
    expect(editor).to_have_value(original)
    expect(get("#status")).to_have_text("실행 전")
    get("#minutes button").nth(3).click()
    for width in (1366, 768, 375, 320):
        page.set_viewport_size({"width": width, "height": 820})
        for theme in ("dark", "light"):
            page.emulate_media(color_scheme=theme)
            inspect_layout(page)
            if width == 375 and theme == "dark":
                get("#mobile-run").click()
                expect(get("#status")).to_have_text("2 / 3 통과")
                page.screenshot(path=evidence / "phone.png", full_page=True)
    editor.fill("print('temporary')")
    page.get_by_role("link", name="시연 홈", exact=False).click()
    page.go_back()
    expect(editor).to_have_value(original)
    readiness(page)
    page.get_by_role("link", name="시연 홈", exact=False).click()
    page.locator('[href="lesson.html#history"]').click()
    expect(get("#counter")).to_have_text("3 / 5")
    page.get_by_role("link", name="시연 홈", exact=False).click()
    page.locator('[href="classroom-20.html"]').click()
    expect(get("h1")).to_have_text("모의 수업 통과")
    page.get_by_role("link", name="시연 홈", exact=False).click()
    return zip_digest


def check(archive, screens, record, lab, evidence, case_review=None):
    sys.path.insert(0, str(ROOT))
    try:
        from scripts.build_python_showcase import pages
        from scripts import inspect_portal_runtime as audit
    finally:
        sys.path.pop(0)
    approved = pages(screens, record, lab=lab, institution=True, case_review=case_review)
    evidence.mkdir(mode=0o700)
    failures = []
    with tempfile.TemporaryDirectory() as tmp, ZipFile(archive) as package:
        folder = Path(tmp).resolve()
        assert sorted(package.namelist()) == sorted(approved)
        for key, expected in approved.items():
            assert package.read(key) == expected
            (folder / key).write_bytes(expected)
        # Compare the delivered payload independently of its page builder.
        runtime = audit.block(package.read("lesson.html"), "lab-data")
        audit.NOTICES["verify_runtime"](runtime)
        notices = runtime["notices"]
        assert len(notices) == 14 and audit.canonical(notices) == NOTICE_DIGEST
        _, files = audit.notice_files(notices)
        assert len(files) == 14
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            context = browser.new_context(offline=True, service_workers="block", viewport={"width": 1366, "height": 820})
            page = context.new_page()
            page.on("pageerror", lambda exc: failures.append(type(exc).__name__))
            page.on("request", lambda r: failures.append("external request") if r.url.startswith(("http:", "https:")) else None)
            expect.set_options(timeout=16_000)
            page.set_default_timeout(16_000)
            zip_digest = exercise(page, folder, evidence, notices, files)
            if case_review is not None:
                page.locator('[href="case-review.html"]').click()
                details = page.locator("main > details")
                expect(details.locator("section").first).not_to_be_visible()
                details.locator("summary").first.click()
                details.locator("details > summary").click()
                expect(details).to_contain_text("수정 전 0.1점 → 수정 후 0.3점")
                assert page.evaluate("document.images.length===3 && [...document.images].every(i=>i.naturalWidth>0)")
                for width in (1280, 375, 320):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.emulate_media(color_scheme="light" if width == 1280 else "dark")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    page.screenshot(path=evidence / f"review-{width}.png", full_page=True)
                page.locator("footer a").last.click()
                expect(page.locator("h1")).to_have_text("모의 수업 통과")
                page.get_by_role("link", name="시연 홈", exact=False).click()
                expect(page.locator('[href="case-review.html"]')).to_be_visible()
            browser.close()
    assert failures == [], failures
    result = dict(synthetic=True, offline=True, release_approval=False, archive_sha256=sha256(archive.read_bytes()).hexdigest(),
                  widths=[1366, 768, 375, 320], themes=["light", "dark"], public_passes=[2, 3],
                  selected_41=[500, 1000], cancellation=True, history_and_settlement=True, cleared_on_exit=True)
    if case_review is not None:
        result["instructor_review_widths"] = [1280, 375, 320]
    result.update(notices=14, notices_sha256=NOTICE_DIGEST, notice_panels_width=320,
                  notice_zip_sha256=zip_digest)
    (evidence / "check.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("archive", "screens", "record", "lab", "evidence"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--case-review", type=Path)
    check(**vars(parser.parse_args()))
