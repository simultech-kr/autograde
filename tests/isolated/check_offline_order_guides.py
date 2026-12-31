"""Exercise the six order-specific installation guides offline. Never run a delivered installer."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_portal_offline_guide as guide
from scripts import build_offline_order as order
from scripts.qa_files import _read

PROFILES = guide.ROOT / "docs/testing/assets/grade196/profiles.json"
CAPTURE = "google-ubuntu-arm64"


def exercise(page, folder, edition, target, pin, capture):
    for name, value in (("edition", edition), ("target", target)):
        control = page.locator("select#" + name)
        expect(control).to_be_visible()
        expect(control).to_be_disabled()
        expect(control.locator("option")).to_have_count(1)
        expect(control).to_have_value(value)
    expect(page.locator("#hash")).to_have_text(pin)
    assert page.locator("[data-step]").evaluate_all("els => els.map(e => e.dataset.step)") == list(guide.STEPS)
    assert page.locator('[aria-pressed="true"]').get_attribute("data-step") == "verify"
    command, copy, agree = page.locator("#command"), page.locator("#copy"), page.locator("#agree")
    feedback, after = page.locator("#feedback"), page.locator("#after")
    page.evaluate("""() => {
        Object.defineProperty(navigator, "clipboard", {value: {writeText: async text => {
            if (window.refuse) throw Error("denied");
            window.copied = text;
        }}});
    }""")

    def locked():
        expect(agree).to_be_visible()
        expect(agree).not_to_be_checked()
        expect(command).to_be_hidden()
        expect(copy).to_be_disabled()
        expect(after).to_be_hidden()
        assert not command.text_content()

    layouts, image = 0, None
    for step in guide.STEPS:
        button = page.locator(f'button[data-step="{step}"]')
        button.press("Enter")
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(feedback).to_be_empty()
        if step == "install":
            locked()
            layouts += guide.layout(page, (edition, target, "locked"))
            agree.press("Space")
            expect(after).to_be_visible()
            for text in ("restore_pending=true", "기존 수업 복원", "restore_pending=false",
                         "source 터미널", "setup-status", "already-installed"):
                expect(after).to_contain_text(text)
            if capture:
                page.emulate_media(color_scheme="light")
                agree.blur()
                image = page.screenshot(full_page=True, animations="disabled")
        else:
            expect(after).to_be_hidden()
        for text in ("ok=true", "temporary_removed=true"):
            expect(page.locator("#expected")).to_contain_text(text)
        expect(command).to_be_visible()
        expect(copy).to_be_enabled()
        snippet = command.text_content()
        guide.shell(folder, snippet, pin, target, step)
        layouts += guide.layout(page, (edition, target, step))
        copy.press("Enter")
        expect(feedback).to_have_text("명령을 복사했습니다.")
        assert page.evaluate("window.copied") == snippet
    page.evaluate("window.refuse = true")
    copy.press("Enter")
    expect(feedback).to_have_text("선택한 명령을 직접 복사하세요.")
    assert page.evaluate("window.getSelection().toString()") == command.text_content()
    page.locator('[data-step="preflight"]').press("Enter")
    expect(agree).not_to_be_checked()
    page.locator('[data-step="install"]').press("Enter")
    locked()
    return layouts, image


def check(screenshot):
    raw = _read(PROFILES, 128 << 10)
    pins = guide.pins(raw)
    events, digests, layouts, image = [], {}, 0, None
    with TemporaryDirectory(prefix="offline order ") as tmp:
        folder = Path(tmp).resolve(strict=True)
        stub = folder / "python3.12"
        stub.write_text('#!/bin/sh\n: > "$PWD/invoked"\nexit 99\n')
        stub.chmod(0o700)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            for edition, target in product(guide.EDITIONS, guide.TARGETS):
                key = edition + "-" + target
                data = order.guide(edition, target)
                digests[key] = sha256(data).hexdigest()
                path = folder / (key + ".html")
                path.write_bytes(data)
                url = path.as_uri()
                context = browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                              reduced_motion="reduce", locale="ko-KR", color_scheme="light",
                                              viewport={"width": 1280, "height": 910})
                context.set_default_timeout(4000)
                context.on("request", lambda r: events.append("resource") if r.url != url else None)
                context.on("weberror", lambda _: events.append("error"))
                context.on("console", lambda m: events.append("console") if m.type == "error" else None)
                page = context.new_page()
                page.on("websocket", lambda _: events.append("socket"))
                page.on("download", lambda _: events.append("download"))
                page.goto(url)
                count, shot = exercise(page, folder, edition, target, pins[key], screenshot and key == CAPTURE)
                layouts += count
                image = shot or image
                assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                    !(await indexedDB.databases()).length && !(await caches.keys()).length""")
                assert len(context.pages) == 1 and not context.cookies() and path.read_bytes() == data
                context.close()
    assert not events and not folder.exists() and _read(PROFILES, 128 << 10) == raw
    assert len(set(digests.values())) == len(pins) == 6
    if screenshot:
        assert image
        with screenshot.open("xb") as stream:
            stream.write(image)
    commands = len(pins) * len(guide.STEPS)
    return dict(passed=True, release="3405e7cc80d5", chrome=version, profiles=len(pins), layouts=layouts,
                guide_sha256=digests, profiles_sha256=sha256(raw).hexdigest(), controls_locked=True,
                bash_syntax=commands, missing_refusals=commands, changed_refusals=commands, symlink_refusals=commands,
                widths=guide.WIDTHS, themes=guide.THEMES, consent_reset=True, restore_guidance=True,
                mocked_clipboard_copies=commands, denied_clipboard_fallback=True, client_storage_empty=True,
                screenshot_sha256=sha256(image).hexdigest() if image else None, offline=True, external_requests=0,
                temporary_removed=True, installer_invocations=0, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    if not __debug__ or os.geteuid() == 0:
        parser.error("Use a regular developer account with assertions enabled.")
    path = args.screenshot
    if path and (not path.is_absolute() or path.suffix != ".png" or os.path.lexists(path)
                 or not path.parent.is_dir() or path.parent.resolve() != path.parent):
        parser.error("Choose a new absolute .png path in an existing unlinked folder.")
    os.umask(0o077)
    print(json.dumps(check(path), sort_keys=True, separators=(",", ":")))
