"""Extract the signed-desk layout offline and exercise it in Chrome. No install or network."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1])]
from scripts import build_service_opening as kit
from scripts.qa_files import _cli_path
from scripts.service_school import distribution

WIDTHS = (320, 390, 768, 1280)
THEMES = ("light", "dark")
HOSTS = {"mac": "macos", "ubuntu": "ubuntu"}


def check(media):
    archive = media / (kit.FOLDER + ".zip")
    details = kit.build(media, media / kit.FOLDER, check=True)
    config = dict(school=dict(sha256=details["zip_sha256"], size=details["zip_bytes"]),
                  entries=details["entries"])
    events, layouts = [], 0
    with TemporaryDirectory(prefix="ag-school-ui-") as temp:
        room = Path(temp).resolve() / "verified/classroom"
        room.mkdir(mode=0o700, parents=True)
        distribution.receipt.school(archive, config, room)
        path = room / "school/START.html"
        link = path.as_uri()
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            version = browser.version
            with browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                     reduced_motion="reduce", locale="ko-KR") as ctx:
                ctx.on("request", lambda r: events.append("request") if r.url != link else None)
                ctx.on("console", lambda m: events.append("error") if m.type == "error" else None)
                ctx.on("weberror", lambda _: events.append("exception"))
                page = ctx.new_page()
                page.set_default_timeout(4000)
                page.on("download", lambda _: events.append("download"))
                page.on("websocket", lambda _: events.append("socket"))
                page.goto(link)
                assert page.locator("#mac").is_checked()
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 810})
                    for theme in THEMES:
                        page.emulate_media(color_scheme=theme)
                        for selected, host in HOSTS.items():
                            other = "ubuntu" if selected == "mac" else "mac"
                            page.locator(f'label[for="{selected}"]').click()
                            assert page.locator("#" + selected).is_checked()
                            assert not page.locator("#" + other).is_checked()
                            assert page.locator("pre." + selected + ":visible").count() == 2
                            assert page.locator("." + other + ":visible").count() == 0
                            rendered = page.locator("main").inner_text()
                            assert f"institution-{host}.example.json" in rendered
                            assert f"deploy/{host}.sh setup-status" in rendered
                            assert f"deploy/{HOSTS[other]}.sh" not in rendered
                            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                            assert page.evaluate("Array.from(document.querySelectorAll('pre')).every(p=>p.scrollWidth<=p.clientWidth)")
                            layouts += 1
                page.locator("#ubuntu").press("ArrowLeft")
                assert page.locator("#mac").is_checked()
                for anchor in page.locator("nav a").all():
                    href = anchor.get_attribute("href")
                    anchor.click()
                    assert page.url == link + href and page.locator(href).is_visible()
                assert page.locator("nav a").count() == 4
                links = page.locator("a:not(nav a)").evaluate_all("es=>es.map(e=>e.href)")
                assert set(links) == {(room / rel).as_uri() for rel in (
                    "START.html", "components.html", "receipt.json",
                    "ready/Autograde-Institution-Python/START-HERE.md", "ready/portal-offline.html")}
                assert len(links) == 6
                page.emulate_media(media="print", color_scheme="light")
                assert page.locator("nav").is_hidden()
                assert page.locator("pre:visible").count() == 5
                commands = page.locator("pre").all_text_contents()
                assert len(commands) == 7
                for command in commands:
                    subprocess.run(["/bin/bash", "-n"], input=command, check=True, text=True)
                assert len(ctx.pages) == 1 and not ctx.cookies() and not events
                assert page.evaluate("!localStorage.length && !sessionStorage.length")
        kit.writer.verify(room / "school", kit.files(media))
        assert list(room.iterdir()) == [room / "school"]
    assert not Path(temp).exists() and layouts == 16
    return dict(passed=True, layouts=layouts, widths=WIDTHS, themes=THEMES, chrome=version, release=kit.RELEASE,
                keyboard_switch=True, print_selected_host_only=True, navigation=4, sibling_url_targets=5,
                bash_syntax=len(commands), external_requests=0, zip_sha256=kit.ARCHIVE, temporary_removed=True,
                guide_sha256=details["entries"]["START.html"], installed=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    print(json.dumps(check(args.media), sort_keys=True, indent=2))
