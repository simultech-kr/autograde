"""Exercise the integrated desk from its actual ZIP in an offline browser."""
from argparse import ArgumentParser
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_portal_desk as baseline
from check_history_site_guide import exercise, inspect, locked, replay
from scripts import build_history_desk as kit
from scripts.build_gradebook_delivery import _private
from scripts.portal_desk.commands import command, EDITIONS, MODES, PLATFORMS
from scripts.qa_files import _cli_path


def lookup(page, desk, edition):
    other = "standard" if edition == "google" else "google"
    page.goto(desk)
    expect(page.locator("#terminal")).to_be_hidden()
    page.locator('[data-mode="upgrade"]').press("Enter")
    page.locator('[value="mac"]').check()
    old = kit.MANIFESTS[kit.PREVIOUS][edition][:16]
    current = kit.MANIFESTS[kit.VERSION][edition][:16]
    field = page.locator("#fingerprint")
    for value in ("f" * 16, "0" * 64, "12ab", "current", "    "):
        field.fill(value)
        expect(page.locator("#command")).to_be_empty()
        expect(page.locator("#terminal")).to_be_hidden()
        expect(page.locator("#continue")).to_be_hidden()
        expect(page.locator("#prepare")).to_be_hidden()
        expect(field).to_have_attribute("aria-invalid", "true")
    field.fill(" " + old.upper() + " ")
    expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
    expect(page.locator("#matched")).to_contain_text(kit.PREVIOUS)
    expect(page.locator("#command")).to_contain_text("--expect " + edition)
    page.locator(f'[value="{other}"]').check()
    expect(page.locator("#command")).to_be_empty()
    expect(page.locator("#matched")).to_contain_text("선택한 판과 다릅니다")
    expect(page.locator("#manifest")).to_be_hidden()
    page.locator("#clearFingerprint").press("Enter")
    expect(field).to_have_value("")
    expect(page.locator("#command")).to_contain_text("--expect " + other)
    page.locator(f'[value="{edition}"]').check()
    field.fill(current)
    expect(page.locator("#matched")).to_contain_text(kit.VERSION)
    expect(page.locator("#command")).to_be_empty()
    page.locator("#openCurrent").press("Enter")
    expect(page.locator("#openSite")).to_have_attribute("href", "site/START.html?platform=mac#" + edition)
    expect(field).to_be_hidden()
    page.locator('[data-mode="upgrade"]').press("Enter")
    expect(field).to_have_value(current)
    expect(page.locator("#command")).to_be_empty()
    expect(page.locator("#manifest")).to_be_hidden()
    field.fill(old)
    page.locator('[data-mode="help"]').press("Enter")
    expect(field).to_be_hidden()
    expect(page.locator("#command")).to_contain_text("Start.py help")
    page.reload()
    expect(field).to_have_value("")
    assert not page.evaluate("localStorage.length || sessionStorage.length")


def routes(page, desk, field, temp):
    for edition in EDITIONS:
        lookup(page, desk, edition)
        page.goto(field + "#" + edition)
        assert exercise(page, edition, temp) == (12 if edition == "standard" else 13)
        page.locator('[value="live"]').check()
        inspect(page, replay(edition))
        page.locator("#tasks input").first.check()
        other = "google" if edition == "standard" else "standard"
        page.goto(field + "#" + other)
        locked(page)
        expect(page.locator("#input")).to_have_value("")
        expect(page.locator("#command")).to_contain_text("--expect " + other)
    for suffix in ("#bad", "#constructor", "#google-extra", ""):
        page.goto(field + suffix)
        expect(page.locator("#chooseSite")).to_be_visible()
        expect(page.locator("main")).to_be_hidden()
        expect(page.locator("#command")).to_be_empty()
    page.goto(desk)
    for edition, platform in product(EDITIONS, PLATFORMS):
        page.locator(f'input[value="{edition}"]').check()
        page.locator(f'input[value="{platform}"]').check()
        page.locator('[data-mode="new"]').press("Enter")
        page.locator("#continue").press("Enter")
        page.locator("#openSite").press("Enter")
        page.wait_for_url(field + "?platform=" + platform + "#" + edition)
        expect(page.locator("input[name=edition]:disabled")).to_have_count(2)
        expect(page.locator("input[name=edition]:checked")).to_have_value(edition)
        for target, link in zip(("start", "result", "classroom", "finish"), page.locator("nav a").all(), strict=True):
            link.press("Enter")
            expect(page.locator("#" + target)).to_be_in_viewport()
        page.locator('[value="live"]').check()
        inspect(page, replay(edition))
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
    page.goto(desk)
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
    total = 0
    checked = set()
    for width, theme in product(baseline.WIDTHS, baseline.THEMES):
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
                expect(page.locator("#manifest")).to_contain_text(kit.supplier.intake.ARCHIVE)
                if task == "upgrade":
                    page.locator("#fingerprint").fill(kit.MANIFESTS[kit.PREVIOUS][edition][:16])
                    expect(page.locator("#result")).to_contain_text("Mac.html" if platform == "mac" else "START.html")
                    expect(page.locator("#result")).to_contain_text(kit.VERSION)
                else:
                    expect(page.locator("#result")).to_contain_text("502개" if edition == "google" else "501개")
                if task == "upgrade":
                    page.locator("#clearFingerprint").click()
            elif task == "site":
                expect(page.locator("#openSite")).to_have_attribute("href", f"site/START.html?platform={platform}#{edition}")
            if platform == "ubuntu":
                expect(page.locator("#notice")).to_contain_text("시험 장비")
            baseline.layout(page, "label:visible, button:visible, a:visible, summary:visible")
            total += 1
    for edition in EDITIONS:
        page.goto(field + "#" + edition)
        for width, theme, scope in product(baseline.WIDTHS, baseline.THEMES, ("local", "live")):
            page.set_viewport_size({"width": width, "height": 880})
            page.emulate_media(color_scheme=theme)
            page.locator(f'input[value="{scope}"]').check()
            baseline.layout(page, "nav a, #deskBack, .choices label, button:visible, #tasks label, summary:visible")
            assert page.locator("#command").text_content().count("--expect " + edition) == (2 if scope == "live" else 1)
            total += 1
    return total


def check(media, output):
    browser = _private(baseline, "7c43ea36ae55725053c8574c8e1a54aec0106962d99b33cf7cb930dccdb00ab8")
    browser.kit, browser.routes, browser.sizes = kit, routes, sizes
    result = browser.check(media, output)
    assert result["layouts"] == 400 and result["temporary_removed"]
    return dict(result, support_lookup=True, mismatches_blocked=True, replayed_route_flags=True,
                tasks={"standard": 12, "google": 13}, distribution_zip=bool(output))


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
