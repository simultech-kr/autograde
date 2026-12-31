"""Read-only, offline rehearsal of both gradebook maintenance guides in Chrome."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_connection_guide import EDITION, THEMES, WIDTHS
from scripts import build_gradebook_update as kit
from scripts.portal_update.assisted_diagnostics import CATALOG
from scripts.qa_files import _cli_path


def exercise(page, url, other):
    page.set_default_timeout(4000)
    page.goto(url)
    expect(page.locator("script,form,iframe,img,link")).to_have_count(0)
    expect(page.locator("#standard")).to_be_checked()
    steps = page.locator('a[href^="#"]')
    assert steps.count() == 17
    for link in steps.all():
        fragment = link.get_attribute("href")
        link.press("Enter")
        page.wait_for_url(url + fragment)
        expect(page.locator(fragment)).to_be_in_viewport()
    commands = page.locator("pre code").all_text_contents()
    assert len(commands) == 12
    for command in commands:
        assert "sudo" not in command and "nginx" not in command
        subprocess.run(["/bin/bash", "-n"], input=command, text=True, check=True)
    assert "upgrade-plan" in commands[2] and "rehearse-restore" in commands[5]
    for mode in ("rollback", "upgrade"):
        view = page.locator(f"#{mode}-command pre")
        check = page.locator(f"#{mode}-confirmed")
        expect(view).to_be_hidden()
        check.press("Space")
        expect(view).to_be_visible()
        check.press("Space")
        expect(view).to_be_hidden()

    for code in kit.ADVICE:
        page.goto(url + "#" + code)
        expect(page.locator("#" + code)).to_be_in_viewport()
    expect(page.locator("#rollback")).to_contain_text(kit.ACTION)
    article = page.locator("#support article")
    codes = {**CATALOG, **kit.ADVICE}
    assert sorted(article.locator("dt code").all_text_contents()) == sorted(
        ["previous_restored", "recovery_required", "unknown", *codes])
    for code, (_, message, remedy) in codes.items():
        row = article.locator("#" + code)
        expect(row).to_contain_text(message)
        expect(row).to_contain_text(remedy)
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for edition in EDITION:
                page.locator("#" + edition).check()
                panel = page.locator("[data-edition]:visible")
                expect(panel).to_have_attribute("data-edition", edition)
                expect(panel.locator(".pin")).to_have_text([kit.PIN, kit.release.INSTALLERS[edition, 2]])
                assert f'tool="$media/{kit.FOLDER}/{kit.NAME}"' in panel.locator("pre").text_content()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator("nav a,label,#support summary").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                assert page.locator("dd,dt,.gate,pre:visible,.pin:visible,nav a,label").evaluate_all(
                    """els=>els.every(e=>e.scrollWidth<=e.clientWidth+1 &&
                    e.getBoundingClientRect().left>=0 && e.getBoundingClientRect().right<=innerWidth+1)""")
    page.emulate_media(media="print")
    expect(page.locator("nav")).to_be_hidden()
    for mode in ("upgrade", "rollback"):
        expect(page.locator(f"#{mode}-command pre")).to_be_visible()
    expect(page.locator("[data-edition]:visible")).to_have_attribute("data-edition", "google")
    page.emulate_media(media="screen")
    page.locator("a.platform").press("Enter")
    page.wait_for_url(other)


def check(folder):
    archive, _ = kit.pack(folder, check=True)
    urls = [(folder / name).as_uri() for name in ("START.html", "Mac.html")]
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for index, url in enumerate(urls):
            context = chrome.new_context(offline=True, java_script_enabled=False, service_workers="block",
                                         accept_downloads=False, locale="ko-KR")
            context.route("**/*", lambda r: r.continue_() if r.request.url in urls else r.abort())
            context.on("request", lambda r: errors.append(r.resource_type) if r.url not in urls else None)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(type(e).__name__))
            page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
            exercise(page, url, urls[1-index])
            context.close()
        assert not errors
        assert kit.pack(folder, check=True)[0] == archive
        return dict(passed=True, chrome=chrome.version, platforms=["Ubuntu 24.04", "Mac"], widths=WIDTHS,
                    layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*2, javascript=False, external_requests=0,
                    archive_sha256=archive, keyboard_links_per_page=18, bash_blocks_per_page=12,
                    gradebook_links=sorted(kit.ADVICE), codes_per_page=len(CATALOG)+len(kit.ADVICE),
                    print_checked=True, production_approved=False, updater_sha256=kit.PIN)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--guide", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(check(cli.parse_args().guide), sort_keys=True, indent=2))
