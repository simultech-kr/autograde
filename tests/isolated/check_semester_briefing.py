"""Exercise the actual professor ZIP in an isolated offline browser, including the Python VM."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import build_semester_briefing as brief


def verify(archive, screens=None, *, semester=False):
    with TemporaryDirectory() as d, sync_playwright() as playwright:
        root = Path(d)
        with ZipFile(archive) as package:
            assert package.namelist() == [brief.START, brief.PREVIEW, brief.STUDENT]
            for info in package.infolist():
                assert info.file_size < 24 << 20 and info.compress_type == 0
                path = root / info.filename
                path.write_bytes(package.read(info))
                if info.filename != brief.START:
                    brief.verified(path, semester=semester)
                else:
                    assert sha256(path.read_bytes()).hexdigest() == (SEMESTER_SHA if semester else START_SHA)
        browser = playwright.chromium.launch(channel="chrome")
        context = browser.new_context(offline=True, locale="ko-KR")
        errors, remote = [], []
        context.on("request", lambda r: remote.append(r.url) if r.url.startswith(("https:", "http:")) else None)
        context.on("weberror", lambda e: errors.append(str(e.error)))
        page = context.new_page()
        page.goto((root / brief.START).as_uri())
        assert page.locator("img").count() == (4 if semester else 3)
        if semester:
            expect(page.locator("footer")).to_contain_text("R10.22")
            expect(page.locator("h3")).to_have_text(["1. 두 실습 모두 비공개", "2. 회차별로 공개한 뒤"])
            expect(page.locator("section[aria-labelledby=plan]")).to_contain_text("학생에게 과제 공개")
        assert page.locator("img").evaluate_all("images=>images.every(img=>img.complete&&img.naturalWidth>0)")
        assert page.evaluate("getComputedStyle(document.querySelector('.grid')).display") == "grid"
        for width, mode in ((1366, "light"), (390, "dark"), (320, "light")):
            page.set_viewport_size({"width": width, "height": 840})
            page.emulate_media(color_scheme=mode)
            for expand in (True, False):
                for summary in page.locator("summary").all():
                    summary.click()
                assert page.locator("details[open]").count() == (2 if expand else 0)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if semester and width == 1366:
                    first, second = page.locator(".comparison img").all()
                    a, b = first.bounding_box(), second.bounding_box()
                    assert a["y"] == b["y"] and a["width"] == b["width"]
                if screens and not expand:
                    page.screenshot(path=screens / f"intro-{width}.png", full_page=True)
        with page.expect_download() as download:
            page.locator("a[download]").click()
        assert download.value.suggested_filename == brief.STUDENT
        assert sha256(download.value.path().read_bytes()).hexdigest() == brief.FILES[brief.STUDENT]
        with page.expect_popup() as tab:
            page.locator("a.primary").click()
        lab = tab.value
        lab.set_viewport_size({"width": 1366, "height": 900})
        expect(lab.locator("#lesson")).to_have_value("02-signal")
        for points, best in ((60, ""), (100, "60")):
            if best:
                lab.locator("#solution").click()
            lab.locator("#run").click()
            expect(lab.locator("#score")).to_have_attribute("data-score", str(points), timeout=25000)
            expect(lab.locator("#best")).to_have_attribute("data-best", best)
        expect(lab.locator("#results .change")).to_contain_text("직전 대비 +40점")
        assert not errors and not remote, (errors, remote)
        print(browser.version, "offline · 3 widths · verified student ZIP · 60 → 100")
        browser.close()


START_SHA = "71a9b4163db7a84734db0ec69de7ba881e91ce7d5829a9c5b9b3d1b3911c40f3"
SEMESTER_SHA = "ec41bfe63b970f15c1c3ee5b6220a3b276605d99b63297fd1c3dcfde33518bf7"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--semester", action="store_true")
    options = parser.parse_args()
    if not __debug__:
        parser.error("run verification without optimization")
    if options.screens:
        options.screens.mkdir(mode=0o700)
    verify(options.archive, options.screens, semester=options.semester)
