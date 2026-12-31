"""Run with Playwright and Chrome, passing the generated offline review directory."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import build_python_grading_review as review


def check_delivery(root, temp):
    files = review.render(root)
    assert {f.name for f in root.iterdir()} == set(files)
    archive = root.with_name(root.name + ".zip")
    with ZipFile(archive) as package:
        assert package.namelist() == sorted(files)
        for name, raw in files.items():
            assert package.read(name) == raw == (root / name).read_bytes()
    # No extra records or modified aggregate files should enter a newly built archive.
    review.build(root, temp / "copy")
    assert (temp / "copy.zip").read_bytes() == archive.read_bytes()
    (temp / "copy" / "feedback.json").write_bytes(b"{}")
    try:
        review.build(temp / "copy", temp / "rejected")
    except ValueError as error:
        assert "feedback.json" in str(error)
    else:
        raise AssertionError("modified record accepted")
    assert not (temp / "rejected").exists()
    assert not (temp / "rejected.zip").exists()
    return sha256(archive.read_bytes()).hexdigest()


def check_browser(root):
    errors, downloads, visits = [], [], 0
    home = (root / "START.html").as_uri()
    pages = {file.name for file in root.glob("*.html")}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", args=["--disable-background-networking"]) as browser:
        for theme in ("light", "dark"):
            page = browser.new_page(offline=True, service_workers="block", locale="ko-KR", color_scheme=theme)
            page.set_default_timeout(4000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: errors.append("outside request")
                    if not request.url.startswith((root.as_uri() + "/", "data:")) else None)
            for width in (320, 375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(home)
                links = page.locator("a:not([download])").evaluate_all("a=>a.map(el=>el.getAttribute('href'))")
                assert set(links) == pages - {"START.html"}
                assert page.locator(".runs tbody tr").count() == 5
                assert "360초" in page.locator(".warning").inner_text()
                for name in sorted(pages):
                    if name != "START.html":
                        page.locator(f'a[href="{name}"]').first.press("Enter")
                        page.wait_for_url((root / name).as_uri())
                    assert page.locator("h1").count() == 1
                    for toggle in page.locator("details > summary").all():
                        toggle.press("Enter")
                    assert page.locator("details:not([open])").count() == 0
                    assert page.locator("img").evaluate_all("nodes=>nodes.every(n=>n.complete && n.naturalWidth>0)")
                    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"), (name, width)
                    if width in (320, 1366):
                        for link in page.locator("a[download]").all():
                            before = page.url
                            with page.expect_download() as event:
                                link.press("Enter")
                            saved = event.value
                            file = saved.suggested_filename
                            assert file == link.get_attribute("download") and file in review.INPUTS
                            assert saved.path().read_bytes() == (root / file).read_bytes()
                            assert page.url == before
                            downloads.append(file)
                            saved.delete()
                    visits += 1
                    if name != "START.html":
                        page.get_by_role("link", name="← 모의 수업 결과").press("Enter")
                        page.wait_for_url(home)
                assert not errors, errors
            page.close()
        expected = {name for name in review.INPUTS if name.endswith(".json")}
        assert set(downloads) == expected and all(downloads.count(name) == 4 for name in expected)
        return dict(chrome=browser.version, offline=True, visits=visits, verified_downloads=len(downloads))


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without -O to keep assertions enabled.")
    directory = Path(sys.argv[1]).resolve(strict=True)
    with TemporaryDirectory() as work:
        digest = check_delivery(directory, Path(work))
        print(json.dumps(dict(sha256=digest, **check_browser(directory))))
