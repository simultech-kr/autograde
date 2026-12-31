"""Inspect the actual offline review and all named teaching screens in Chrome."""
import argparse
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import inspect_teaching_runtime as runtime
finally:
    sys.path.pop(0)


def download(page, selector):
    # Pace individual checks. The bulk button is a single download for recipients.
    page.wait_for_timeout(220)
    with page.expect_download(timeout=6000) as event:
        page.locator(selector).click()
    return event.value.path().read_bytes()


def check(root, evidence, release=runtime.RELEASE):
    runtime.run(root, evidence, check=True, release=release)
    report, texts = runtime.inspect(root, release)
    # The evidence HTML may be opened only after checking the complete review.
    page_bytes = runtime.render(report, texts)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        home = Path(tmp).resolve()
        start = home / "START.html"
        start.write_bytes(page_bytes)
        chrome = pw.chromium.launch(channel="chrome")
        context = chrome.new_context(offline=True, service_workers="block")
        errors = []
        context.set_default_timeout(5000)
        context.on("weberror", lambda event: errors.append(str(event.error)))
        context.on("request", lambda req: errors.append(req.url) if req.url.startswith("http") else None)
        page = context.new_page()
        page.goto(start.as_uri())
        assert page.title().endswith(release)
        expect(page.locator("a[download$='.zip']")).to_have_attribute(
            "download", f"Autograde-Browser-Notices-{release}.zip")
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 870})
                page.locator("details").evaluate_all("nodes=>nodes.forEach(n=>n.open=true)")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        zipped = download(page, "a[download$='.zip']")
        assert zipped == runtime.portal.notice_bundle(texts)
        with ZipFile(BytesIO(zipped)) as bundle:
            assert len(bundle.namelist()) == 15 and sorted(bundle.namelist()) == sorted(texts)
            assert all(bundle.read(name) == value for name, value in texts.items())
        for name, data in texts.items():
            assert download(page, f'a[download="{Path(name).name}"]') == data

        for _, path, _, marker, raw in runtime.teaching_pages(root, release):
            notices = runtime.portal.block(raw, marker)["notices"]
            source = home / Path(path).name
            source.write_bytes(raw)
            page.goto(source.as_uri())
            if marker == "data":
                page.locator("#guide").click()
                page.get_by_text("실행 환경과 오픈소스 고지", exact=True).click()
                listing = page.locator("details[open] pre")
                prefix = ""
            elif path == "practice.html":
                page.locator("button#credits").click()
                listing = page.locator("#notices pre")
                prefix = "\n"
            elif marker == "runtime":
                page.locator("#studio-check").click()
                page.locator("#studio-notices > summary").click()
                listing = page.locator("#studio-credits pre")
                prefix = "\n\n"
            else:
                page.locator("#credits > summary").click()
                listing = page.locator("#credits pre")
                prefix = "\n"
            expect(listing).to_have_count(14)
            if prefix:
                for item in listing.locator("..").locator("summary").all():
                    item.click()
            for index, row in enumerate(notices):
                box = listing.nth(index)
                expect(box).to_be_visible()
                original = texts[report["notices"][index]["path"]].decode()
                assert box.text_content() == (row["url"] + prefix if prefix else "") + original
        assert not errors, errors
        print(f"Chrome {chrome.version} · 8 layouts · 16 downloads · 4 screens × 14 texts · 0 HTTP requests")
        chrome.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=runtime.APPROVED_EDITIONS, default=runtime.RELEASE)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    args = parser.parse_args()
    check(args.handoff, args.review, args.release)
