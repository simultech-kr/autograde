"""Exercise the standalone operator page in offline Chrome, without running setup.py."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


EDITIONS = ("standard", "google")
TARGETS = ("macos-arm64", "ubuntu-amd64")
SOURCES = ("online", "offline")
ZIP = "Autograde-Python-Setup-R10.49.18.zip"


def run(start: Path, screenshots: Path):
    if not __debug__:
        raise ValueError("Assertions are required for this test")
    source = start.resolve(strict=True)
    uri = source.as_uri()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    screenshots.mkdir(parents=True)
    faults, requests = [], []
    with sync_playwright() as p, p.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        with browser.new_context(offline=True, locale="ko-KR", service_workers="block", accept_downloads=False,
                                 viewport={"width": 1366, "height": 870}) as context:
            # Never access or replace a real clipboard during this test.
            context.add_init_script("""
              window.copies = [];
              Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{
                writeText: async text => { window.copies.push(text); }
              }});
            """)
            context.on("request", lambda r: requests.append(r.url))
            page = context.new_page()
            page.on("pageerror", lambda error: faults.append(str(error)))
            page.on("console", lambda msg: faults.append(msg.text) if msg.type == "error" else None)
            page.on("download", lambda _: faults.append("download"))
            page.set_default_timeout(5000)
            page.goto(uri)
            command, copy = page.locator("#command"), page.locator("#copy")
            notice, packet = page.locator("#message"), page.locator("#packet")

            def choose(name, value):
                page.locator(f'input[name="{name}"][value="{value}"]').check()

            def disabled(count):
                expect(page.locator("input:checked")).to_have_count(count)
                expect(command).to_be_hidden()
                expect(command).to_have_value("")
                expect(packet).to_be_hidden()
                expect(copy).to_be_disabled()
                expect(notice).to_be_empty()

            def fit(width):
                page.set_viewport_size({"width": width, "height": 870})
                page.evaluate("window.scrollTo(0, 0)")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
                if command.is_visible():
                    page.wait_for_function("""() => {
                      const box = document.getElementById('command');
                      return box.scrollWidth <= box.clientWidth && box.scrollHeight <= box.clientHeight;
                    }""")

            def capture(label, width):
                fit(width)
                height = page.evaluate("document.documentElement.scrollHeight")
                assert height <= 4600
                page.set_viewport_size({"width": width, "height": height})
                page.screenshot(path=screenshots / f"{label}-{width}.png")

            disabled(0)
            expect(page.locator("a, form, iframe, script[src], input:not([type=radio])")).to_have_count(0)
            expect(page.locator("input[type=radio]")).to_have_count(6)
            assert "학생에게 배포하지" in page.locator("footer").inner_text()
            expect(page.locator(".next")).to_contain_text("server/INSTALL.md")
            expect(page.locator(".next")).not_to_contain_text("server/README.md")
            capture("start", 1366)
            page.locator("summary").click()
            for text in ("shasum -a 256 " + ZIP, "sha256sum " + ZIP, "Autograde-Ubuntu.pyz",
                         "Autograde-Classroom-Check.pyz", "Feedback-Check.pyz",
                         "Autograde-Python-Institution-R10.49.18.zip", "START.html", "setup.py"):
                expect(page.locator("details")).to_contain_text(text)
            fit(320)
            page.locator("summary").click()
            choose("target", "ubuntu-amd64")
            disabled(1)
            choose("source", "offline")
            disabled(2)
            page.locator("#reset").click()
            disabled(0)
            copied = []
            for edition, target, source_mode in itertools.product(EDITIONS, TARGETS, SOURCES):
                choose("edition", edition)
                choose("target", target)
                choose("source", source_mode)
                expect(copy).to_be_enabled()
                expect(notice).to_be_empty()
                line = f"python3.12 -ISB setup.py --edition {edition} --target {target} --prepare"
                if source_mode == "offline":
                    line += " --offline"
                    expect(packet).to_be_visible()
                    expect(page.locator("#path")).to_have_text(f"offline/{edition}/{target}.zip")
                    expect(page.locator("#offline-help")).to_be_visible()
                else:
                    expect(packet).to_be_hidden()
                    expect(page.locator("#path")).to_be_empty()
                    expect(page.locator("#offline-help")).to_be_hidden()
                assert ("인터넷" in page.locator("#advice").text_content()) == (edition == "google")
                expect(command).to_have_value(line)
                assert command.evaluate("el => el.readOnly")
                for width in (1366, 820, 375, 320):
                    fit(width)
                copy.click()
                expect(notice).to_contain_text("복사했습니다")
                copied.append(line)
                assert page.evaluate("window.copies") == copied
            assert len(set(copied)) == 8
            capture("offline", 1366)
            page.emulate_media(color_scheme="dark")
            capture("dark", 375)
            page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
            copy.click()
            expect(notice).to_contain_text("Ctrl+C")
            expect(command).to_be_focused()
            assert command.evaluate("el => el.value.slice(el.selectionStart, el.selectionEnd)") == copied[-1]
            assert page.evaluate("window.copies") == copied
            choose("source", "online")
            expect(notice).to_be_empty()
            expect(packet).to_be_hidden()
            page.locator("#reset").click()
            disabled(0)
            for name, value in (("edition", "standard"), ("target", "macos-arm64"), ("source", "online")):
                choose(name, value)
            page.reload()
            disabled(0)
            assert not context.cookies() and page.evaluate("localStorage.length + sessionStorage.length === 0")
            assert len(context.pages) == 1 and page.url == uri
            assert requests == [uri, uri], requests
            assert not faults, faults
            return dict(passed=True, offline=True, chrome=browser.version, sha256=digest,
                        combinations=len(copied), layouts=4 * len(copied), clipboard="simulated",
                        manual_copy=True, external_requests=0, setup_executed=False, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=Path)
    parser.add_argument("screenshots", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
