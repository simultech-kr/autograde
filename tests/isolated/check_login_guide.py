"""Check the offline guide from the distributed update kit. No deployment commands run."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.institution_receiving.receive import _write
from scripts.portal_update import login_guide, login_release
from scripts.qa_files import _cli_path, _read, _require

WIDTHS = (320, 390, 640, 641, 768, 1024, 1366)
KIND = ("standard", "google")
TARGET = login_release.COMMITS[2][:12]


def check(document, pin, output):
    errors, images = [], {}
    with sync_playwright() as engine, engine.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        context = chrome.new_context(offline=True, java_script_enabled=False, service_workers="block", locale="ko-KR")
        context.on("request", lambda request: errors.append(request.resource_type))
        context.route("**/*", lambda route: route.abort())
        page = context.new_page()
        page.set_default_timeout(3000)
        page.set_content(document.decode("utf-8"))
        expect(page.locator("script,form,iframe,link")).to_have_count(0)
        links = page.locator('a')
        destinations = links.evaluate_all("links => links.map(a => a.getAttribute('href'))")
        assert destinations[:7] == ["#prepare", "#plan", "#backup", "#apply", "#verify", "#rollback", "#recover"]
        for target in set(destinations):
            assert target.startswith('#')
            expect(page.locator(target)).to_have_count(1)
        commands = page.locator("pre code").all_text_contents()
        assert len(commands) == 12
        for snippet in commands:
            subprocess.run(["/bin/bash", "-n"], input=snippet, text=True, check=True,
                           env={"PATH": "/usr/bin:/bin"})
        assert all(f"classroom_update {command}" in "\n".join(commands) for command in (
            "upgrade-plan", "upgrade --backup", "rollback-plan", "rollback --backup", "recover-upgrade"))
        expect(page.locator('#standard')).to_be_checked()
        for width in WIDTHS:
            page.set_viewport_size(dict(width=width, height=900))
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for edition in KIND:
                    page.locator("#" + edition).check()
                    selected = page.locator("[data-edition]:visible")
                    expect(selected).to_have_count(1)
                    expect(selected).to_have_attribute("data-edition", edition)
                    expect(selected.locator(".pin")).to_have_text([pin, login_release.INSTALLERS[edition, 2]])
                    command = selected.locator("pre").text_content()
                    assert f'Autograde-Portal-{edition}.zip' in command and f'Autograde-Update-{TARGET}.pyz' in command
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, edition)
                    assert page.locator("pre:visible,.pin:visible,nav a,label").evaluate_all(
                        "els=>els.every(el=>el.scrollWidth<=el.clientWidth+1 &&"
                        " el.getBoundingClientRect().right<=innerWidth+1)")
                    if output and (width, theme, edition) in ((390, "dark", "google"), (1366, "light", "standard")):
                        page.evaluate("scrollTo(0,0)")
                        raw = page.screenshot(animations="disabled")
                        name = f"guide-{width}.png"
                        _write(output / name, raw)
                        assert raw == _read(output / name, 1 << 20)
                        images[name] = sha256(raw).hexdigest()
            assert page.locator("nav a,label").evaluate_all(
                "els=>els.every(el=>el.getBoundingClientRect().height>=44)")
        page.locator("#standard").focus()
        page.keyboard.press("Space")
        page.keyboard.press("ArrowRight")
        expect(page.locator("#google")).to_be_checked()
        for index, target in enumerate(destinations):
            links.nth(index).click()
            assert page.evaluate("location.hash") == target
            expect(page.locator(target)).to_be_in_viewport()
        assert not errors
        return dict(passed=True, production_approved=False, chrome=chrome.version, widths=WIDTHS,
                    themes=["light", "dark"], editions=KIND, external_requests=0, javascript_enabled=False,
                    bash_syntax_blocks=len(commands), anchor_links=len(destinations), images=images,
                    guide_sha256=sha256(document).hexdigest(), updater_sha256=pin)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kit", required=True, type=_cli_path, help="Folder containing START.html and updater")
    parser.add_argument("--output", type=_cli_path, help="New private folder for screenshots and summary")
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Use an ordinary account and python3.12 -IB")
    kit = args.kit
    _require(kit.resolve(strict=True) == kit, "Check the physical kit directory.")
    pin = sha256(_read(kit / f"Autograde-Update-{TARGET}.pyz", 2 << 20)).hexdigest()
    document = _read(kit / "START.html", 128 << 10)
    assert document == login_guide.render(pin).encode()
    for edition in KIND:
        zip_path = kit.parent / f"Autograde-Portal-Python-{TARGET}/Autograde-Portal-{edition}.zip"
        assert sha256(_read(zip_path, 34 << 20)).hexdigest() == login_release.INSTALLERS[edition, 2]
    if args.output:
        _require(args.output.parent.resolve(strict=True) == args.output.parent and not args.output.is_relative_to(kit.parent),
                 "Choose a new physical directory outside the distribution.")
        args.output.mkdir(mode=0o700)
    result = json.dumps(check(document, pin, args.output), indent=2, sort_keys=True)
    if args.output:
        _write(args.output / "summary.json", (result + "\n").encode())
    print(result)


if __name__ == "__main__":
    os.umask(0o077)
    main()
