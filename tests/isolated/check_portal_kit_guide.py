"""Run the original offline UI checks and verify the post-install handoff."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_portal_offline_guide as guide
from playwright.sync_api import expect, sync_playwright
from scripts.qa_files import _cli_path


def check(records, screenshot):
    report = guide.check(records, None)
    events = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                      reduced_motion="reduce", locale="ko-KR", color_scheme="light",
                                      viewport={"width": 1280, "height": 910})
        context.set_default_timeout(4000)
        url = guide.PAGE.as_uri()
        context.on("request", lambda r: events.append("resource") if r.url != url else None)
        context.on("weberror", lambda _: events.append("error"))
        page = context.new_page()
        page.goto(url)
        expect(page.locator(".where")).to_contain_text("새 Bash 터미널")
        after = page.locator("#after")
        for edition, host in product(guide.EDITIONS, guide.TARGETS):
            page.select_option("#edition", edition)
            page.select_option("#target", host)
            expect(page.locator("#host")).to_contain_text(
                {"macos-arm64": "Apple Silicon", "ubuntu-arm64": "ARM64 가상 서버",
                 "ubuntu-amd64": "실물"}[host])
            assert page.locator("#host").evaluate("el => el.classList.contains('warn')") == (host == "ubuntu-amd64")
            expect(after).to_be_hidden()
            page.locator('button[data-step="install"]').press("Enter")
            expect(after).to_be_hidden()
            page.locator("#agree").press("Space")
            expect(after).to_be_visible()
            for text in ("ok=true", "temporary_removed=true"):
                expect(page.locator("#expected")).to_contain_text(text)
            for text in ("restore_pending=true", "기존 수업 복원", "restore_pending=false", "source 터미널",
                         "setup-status", "already-installed"):
                expect(after).to_contain_text(text)
            if (edition, host) == ("standard", "ubuntu-arm64"):
                page.locator("#agree").blur()
                image = page.screenshot(full_page=True, animations="disabled")
            page.locator("#agree").press("Space")
            expect(after).to_be_hidden()
        assert not events and not context.cookies()
    assert sha256(guide.PAGE.read_bytes()).hexdigest() == report["page_sha256"]
    if screenshot:
        with screenshot.open("xb") as stream:
            stream.write(image)
    return dict(report, handoff_checks=len(guide.EDITIONS) * len(guide.TARGETS),
                screenshot_sha256=sha256(image).hexdigest() if screenshot else None)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--records", type=_cli_path, required=True)
    parser.add_argument("--screenshot", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Use a regular developer account with assertions enabled.")
    path = args.screenshot
    if path and (path.suffix != ".png" or os.path.lexists(path) or path.parent.resolve(strict=True) != path.parent):
        parser.error("Choose a new .png in an existing unlinked folder.")
    os.umask(0o077)
    print(json.dumps(check(args.records, path), sort_keys=True, separators=(",", ":")))
