"""Exercise the extracted faculty ZIP in offline Chrome, without a web server."""
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urljoin
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
try:
    from check_faculty_start import feedback, practice
    from scripts import build_cohort_portable as kit
finally:
    del sys.path[:2]

ZIP_SHA = "7174f2c23ff16001938b33f007e121f30a1ff1eca427c3d7de044fbc7cfe219c"


def exercise(ctx, root):
    start = (root / kit.START).as_uri()
    page = ctx.new_page()
    page.goto(start)
    expect(page.locator("html")).to_have_attribute("data-mode", "portable")
    expect(page.locator("footer")).to_contain_text("학생에게 이 폴더를 배포하지 마세요")
    for width in (320, 768, 1366):
        page.set_viewport_size(dict(width=width, height=820))
        expect(page.locator("#feedback-title")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    links = page.locator("a")
    expect(links).to_have_count(17)
    tested = set()
    for i in range(links.count()):
        link = links.nth(i)
        href = link.get_attribute("href")
        print(f"Checking {i + 1} · {href}")
        if link.get_attribute("download") is not None:
            with page.expect_download() as download:
                link.click()
            assert href == "Browser-Notices.zip"
            assert download.value.path().read_bytes() == (root / href).read_bytes()
        else:
            if link.get_attribute("target") == "_blank":
                with ctx.expect_page() as new:
                    link.click()
                tab = new.value
            else:
                link.click()
                tab = page
            tab.wait_for_url(urljoin(start, href))
            expect(tab.locator("body")).not_to_be_empty()
            if href == "practice.html":
                practice(tab)
            elif href == kit.GUIDE:
                expect(tab.locator("nav a")).to_have_count(7)
                feedback(tab)
            elif "#" in href:
                expect(tab.locator("#" + href.split("#")[1])).to_be_visible()
            if tab is page:
                page.goto(start)
            else:
                tab.close()
        tested.add(href)
    assert {"practice.html", kit.GUIDE, "Browser-Notices.zip"} <= tested


def check(archive):
    data = kit._read(archive, 24 << 20, ZIP_SHA)
    with TemporaryDirectory(prefix="교수자 실습 ") as folder, sync_playwright() as pw:
        root = Path(folder).resolve()
        with ZipFile(BytesIO(data)) as source:
            source.extractall(root)
        browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
        ctx = browser.new_context(offline=True)
        errors = []
        ctx.on("weberror", lambda err: errors.append(str(err.error)))
        ctx.on("request", lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        exercise(ctx, root)
        browser.close()
        assert not errors, errors
        print("PASS · 17 offline links, notices, Python 2/3 to 3/3, 40 vs 41, no network requests")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    check(parser.parse_args().archive)
