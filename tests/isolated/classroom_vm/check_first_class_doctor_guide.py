"""Run with the local Playwright interpreter, --media DIR --kit DIR [--snapshot NEW.png]."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts import build_first_class_doctor as release
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path


def check(media, kit, snapshot):
    assert __debug__ and kit.name == release.FOLDER
    release.bundle(media, kit, verify=True)
    pin = sha256((kit / release.NAME).read_bytes()).hexdigest()
    if snapshot:
        assert not snapshot.is_relative_to(media) and not snapshot.is_relative_to(kit)
        assert snapshot.parent.resolve(strict=True) == snapshot.parent and not os.path.lexists(snapshot)
    start = (kit / "START.html").as_uri()
    captured = None
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            for width, theme in [(320, "light"), (390, "dark"), (834, "dark"), (1366, "light")]:
                context = browser.new_context(offline=True, viewport={"width": width, "height": 900},
                                              color_scheme=theme)
                try:
                    page = context.new_page()
                    errors = []
                    page.on("request", lambda r: errors.append("network") if r.url != start else None)
                    page.on("pageerror", lambda e: errors.append("script"))
                    page.on("console", lambda m: errors.append("console") if m.type == "error" else None)
                    # Do not touch the operator's clipboard. Exercise both browser branches.
                    denied = width < 600
                    page.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: {"
                                         "writeText: async text => {" +
                                         ("throw new Error()" if denied else "window.copied = text") + "}}})")
                    page.goto(start)
                    assert page.locator("#pin").inner_text() == pin
                    assert "AMD64 출하 보류" in page.locator("#hold").inner_text()
                    copy, cmd, consent = (page.locator("#"+name) for name in ("copy", "command", "confirm"))
                    assert copy.is_disabled() and cmd.is_hidden() and not consent.is_checked()
                    cpu, edition = page.locator("#cpu"), page.locator("#edition")
                    for arch in ("arm64", "amd64"):
                        for name in ("google", "standard"):
                            cpu.select_option(arch)
                            edition.select_option(name)
                            if not consent.is_checked():
                                assert copy.is_disabled() and cmd.text_content() == ""
                                consent.check()
                            assert copy.is_enabled() and cmd.is_visible()
                            value = cmd.text_content()
                            target = name + "-" + arch
                            assert pin in value and f'--expect {target} --json' in value
                            assert value.count("--expect") == 1 and "sha256sum --check --strict" in value
                            copy.click()
                            page.wait_for_function("() => /복사했습니다|선택한 명령/.test(document.querySelector('#status').textContent)")
                            if denied:
                                assert page.evaluate("window.getSelection().toString()") == value
                            else:
                                assert page.evaluate("window.copied") == value
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                            assert page.evaluate("""() => [...document.querySelectorAll('pre,button,select,#pin')]
                                .every(e => e.scrollWidth <= e.clientWidth + 1)""")
                            left, right = cpu.bounding_box(), edition.bounding_box()
                            if denied:
                                assert left["x"] == right["x"] and right["y"] >= left["y"] + left["height"]
                            else:
                                assert left["y"] == right["y"] and left["height"] == right["height"]
                    if snapshot and width == 1366:
                        captured = page.screenshot(full_page=True)
                    consent.uncheck()
                    assert copy.is_disabled() and cmd.is_hidden() and cmd.text_content() == ""
                    consent.check()
                    page.reload()
                    assert copy.is_disabled() and not consent.is_checked() and not errors
                finally:
                    context.close()
            print(browser.version, "4 viewports, 16 commands, no network, no clipboard changes")
        finally:
            browser.close()
    release.bundle(media, kit, verify=True)
    if snapshot:
        _write(snapshot, captured)


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--kit", required=True, type=_cli_path)
    parser.add_argument("--snapshot", type=_cli_path)
    if not __debug__:
        parser.error("Run without -O.")
    os.umask(0o077)
    check(**vars(parser.parse_args()))
