"""Review an offline queue comparison, including keyboard and no-script fallback."""

import json
import sys
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2])]
from capacity_report import render
from scripts.delivery_signature.verify import _unique

WIDTHS = [320, 375, 640, 735, 736, 737, 768, 1024, 1366]
THEMES = ["light", "dark"]


def audit(folder, out, *, ubuntu58=False):
    def receipt(edition, n):
        if ubuntu58:
            return folder / ("capacity" if n == 20 else "capacity40") / f"{edition}.json"
        return folder / f"{edition}-{n}.json"

    reports = [
        json.loads(receipt(edition, n).read_bytes(), object_pairs_hook=_unique)
        for n in (20, 40)
        for edition in ("standard", "google")
    ]
    page_path = folder / "index.html"
    expected = render(reports, ubuntu58=ubuntu58)
    assert page_path.read_bytes() == expected
    out.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, locale="ko-KR")
        context.on("request", lambda r: errors.append("external") if not r.url.startswith("file:") else None)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append("page"))
        page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
        for width in WIDTHS:
            for theme in THEMES:
                page.set_viewport_size({"width": width, "height": 850})
                page.emulate_media(color_scheme=theme)
                page.goto(page_path.as_uri())
                bar = page.locator("nav a")
                expect(bar).to_have_count(len(reports))
                baseline = None
                for i, data in enumerate(reports):
                    bar.nth(i).press("Enter")
                    anchor = f"{data['edition']}-{data['students']}"
                    expect(page.locator("nav a[aria-current]")).to_have_attribute("href", "#" + anchor)
                    current = page.locator("main section:visible")
                    expect(current).to_have_attribute("id", anchor)
                    expect(current.locator("svg:visible")).to_have_count(2)
                    expect(current.locator("td")).to_have_count(12)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth && scrollY === 0"
                    )
                    pos = bar.evaluate_all(
                        "els => els.map(el => [el.offsetLeft, el.offsetTop, el.offsetWidth, el.offsetHeight])"
                    )
                    assert min(box[-1] for box in pos) >= 44
                    if baseline is not None:
                        assert pos == baseline
                    baseline = pos
                    for j, key in enumerate(("first", "final")):
                        expected_value = data["metrics"][key + "_visible_seconds"]["p95"]
                        expect(current.locator("article strong").nth(j)).to_have_text(
                            f"{expected_value:.2f}초"
                        )
                    if i == 2 and (width, theme) in ((1366, "light"), (375, "dark")):
                        page.screenshot(path=out / f"standard-40-{width}.png", full_page=True)
                page.go_back()
                expect(page.locator("section:visible")).to_have_attribute("id", "standard-40")
                page.reload()
                expect(page.locator("section:visible")).to_have_attribute("id", "standard-40")
        page.emulate_media(media="print")
        expect(page.locator("section:visible")).to_have_count(4)
        context.close()
        fallback = browser.new_context(
            offline=True, java_script_enabled=False, viewport={"width": 320, "height": 750}
        )
        page = fallback.new_page()
        page.goto(page_path.as_uri())
        expect(page.locator("section:visible")).to_have_count(4)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        fallback.close()
        assert errors == []
        report = {
            "release": reports[0]["release"],
            "chrome": browser.version,
            "widths": WIDTHS,
            "themes": THEMES,
            "menu_shifts": 0,
            "external_requests": 0,
            "errors": 0,
            "keyboard": True,
            "no_script": True,
            "views": len(WIDTHS) * len(THEMES) * len(reports),
            "print_all": True,
            "synthetic": True,
            "production_approved": False,
            "page_sha256": sha256(expected).hexdigest(),
        }
    (out / "report.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ubuntu58", action="store_true")
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit(args.folder.resolve(), args.output.resolve(), ubuntu58=args.ubuntu58)
