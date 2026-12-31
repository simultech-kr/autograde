"""Check unselected, selected and printed institutional intake commands in offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from itertools import product
import os
from pathlib import Path
import sys
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_connection_guide import THEMES, WIDTHS
from scripts import build_assisted_delivery as kit
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path


def check(media, desk, output=None):
    verified = kit.publish(media, desk, verify=True)
    if output:
        assert output.resolve() == output and not output.is_relative_to(media) and not output.is_relative_to(desk)
        output.mkdir(mode=0o700)
    url = (desk / "START.html").as_uri()
    errors, images = [], {}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        context = chrome.new_context(java_script_enabled=False, offline=True, service_workers="block",
                                      accept_downloads=False, locale="ko-KR")
        context.route("**/*", lambda r: r.continue_() if r.request.url == url else r.abort())
        context.on("request", lambda r: errors.append(r.resource_type) if r.url != url else None)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        page.goto(url)
        page.set_default_timeout(2500)
        expect(page.locator("article:visible")).to_have_count(0)
        expect(page.locator("script,form,iframe,input:not([type=radio]),img,link")).to_have_count(0)
        page.keyboard.press("Tab")
        expect(page.locator("summary")).to_be_focused()
        page.keyboard.press("Enter")
        for key in ("tool_sha256", "manifest_sha256"):
            expect(page.locator("details")).to_contain_text(verified[key])
        page.keyboard.press("Space")
        page.keyboard.press("Tab")
        expect(page.locator("#new")).to_be_focused()
        page.keyboard.press("Space")
        expect(page.locator("article:visible")).to_have_count(0)
        page.keyboard.press("Tab")
        expect(page.locator("#standard")).to_be_focused()
        page.keyboard.press("Space")
        expect(page.locator("article.new.standard")).to_be_visible()
        page.keyboard.press("ArrowRight")
        expect(page.locator("article.new.google")).to_be_visible()
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 872})
            for color in THEMES:
                page.emulate_media(color_scheme=color)
                for mode, edition in product(("new", "upgrade"), kit.intake.EDITIONS):
                    page.locator("label[for=" + mode + "]").click()
                    page.locator("label[for=" + edition + "]").click()
                    article = page.locator("article:visible")
                    expect(article).to_have_count(1)
                    expect(article).to_have_class(mode + " " + edition)
                    assert ("prepare-new " in article.locator("pre").inner_text()) == (mode == "new")
                    expect(article).to_contain_text(kit.intake.server(edition))
                    assert article.locator("pre").inner_text().count("--expect " + edition) == 2
                    assert page.locator("body").evaluate("el => document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("article:visible pre, h1, header, aside, summary, fieldset").evaluate_all(
                        "xs => xs.every(x=>x.scrollWidth <= x.clientWidth + 1)")
                    assert page.locator("label, summary").evaluate_all(
                        "xs => xs.every(x=>x.getBoundingClientRect().height>=44)")
                    if output and (width, color, mode, edition) in (
                            (1366, "light", "new", "standard"), (390, "dark", "upgrade", "google")):
                        name = f"intake-{width}.png"
                        page.locator("fieldset").first.evaluate("el=>el.scrollIntoView()")
                        picture = page.screenshot(animations="disabled")
                        _write(output / name, picture)
                        images[name] = sha256(picture).hexdigest()
        page.emulate_media(media="print")
        expect(page.locator("article:visible")).to_have_count(1)
        expect(page.locator("article.upgrade.google")).to_be_visible()
        expect(page.locator("input:visible, label:visible")).to_have_count(0)
        context.close()
        assert not errors
        return dict(passed=True, chrome=chrome.version, layouts=len(WIDTHS)*len(THEMES)*len(kit.intake.EDITIONS)*2,
                    javascript=False, external_requests=0, keyboard=True, print_selection=True, images=images,
                    sha256sums=verified["sha256sums"], production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("desk", "media", "output"):
        cli.add_argument("--" + name, type=_cli_path, required=name != "output")
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -IB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(check(**vars(cli.parse_args())), sort_keys=True, indent=2))
