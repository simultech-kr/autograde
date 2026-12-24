"""Exercise the self-contained Python faculty tryout in offline Chrome with synthetic code."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


WIDTHS = (1366, 768, 375, 320)
PARTIAL = re.compile(r"2\s*/\s*3")
FULL = re.compile(r"3\s*/\s*3")


def _snapshot(page, pictures, width, stage):
    page.evaluate("window.scrollTo(0, 0)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), (width, stage)
    assert page.evaluate("Array.from(document.images).every(img => img.complete && img.naturalWidth > 0)")
    page.screenshot(path=pictures / f"{stage}-{width}.png", full_page=True)


def _idle(page):
    expect(page.locator("#run")).to_be_enabled()
    expect(page.locator("iframe")).to_have_count(0)
    assert not page.evaluate("localStorage.length || sessionStorage.length")
    assert not page.evaluate("async () => (await indexedDB.databases()).length")


def _exercise(page, folder, pictures, width):
    get = page.locator
    editor = get("#source")
    starter = editor.input_value()
    assert "blocks = extra_minutes // 10" in starter
    assert editor.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
    history = get("#history")
    expect(history).not_to_contain_text(PARTIAL)
    expect(history).not_to_contain_text(FULL)
    get("#run").click()
    expect(get("#result")).to_contain_text(PARTIAL, timeout=35_000)
    expect(get("#cases")).to_contain_text("31")
    expect(get("#cases")).to_contain_text("500")
    expect(get("#cases")).to_contain_text(re.compile("올림|구간|나머지|확인|무료|추가"))
    expect(history).to_contain_text(PARTIAL)
    expect(get("#apply")).to_be_visible()
    _idle(page)
    _snapshot(page, pictures, width, "hint")

    get("#apply").click()
    corrected = editor.input_value()
    assert "(extra_minutes + 9) // 10" in corrected
    assert editor.evaluate("node=>node.scrollWidth <= node.clientWidth + 1")
    expect(get("#more")).to_contain_text("11분이면 2구간")
    expect(get("#result")).not_to_contain_text(PARTIAL)
    expect(get("#result")).not_to_contain_text(FULL)
    expect(history).to_contain_text(PARTIAL)
    get("#run").click()
    expect(get("#result")).to_contain_text(FULL, timeout=35_000)
    expect(history).to_contain_text(PARTIAL)
    expect(history).to_contain_text(FULL)
    _idle(page)
    _snapshot(page, pictures, width, "corrected")

    with page.expect_download() as pending:
        get("#save").click()
    download = pending.value
    assert download.suggested_filename == "main.py"
    saved = folder / str(width) / "main.py"
    saved.parent.mkdir()
    download.save_as(saved)
    assert download.failure() is None and saved.read_bytes() == corrected.encode("utf-8")

    get("#restore").click()
    expect(get("#confirm-restore")).to_be_visible()
    expect(editor).to_have_value(corrected)
    get("#confirm-restore").click()
    expect(editor).to_have_value(starter)
    expect(history).not_to_contain_text(PARTIAL)
    expect(history).not_to_contain_text(FULL)
    expect(get("#result")).not_to_contain_text(FULL)

    picker = get("#file")
    picker.set_input_files(saved)
    expect(get("#confirm-import")).to_be_visible()
    expect(editor).to_have_value(starter)
    preview = get("#preview")
    expect(preview).to_be_visible()
    assert preview.evaluate("node => node.value ?? node.textContent") == corrected
    get("#confirm-import").click()
    expect(editor).to_have_value(corrected)
    expect(history).not_to_contain_text(FULL)
    get("#run").click()
    expect(get("#result")).to_contain_text(FULL, timeout=35_000)
    expect(history).to_contain_text(FULL)
    _idle(page)

    picker.set_input_files({"name": "main.py", "mimeType": "text/x-python", "buffer": b"print(1)\x00\n"})
    expect(get("#file-error")).to_be_visible()
    expect(get("#file-error")).to_have_attribute("role", "alert")
    expect(get("#file-error")).not_to_be_empty()
    expect(get("#confirm-import")).not_to_be_visible()
    expect(editor).to_have_value(corrected)
    expect(history).to_contain_text(FULL)

    editor.fill("while True:\n    pass\n")
    expect(get("#result")).not_to_contain_text(FULL)
    get("#run").click()
    expect(get("#stop")).to_be_enabled()
    get("#stop").click()
    _idle(page)
    expect(get("#result")).not_to_contain_text(FULL)
    editor.fill(corrected + "\n# transient exercise\n")
    page.reload()
    expect(editor).to_have_value(starter)
    expect(history).not_to_contain_text(PARTIAL)
    expect(history).not_to_contain_text(FULL)
    expect(get("#confirm-import")).not_to_be_visible()
    assert picker.evaluate("node => node.files.length") == 0
    _idle(page)


def run(path: Path, pictures: Path):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    path = path.resolve(strict=True)
    pictures.mkdir(mode=0o700, parents=True, exist_ok=False)
    uri = path.as_uri()
    problems = []
    with TemporaryDirectory() as directory, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        for width in WIDTHS:
            context = browser.new_context(offline=True, accept_downloads=True, service_workers="block",
                                          locale="ko-KR", viewport={"width": width, "height": 850},
                                          color_scheme="dark" if width == 320 else "light")
            context.set_default_timeout(7000)
            context.on("request", lambda req: problems.append("external request")
                       if req.url != uri and not req.url.startswith(("blob:", "data:", "about:srcdoc")) else None)
            context.on("weberror", lambda _: problems.append("script error"))
            page = context.new_page()
            page.on("websocket", lambda _: problems.append("socket"))
            page.goto(uri)
            assert not page.evaluate("navigator.onLine")
            expect(page.locator("#source")).to_be_editable()
            _idle(page)
            _snapshot(page, pictures, width, "start")
            notices = page.locator("#notices")
            expect(notices.locator("details")).to_have_count(14)
            if not notices.evaluate("node => node.open"):
                notices.locator(":scope > summary").click()
            expect(notices.locator("details").last).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            notices.locator(":scope > summary").click()

            page.locator("#open-record").click()
            record = page.locator("#record")
            expect(record).to_be_visible()
            assert record.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
            page.locator("#close-record").click()
            expect(record).not_to_be_visible()
            _idle(page)
            if width in (1366, 320):
                _exercise(page, Path(directory), pictures, width)
            assert page.url == uri and context.pages == [page]
            assert not context.cookies()
            context.close()
            assert not problems, problems
        return dict(schema="autograde.python-tryout-check.v1", passed=True, synthetic=True, offline=True,
                    sha256=sha256(path.read_bytes()).hexdigest(), chrome=browser.version, widths=WIDTHS,
                    execution_widths=[1366, 320], example_passes=[2, 3, 3], total_cases=3, notices=14,
                    downloads=2, invalid_files_rejected=2, stop_and_reload=True, external_requests=0,
                    production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Check a local Python tryout and save synthetic screenshots.")
    parser.add_argument("page", type=Path)
    parser.add_argument("pictures", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.page, args.pictures), sort_keys=True))
