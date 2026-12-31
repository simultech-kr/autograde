"""Exercise both offline maintenance pages and their support instructions in Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_connection_guide import EDITION, THEMES, WIDTHS
from scripts import build_assisted_update as kit
from scripts.institution_receiving.receive import _write
from scripts.portal_update.assisted_diagnostics import CATALOG
from scripts.qa_files import _cli_path


def capture(output, images, name, page):
    if output:
        picture = page.screenshot(animations="disabled")
        assert len(picture) < 1 << 20
        _write(output / name, picture)
        images[name] = sha256(picture).hexdigest()


def exercise(page, url, sibling, output, images):
    page.goto(url)
    page.set_default_timeout(3500)
    expect(page.locator("script,form,iframe,link,img,input:not([type=radio]):not([type=checkbox])")).to_have_count(0)
    links = page.locator('a[href^="#"]')
    targets = links.evaluate_all("ls=>ls.map(a=>a.getAttribute('href'))")
    assert len(targets) == 17 and targets[:8] == [
        "#prepare", "#plan", "#backup", "#apply", "#proxy", "#verify", "#rollback", "#recover"]
    commands = page.locator("pre code").all_text_contents()
    assert len(commands) == 12
    for body in commands:
        subprocess.run(["/bin/bash", "-n"], input=body, text=True, check=True)
    assert not any("sudo" in cmd or "nginx" in cmd for cmd in commands)
    assert "classroom_update upgrade-plan" in commands[2]
    assert "rehearse-restore" in commands[5]
    expect(page.locator("a.platform")).to_have_count(1)
    expect(page.locator("#standard")).to_be_checked()
    summary = page.locator("#support summary")
    article = page.locator("#support article")
    expect(article).to_be_hidden()
    summary.press("Enter")
    expect(article).to_be_visible()
    assert article.locator("dt code").all_text_contents() == [
        "previous_restored", "recovery_required", "unknown", *sorted(CATALOG)]
    for code, (stage, description, action) in CATALOG.items():
        row = article.locator("dl div").filter(has=page.get_by_text(code, exact=True))
        expect(row).to_contain_text(description)
        expect(row).to_contain_text(action)
    for mode in ("upgrade", "rollback"):
        expect(page.locator(f"#{mode}-command pre")).to_be_hidden()
        box = page.locator(f"#{mode}-confirmed")
        box.press("Space")
        expect(page.locator(f"#{mode}-command pre")).to_be_visible()
        other = "rollback" if mode == "upgrade" else "upgrade"
        expect(page.locator(f"#{other}-command pre")).to_be_hidden()
        box.press("Space")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        for theme in THEMES:
            page.emulate_media(color_scheme=theme)
            for edition in EDITION:
                page.locator("#" + edition).check()
                active = page.locator("[data-edition]:visible")
                expect(active).to_have_attribute("data-edition", edition)
                expect(active.locator(".pin")).to_have_text([kit.PIN, kit.reviewed.connection_release.INSTALLERS[edition, 2]])
                assert f'tool="$media/{kit.FOLDER}/{kit.NAME}"' in active.locator("pre").text_content()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                bad = page.locator("#support summary,#support dd,#support dt,pre:visible,.pin:visible,nav a,label,.meter").evaluate_all(
                    """items => items.filter(e=>e.scrollWidth>e.clientWidth+1 ||
                       e.getBoundingClientRect().right>innerWidth+1 || e.getBoundingClientRect().left<0)
                       .map(e=>e.tagName + ' ' + e.innerText.substring(0,36))""")
                assert not bad, (width, theme, edition, bad[:3])
                assert page.locator("nav a,label,#support summary").evaluate_all(
                    "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
                if url.endswith("START.html") and (width, theme, edition) == (1366, "light", "standard"):
                    page.evaluate("scrollTo(0,0)")
                    capture(output, images, "desktop.png", page)
                    summary.evaluate("el=>el.scrollIntoView()")
                    capture(output, images, "diagnosis.png", page)
                if url.endswith("Mac.html") and (width, theme, edition) == (390, "dark", "google"):
                    summary.evaluate("el=>el.scrollIntoView()")
                    capture(output, images, "mobile.png", page)
    summary.press("Space")
    expect(article).to_be_hidden()
    for i, fragment in enumerate(targets):
        links.nth(i).press("Enter")
        page.wait_for_url(url + fragment)
        assert page.locator(fragment).evaluate("el=>el.getBoundingClientRect().top>=0 && el.getBoundingClientRect().top<innerHeight")
    page.emulate_media(media="print")
    for mode in ("upgrade", "rollback"):
        expect(page.locator(f"#{mode}-command pre")).to_be_visible()
    expect(page.locator("nav")).to_be_hidden()
    expect(page.locator("[data-edition]:visible")).to_have_attribute("data-edition", "google")
    page.emulate_media(media="screen")
    page.goto(url + "#UPD-BACKUP-STALE")
    expect(article).to_be_visible()
    expect(page.locator("#UPD-BACKUP-STALE")).to_be_in_viewport()
    page.locator("a.platform").press("Enter")
    page.wait_for_url(sibling)
    expect(page.locator("#support")).to_be_visible()


def main(guide, output):
    kit.build(guide, check=True)
    if output:
        assert output.resolve() == output and not output.is_relative_to(guide)
        output.mkdir(mode=0o700)
    urls = [(guide / name).as_uri() for name in ("START.html", "Mac.html")]
    errors, images = [], {}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for index, url in enumerate(urls):
            context = chrome.new_context(offline=True, java_script_enabled=False, service_workers="block",
                                         accept_downloads=False, locale="ko-KR")
            context.route("**/*", lambda r: r.continue_() if r.request.url in urls else r.abort())
            context.on("request", lambda r: errors.append(r.resource_type) if r.url not in urls else None)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(type(e).__name__))
            page.on("console", lambda m: errors.append(m.type) if m.type == "error" else None)
            exercise(page, url, urls[1-index], output, images)
            context.close()
        assert not errors, errors
        return dict(passed=True, chrome=chrome.version, platforms=["Ubuntu 24.04", "Mac"],
                    layouts=len(WIDTHS)*len(THEMES)*len(EDITION)*2, javascript=False, external_requests=0,
                    images=images, keyboard_links_per_page=18, bash_blocks_per_page=12, codes_per_page=len(CATALOG),
                    direct_code_link=True, print_checked=True, production_approved=False, updater_sha256=kit.PIN)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--guide", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -IB as an ordinary account.")
    os.umask(0o077)
    print(json.dumps(main(args.guide, args.output), sort_keys=True, indent=2))
