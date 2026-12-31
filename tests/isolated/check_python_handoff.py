"""Click the actual distribution links in an offline Chrome profile."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.build_python_handoff import CAFE_ZIP, STUDENT_FILES, handoff
finally:
    sys.path.pop(0)


def check(root, output):
    digest = handoff(check=root)
    output.mkdir(exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        ctx = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        errors = []
        ctx.on("request", lambda req: errors.append(req.url) if req.url.startswith("http") else None)
        ctx.on("weberror", lambda evt: errors.append(str(evt.error)))
        page = ctx.new_page()
        page.goto((root / "START.html").as_uri())
        assert set(page.locator("section[aria-labelledby=share] a[download]").evaluate_all(
            "links => links.map(a => a.getAttribute('href'))")) == STUDENT_FILES
        for theme in ("light", "dark"):
            page.emulate_media(color_scheme=theme)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 920})
                for opened in (False, True):
                    page.locator("details").evaluate_all("(els, state) => els.forEach(d=>d.open=state)", opened)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("a:visible,summary").evaluate_all(
                        "nodes=>nodes.every(n=>n.getBoundingClientRect().height >= 44)")
                    if not opened and (width, theme) in [(1366, "light"), (375, "dark")]:
                        page.screenshot(path=output / f"home-{width}.png", full_page=True)
        page.set_viewport_size({"width": 1366, "height": 920})
        downloads = 0
        for link in page.locator("a").all():
            name = link.get_attribute("href")
            file = (root / name).resolve(strict=True)
            assert file.is_file() and file.is_relative_to(root)
            if link.get_attribute("download") is not None:
                with page.expect_download(timeout=6000) as evt:
                    link.click()
                data = evt.value
                assert data.suggested_filename == file.name
                raw = data.path().read_bytes()
                assert sha256(raw).digest() == sha256(file.read_bytes()).digest()
                if name in STUDENT_FILES:
                    with ZipFile(BytesIO(raw)) as archive:
                        member, = archive.namelist()
                        assert member == ("Autograde-Cafe.html" if name == CAFE_ZIP else "Autograde-Python-Lab.html")
                        if name == CAFE_ZIP:
                            assert archive.read(member) == (root / "preview" / member).read_bytes()
                data.delete()
                downloads += 1
            elif name.endswith(".html"):
                link.click()
                page.wait_for_url(file.as_uri())
                assert page.title() and page.locator("body").inner_text().strip()
                if name == "outage.html":
                    assert page.locator("h1").inner_text() == "제출이 끊겼을 때"
                    assert "공식 제출 이력" in page.locator("main").inner_text()
                    assert page.locator("a").count() == 1
                    assert page.locator("a").get_attribute("href") == "START.html"
                    for width, height in ((320, 720), (1280, 720)):
                        page.set_viewport_size({"width": width, "height": height})
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.emulate_media(color_scheme="light")
                    page.screenshot(path=output / "outage.png", full_page=True)
                    page.set_viewport_size({"width": 1366, "height": 920})
                page.go_back()
                page.locator("details").evaluate_all("els=>els.forEach(d=>d.open=true)")
        assert downloads == 6 and not errors, errors
        print(f"{digest} · Chrome {browser.version} · 16 layouts · 6 downloads · no HTTP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.folder.absolute(), args.output)
