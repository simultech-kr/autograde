"""Check the actual local operator folder, keyboard, downloads and small viewports."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import assemble_portal_delivery as previous
    from scripts import assemble_lab_delivery as lab
finally:
    sys.path.pop(0)


def main():
    parser = ArgumentParser()
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--portal49", action="store_true")
    args = parser.parse_args()
    release = lab if args.portal49 else previous
    CHECK, UPDATE, PINS, landing = release.CHECK, release.UPDATE, release.PINS, release.landing
    downloads = (UPDATE, CHECK, lab.PROXY) if args.portal49 else (UPDATE, CHECK)
    root = args.delivery.resolve(strict=True)
    index = root / "index.html"
    assert index.read_bytes() == landing()
    checks = (root / "SHA256SUMS").read_bytes()
    assert checks == "".join(
        f"{pin}  {name}\n" for name, pin in sorted(
            {**PINS, index.name: sha256(landing()).hexdigest()}.items())
    ).encode()
    for name, pin in PINS.items():
        assert sha256((root / name).read_bytes()).hexdigest() == pin
    layouts = [(1366, 850, "light"), (768, 960, "light"), (375, 812, "light"), (320, 800, "dark")]
    report = {"layouts": layouts, "downloads": [], "external_requests": [], "production_approved": False}
    args.output.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width, height, theme in layouts:
            ctx = browser.new_context(viewport={"width": width, "height": height},
                                      java_script_enabled=False, color_scheme=theme)
            def route(req):
                if urlsplit(req.request.url).scheme == "file":
                    req.continue_()
                else:
                    report["external_requests"].append(urlsplit(req.request.url).scheme)
                    req.abort()
            ctx.route("**/*", route)
            page = ctx.new_page()
            page.goto(index.as_uri())
            assert page.locator("nav a").count() == 3
            boxes = page.locator("nav a").evaluate_all(
                "nodes => nodes.map(n => n.getBoundingClientRect().toJSON())")
            assert min(b["height"] for b in boxes) >= 44
            if width >= 1000:
                assert max(b["top"] for b in boxes) - min(b["top"] for b in boxes) <= 1
            assert page.evaluate("document.documentElement.scrollWidth") == width
            if width != 768:
                page.screenshot(path=args.output / f"operator-{width}.png", full_page=True)
            for selector in ["a[href='START.html']", *(f"a[href='{name}']" for name in downloads), "summary"]:
                page.keyboard.press("Tab")
                assert page.locator(selector).evaluate("n => document.activeElement === n")
            page.keyboard.press("Enter")
            assert page.locator("details[open] code").count() == len(downloads) + 2
            assert page.evaluate("document.documentElement.scrollWidth") == width
            if width == 375:
                for name in downloads:
                    with page.expect_download() as saved:
                        page.locator(f"a[href='{name}']").click()
                    assert saved.value.suggested_filename == name
                    assert saved.value.path().read_bytes() == (root / name).read_bytes()
                    report["downloads"].append(name)
                page.locator("a[href='SHA256SUMS']").click()
                assert page.url == (root / "SHA256SUMS").as_uri()
                assert page.locator("body").inner_text().strip() == checks.decode().strip()
                report["manifest_opened"] = True
                page.go_back()
            page.locator("nav a").first.click()
            assert page.url == (root / "START.html").as_uri()
            assert page.locator("#standard").is_checked()
            ctx.close()
        browser.close()
    assert not report["external_requests"]
    (args.output / "check.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified local operator links, keyboard, ZIPs, manifest and four viewport sizes")


if __name__ == "__main__":
    main()
