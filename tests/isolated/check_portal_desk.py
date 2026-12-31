"""Use the actual ZIP in offline Chrome. No installation or live classroom access."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_site_review import exercise, inspect, locked, report
from scripts import build_portal_desk as kit
from scripts.portal_desk.commands import command, EDITIONS, MODES, PLATFORMS
from scripts.qa_files import _cli_path

WIDTHS = (320, 375, 390, 560, 561, 768, 920, 921, 1024, 1366)
THEMES = ("light", "dark")


def layout(page, selectors):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    failures = page.locator(selectors).evaluate_all(
        """els=>els.filter(el=>el.getBoundingClientRect().height<44 || el.scrollWidth>el.clientWidth+1)
        .map(el=>[el.tagName,el.id,el.innerText.slice(0,25),el.scrollWidth,el.clientWidth])""")
    assert not failures, (page.viewport_size, failures)


def routes(page, desk, field, temp):
    page.goto(desk)
    expect(page.locator("#command")).to_be_empty()
    expect(page.locator("#copy")).not_to_be_visible()
    for edition, platform in product(EDITIONS, PLATFORMS):
        page.locator(f'input[value="{edition}"]').check()
        page.locator(f'input[value="{platform}"]').check()
        page.locator('[data-mode="new"]').press("Enter")
        page.locator("#continue").press("Enter")
        expect(page.locator('[data-mode="site"]')).to_have_attribute("aria-pressed", "true")
        page.locator("#openSite").press("Enter")
        page.wait_for_url(field + "?platform=" + platform + "#" + edition)
        expect(page.locator("input[name=edition]:disabled")).to_have_count(2)
        expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
        expect(page.locator("#command")).to_contain_text("--expect " + edition)
        for target, link in zip(("start", "result", "classroom", "finish"), page.locator("nav a").all(), strict=True):
            link.press("Enter")
            expect(page.locator("#" + target)).to_be_in_viewport()
        live = report("site", edition)["report_live"]
        page.locator('[value="live"]').check()
        inspect(page, live)
        first = page.locator("#tasks input").first
        first.check()
        page.locator("#deskBack").click()
        page.locator("#cancel").click()
        expect(first).to_be_checked()
        page.locator("#deskBack").click()
        page.locator("#agree").click()
        page.wait_for_url(desk + "#site-" + edition + "-" + platform)
        expect(page.locator("input[name=platform]:checked")).to_have_value(platform)
        expect(page.locator("input[name=edition]:checked")).to_have_value(edition)

    for edition in EDITIONS:
        page.goto(field + "#" + edition)
        assert exercise(page, edition, temp) == [8, 10]
        page.locator('[value="live"]').check()
        inspect(page, report("site", edition)["report_live"])
        page.locator("#tasks input").first.check()
        other = "google" if edition == "standard" else "standard"
        page.goto(field + "#" + other)
        locked(page)
        expect(page.locator("#command")).to_contain_text("--expect " + other)
        expect(page.locator("#reference")).not_to_be_visible()
        expect(page.locator("#input")).to_have_value("")
    for suffix in ("#bad", "#constructor", "#google-extra", ""):
        page.goto(field + suffix)
        expect(page.locator("#chooseSite")).to_be_visible()
        expect(page.locator("main")).not_to_be_visible()
        expect(page.locator("#command")).to_be_empty()
    page.goto(desk)
    # No access to the desktop clipboard in an automated check.
    page.evaluate("""() => Object.defineProperty(navigator, "clipboard",
                   {value:{writeText:()=>Promise.reject(new Error("unavailable"))}})""")
    page.locator('[value="google"]').check()
    page.locator('[value="mac"]').check()
    page.locator("#copy").press("Enter")
    expect(page.locator("#copied")).to_contain_text("직접 복사")
    assert page.evaluate("window.getSelection().toString()") == command("new", "google", "mac")
    page.locator('[data-mode="upgrade"]').press("Enter")
    expect(page.locator("#copied")).to_be_empty()


def sizes(page, desk, field):
    page.goto(desk)
    checked = set()
    total = 0
    for width, theme in product(WIDTHS, THEMES):
        page.set_viewport_size({"width": width, "height": 880})
        page.emulate_media(color_scheme=theme)
        for edition, platform, task in product(EDITIONS, PLATFORMS, MODES):
            page.locator(f'input[value="{edition}"]').check()
            page.locator(f'input[value="{platform}"]').check()
            page.locator('[data-mode="' + task + '"]').click()
            text = page.locator("#command").text_content()
            assert text == command(task, edition, platform)
            if text not in checked:
                subprocess.run(["/bin/bash", "-n"], input=text, text=True, check=True)
                checked.add(text)
            if task in ("new", "upgrade"):
                page.locator("summary").click()
                expect(page.locator("#installer")).to_contain_text(edition + ".zip")
                if task == "upgrade":
                    expect(page.locator("#result")).to_contain_text("Mac.html" if platform == "mac" else "START.html")
                else:
                    expect(page.locator("#result")).to_contain_text("500" if edition == "google" else "499")
            elif task == "site":
                expect(page.locator("#openSite")).to_have_attribute("href", f"site/START.html?platform={platform}#{edition}")
            layout(page, "label, button:visible, a:visible, summary:visible")
            total += 1
    for edition in EDITIONS:
        page.goto(field + "#" + edition)
        for width, theme, scope in product(WIDTHS, THEMES, ("local", "live")):
            page.set_viewport_size({"width": width, "height": 880})
            page.emulate_media(color_scheme=theme)
            page.locator(f'input[value="{scope}"]').check()
            layout(page, "nav a, #deskBack, .choices label, button:visible, #tasks label, summary:visible")
            assert page.locator("#command").text_content().count("--expect " + edition) == (2 if scope == "live" else 1)
            total += 1
    return total


def check(media, output=None):
    errors = []
    with TemporaryDirectory(prefix="ag-desk-") as temp, sync_playwright() as pw:
        base = Path(temp).resolve()
        folder = output or base / kit.FOLDER
        result = kit.build(media, folder, check=bool(output))
        unpacked = base / "고객 도구"
        archive = folder.with_suffix(".zip")
        assert sha256(archive.read_bytes()).hexdigest() == result["zip_sha256"]
        with ZipFile(archive) as bundle:
            bundle.extractall(unpacked)
        client = unpacked / kit.FOLDER
        kit.verify(client, kit.files(media))
        desk, field = (client / "START.html").as_uri(), (client / "site/START.html").as_uri()
        allowed = {desk, field, *(field + "?platform=" + p for p in PLATFORMS)}
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            ctx = browser.new_context(offline=True, service_workers="block", accept_downloads=True, locale="ko-KR")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.partition("#")[0] in allowed else r.abort())
            ctx.on("request", lambda r: errors.append(r.resource_type) if r.url.partition("#")[0] not in allowed else None)
            page = ctx.new_page()
            page.set_default_timeout(4000)
            page.on("pageerror", lambda e: errors.append(str(e)[:100]))
            page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
            routes(page, desk, field, base)
            layouts = sizes(page, desk, field)
            assert page.evaluate("!localStorage.length && !sessionStorage.length")
            assert not errors, errors
            version = browser.version
            ctx.close()
        kit.verify(client, kit.files(media))
    assert not os.path.lexists(temp)
    return dict(result, chrome=version, passed=True, external_requests=0, installations=0,
                layouts=layouts, widths=list(WIDTHS), themes=list(THEMES), editions=list(EDITIONS),
                checked_existing_reports=True, printed_expiry=True, temporary_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
