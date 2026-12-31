"""Open the exact delivered ZIP on an offline Mac and follow both live preview paths."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ARCHIVE = "db4b411812c13ad00427a90a0184ff765c86a95ea456b99ef80c14a9a75c3b60"
STATIC = "a96d00384fa5425a05e0741a6bae688b1aa16d51805ea1d2fd7aaa3cc9a5beb3"


def verify(root, evidence, digest=ARCHIVE):
    failures = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser, browser.new_context(
            offline=True, accept_downloads=True, locale="ko-KR", service_workers="block") as ctx:
        page = ctx.new_page()
        page.on("pageerror", lambda _: failures.append("script"))
        page.on("console", lambda msg: failures.append("console") if msg.type == "error" else None)
        ctx.on("request", lambda r: failures.append("request") if not (
            r.url.startswith(root.as_uri() + "/") or
            r.resource_type == "script" and re.fullmatch("blob:null/[0-9a-f-]{36}", r.url)) else None)
        page.goto((root / "START.html").as_uri())
        for anchor in page.locator("a").all():
            dest = (root / anchor.get_attribute("href").split("#")[0]).resolve(strict=True)
            assert dest.is_file() and dest.is_relative_to(root)
        for width in (320, 375, 768, 1366):
            page.set_viewport_size(dict(width=width, height=900))
            page.emulate_media(color_scheme="dark" if width == 375 else "light")
            for details in page.locator("details").all():
                if not details.evaluate("e => e.open"):
                    details.locator("summary").click()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=evidence / f"demo-{width}.png", full_page=True)
        links = page.locator("a[download]")
        expect(links).to_have_count(2)
        for link in links.all():
            with page.expect_download() as event:
                link.click()
            file = root / link.get_attribute("href")
            assert file.name == event.value.suggested_filename
            with file.open("rb") as a, event.value.path().open("rb") as b:
                assert file_digest(a, "sha256").digest() == file_digest(b, "sha256").digest()
        if digest == STATIC:
            expect(page.locator("header")).to_contain_text("10.49.4")
            expect(page.locator("main")).to_contain_text("AutogradeTrial-1049-4")
            page.locator('[href="workshop/START.html#runtime-notices"]').click()
            page.locator("#runtime-notices > summary").click()
            expect(page.locator("#runtime-notices > details")).to_have_count(14)
            expect(page.locator("#runtime-notices > a")).to_be_visible()
            page.get_by_role("link", name="Mac 시연 안내", exact=False).click()
            for region in ("banner", "contentinfo"):
                page.locator('[href="workshop/case-review.html"]').click()
                page.get_by_role(region).get_by_role("link", name="시연 홈", exact=False).click()
                page.get_by_role("link", name="Mac 시연 안내", exact=False).click()
        page.locator('[href="workshop/lesson.html#history"]').click()
        expect(page.locator("#attempt")).to_be_visible()
        page.go_back()
        page.locator('[href="workshop/lesson.html"]').click()
        expect(page.locator("#code")).to_be_visible()
        page.locator("#run").click()
        expect(page.locator("#progress")).to_contain_text("2/3", timeout=16000)
        assert not failures, failures
        return dict(archive_sha256=digest, synthetic=True, offline_chrome=browser.version, passed=True,
                    checked_downloads=2, external_requests=0, widths=[320, 375, 768, 1366], production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    opts = parser.parse_args()
    with TemporaryDirectory() as directory, opts.archive.open("rb") as buf:
        digest = file_digest(buf, "sha256").hexdigest()
        if not __debug__ or digest not in (ARCHIVE, STATIC):
            parser.error("Expected the verified professor package and Python assertions enabled")
        opts.evidence.mkdir(mode=0o700)
        with ZipFile(buf) as bundle:
            bundle.extractall(directory)
        result = verify(Path(directory).resolve(), opts.evidence, digest)
        (opts.evidence / "demo.json").write_text(json.dumps(result, indent=2) + "\n")
        print(result)
