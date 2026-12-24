"""Test the checked supplement from disk using offline Chrome and a temporary profile."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_recheck as recheck
finally:
    sys.path.pop(0)


def check(installed, folder, evidence):
    docs, _ = recheck.build(installed)
    recheck.deliver(docs, installed, folder, True)
    evidence.mkdir(mode=0o700)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for width, color in [(1280, "light"), (375, "dark")]:
            ctx = browser.new_context(accept_downloads=True, offline=True, service_workers="block",
                                      color_scheme=color, viewport={"width": width, "height": 920})
            tab = ctx.new_page()
            faults = []
            tab.set_default_timeout(5500)
            tab.on("pageerror", lambda e: faults.append(str(e)))
            tab.on("console", lambda m: faults.append(m.text) if m.type == "error" else None)
            tab.on("request", lambda r: faults.append(r.url) if r.url.startswith("http") else None)
            tab.goto((folder.absolute() / "START.html").as_uri())
            assert tab.locator("#list button").count() == 446, faults
            for option, num in [("unknown", 68), ("reproduced", 66), ("rebuilt", 60)]:
                tab.select_option("#basis", option)
                assert tab.locator("#list button").count() == num
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab.screenshot(path=evidence / f"{width}.png")
            tab.fill("#query", "unistore")
            assert tab.locator("#list button").count() == 1
            assert tab.locator("#version").inner_text() == "3.4.1"
            assert "선언" in tab.locator("#scope").inner_text()
            tab.locator("#traceDetails summary").click()
            assert "unistore.js" in tab.locator("#traceText").inner_text()
            assert tab.evaluate("document.documentElement.scrollWidth<=innerWidth")
            for action, name in [("export", recheck.CATALOG), ("sbom", recheck.SBOM), ("issues", recheck.REVIEW)]:
                with tab.expect_download() as info:
                    tab.locator("#" + action).click()
                result = info.value
                assert result.suggested_filename == name and result.path().read_bytes() == docs[name]
            tab.locator("#reset").click()
            tab.fill("#query", "punycode")
            tab.select_option("#basis", "discrepancy")
            assert tab.locator("#version").inner_text() == "버전 미확인"
            assert tab.locator("#list button").count() == 1
            assert not faults, faults
            ctx.close()
            print("OK", width, color)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--installed", type=Path, required=True)
    parser.add_argument("--verify", type=Path, required=True)
    parser.add_argument("--screens", type=Path, required=True)
    args = parser.parse_args()
    check(args.installed, args.verify, args.screens)
