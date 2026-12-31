"""Exercise a fully unpacked R10.49.32 review in an offline, fresh Chrome context."""
import csv
from io import StringIO
import json
from pathlib import Path
import sys
from urllib.parse import urlparse, unquote

from playwright.sync_api import sync_playwright


def links(page, root):
    checked = set()
    for url in page.locator("a[href]").evaluate_all("nodes=>nodes.map(a=>a.href)"):
        parts = urlparse(url)
        target = Path(unquote(parts.path)).resolve(strict=True)
        assert parts.scheme == "file" and target.is_relative_to(root) and target.is_file(), url
        if parts.fragment:
            body = target.read_text()
            assert 'id="' + parts.fragment + '"' in body or "id='" + parts.fragment + "'" in body, url
        checked.add(url)
    return checked


def run(root, snapshots):
    root = root.resolve(strict=True)
    data = json.loads((root / "review.json").read_bytes())
    errors, connections, urls = [], [], set()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(offline=True, accept_downloads=True, locale="ko-KR")
        context.on("request", lambda request: connections.append(request.url)
                   if request.url.startswith(("https:", "http:")) else None)
        page = context.new_page()
        page.set_default_timeout(4500)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        for doc in ("web/START.html", "web/rust/START.html", "wheels/START.html", "START.html"):
            page.goto((root / doc).as_uri())
            urls.update(links(page, root))
        for width in (320, 390, 768, 1024, 1280):
            page.set_viewport_size({"width": width, "height": 840})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
            assert page.locator("#family").bounding_box()["width"] >= 120
            if snapshots is not None and width in (320, 1280):
                page.screenshot(path=str(snapshots / f"review-{width}.png"))
        request_files = set()
        for env, scope in data["environments"].items():
            # Each installation has its own tab and download budget in Chrome.
            if request_files:
                page.close()
                page = context.new_page()
                page.set_default_timeout(4500)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.goto((root / "START.html").as_uri())
            edition, platform = env.split("/")
            page.select_option("#edition", edition)
            page.select_option("#platform", platform)
            for mode, qty in (("all", scope["reference_count"]), ("version", 8), ("open", 32), ("text", 5)):
                page.locator(f'[data-id="{mode}"]').click()
                assert page.locator("details").count() == qty
                ids = page.locator("details").evaluate_all("nodes=>nodes.map(x=>x.id)")
                expected = [x for x in data["rows"] if x["code"] in scope["reference_components"]]
                expected = {r["code"]: r for r in expected if {"all": True, "open": r["issues"],
                            "version": not r["version"], "text": r.get("request")}[mode]}
                assert set(ids) == expected.keys()
                urls.update(links(page, root))
                with page.expect_download() as saved:
                    page.click("#csv")
                exported = saved.value
                assert edition + "-" + platform in exported.suggested_filename
                csv_rows = list(csv.reader(StringIO(exported.path().read_text(encoding="utf-8-sig"))))
                assert len(csv_rows) == qty + 1
                for key, line in zip(ids, csv_rows[1:], strict=True):
                    assert line[0] == env and line[7] == expected[key]["evidence"]
                    assert len(line) == 9 and all(not cell.lstrip().startswith(("@", "+", "-", "=")) for cell in line)
                if mode == "text":
                    with page.expect_download() as bundle:
                        page.click("#requests")
                    assert bundle.value.path().read_bytes() == (root / "requests.zip").read_bytes()
                    for key in ids:
                        page.click("#" + key + " summary")
                        with page.expect_download() as request:
                            page.click("#" + key + " a.request")
                        name = expected[key]["request"]
                        assert request.value.path().read_bytes() == (root / name).read_bytes()
                        request_files.add(name)
            page.fill("#q", "client-only")
            assert page.locator("details").count() == 2
            page.select_option("#family", "npm-nested")
            assert page.locator("details").count() == 1
            page.fill("#q", "unknown-package")
            assert page.locator("#empty").is_visible() and page.locator("#csv").is_disabled()
            page.click("#clear")
            assert page.locator("details").count() == 5
        assert len(request_files) == 4 and not connections and not errors, (connections, errors)
        browser.close()
    print(json.dumps(dict(environments=4, csv_files=16, local_links=len(urls), request_downloads=20,
                          request_archives=4, distinct_requests=4, external_requests=0, browser_errors=0,
                          widths=[320,390,768,1024,1280])))


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else None)
