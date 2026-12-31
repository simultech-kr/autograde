"""Offline UI checks against the actual operator HTML and ZIP. Requires installed Chrome."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


def check(page, html, archive, dest):
    page.goto(html.as_uri())
    verdict = page.locator("#verdict")
    action = page.locator("#action")
    commands = page.locator("#commands")
    picker = page.locator("#archive")
    reset = page.locator("#reset")

    def state(want):
        expect(verdict).to_have_attribute("data-state", want)
        if want != "verified":
            expect(commands).to_be_hidden()
            expect(action).to_be_empty()
            expect(page.locator("#proxy-command")).to_be_empty()

    def choose(key, value):
        page.locator(f"label:has(input[name={key}][value={value}])").click()
        expect(page.locator("#plan")).to_have_attribute("data-" + key, value)

    state("idle")
    digest = sha256(archive.read_bytes()).hexdigest()
    with ZipFile(archive) as kit:
        manual = kit.read("README.md").decode("utf-8")
    new_install = manual.split("kit=server/standard.tar.gz\n", 1)[1].split("\n```", 1)[0]
    expect(page.locator("#expected-sha256")).to_have_text(digest)
    expect(page.locator("#expected-size")).to_have_text(str(archive.stat().st_size))
    picker.set_input_files(archive)
    state("verified")
    expect(page.locator("#actual-sha256")).to_have_text(digest)
    count = 0
    for w, h, scheme in ((1366, 890, "light"), (768, 990, "light"), (375, 810, "dark"), (320, 736, "light")):
        page.set_viewport_size({"width": w, "height": h})
        page.emulate_media(color_scheme=scheme)
        for edition in ("standard", "google"):
            choose("edition", edition)
            for route in ("new", "upgrade", "current", "other"):
                choose("route", route)
                if route == "other":
                    expect(commands).to_be_hidden()
                    expect(action).to_be_empty()
                else:
                    expect(commands).to_be_visible()
                    expect(page.locator("#first-check")).to_contain_text("SHA256SUMS")
                    if route == "new":
                        assert action.inner_text() == f"kit=server/{edition}.tar.gz\n{new_install}"
                    else:
                        expect(action).to_contain_text("maintain.py")
                        expect(action).to_contain_text("upgrade-plan")
                        assert action.inner_text() in manual
                assert page.locator("#proxy-check").is_visible() == (route == "current")
                if route == "current":
                    proxy = page.locator("#proxy-command").inner_text()
                    assert "proxy-review.py" in proxy and proxy in manual
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (w, route, edition)
                if route == "upgrade" and w in (1366, 375) and edition == "standard":
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(path=dest / f"operator-{w}.png", full_page=True)
                count += 1
    choose("route", "upgrade")
    with TemporaryDirectory() as name:
        bad = Path(name) / "damaged.zip"
        buf = bytearray(archive.read_bytes())
        buf[-1] ^= 1
        bad.write_bytes(buf)
        picker.set_input_files(bad)
        state("hash-mismatch")
        expect(page.locator("#actual-sha256")).to_have_text(sha256(buf).hexdigest())
        bad.write_bytes(b"short")
        picker.set_input_files(bad)
        state("size-mismatch")
        expect(page.locator("#plan")).to_have_attribute("data-edition", "google")
        picker.set_input_files(archive)
        state("verified")
        reset.click()
        state("idle")
        expect(picker).to_be_focused()

    # A late successful read must never restore commands after reset or selection of a bad file.
    page.evaluate("""() => {
        const digest = crypto.subtle.digest.bind(crypto.subtle);
        crypto.subtle.digest = async (...args) => {
            const bytes = await digest(...args);
            return new Promise(resolve => {
                window.finish = () => resolve(bytes);
                document.body.dataset.pending = 'true';
            });
        };
    }""")
    for cancel in ("reset", "replace"):
        page.evaluate("delete document.body.dataset.pending")
        picker.set_input_files(archive)
        expect(page.locator("body")).to_have_attribute("data-pending", "true")
        state("checking")
        if cancel == "reset":
            reset.click()
        else:
            picker.set_input_files({"name": "other.zip", "mimeType": "application/zip", "buffer": b"bad"})
        page.evaluate("window.finish()")
        state("idle" if cancel == "reset" else "size-mismatch")
    for js, result in (("async () => {throw new Error('test');}", "error"), ("undefined", "unavailable")):
        page.evaluate("() => { crypto.subtle.digest = " + js + "; }")
        picker.set_input_files(archive)
        state(result)
    return count


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("html", "archive", "dest"):
        args.add_argument(key, type=Path)
    opts = args.parse_args()
    opts.dest.mkdir(exist_ok=False)
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            context = browser.new_context(offline=True, locale="ko-KR")
            context.on("request", lambda r: errors.append("request") if not r.url.startswith("file:") else None)
            page = context.new_page()
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            count = check(page, opts.html.resolve(), opts.archive.resolve(), opts.dest)
            assert not errors, errors
            print(json.dumps({"chrome": browser.version, "layouts": count, "external_requests": 0,
                              "late_success_ignored": ["reset", "replace"],
                              "file_errors": ["size", "hash", "crypto unavailable", "crypto error"]}))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
