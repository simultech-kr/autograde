"""Compare the offline Ubuntu guide to the delivered checkers and operator ZIPs.

Run python3.12 -IB tests/isolated/check_field_guide.py --kit DIR --output NEW_DIR.
The server ZIPs should be under ../output or a separate --media directory.
No tool, server, Docker command or code from the HTML is executed.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from itertools import product
import json
import os
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_field_check
from scripts.delivery_signature.verify import _regular
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated.field_profiles import profile, select_release


WIDTHS = (320, 390, 640, 768, 1024, 1366)
THEMES = ("light", "dark")
CASES = tuple(product(("amd64", "arm64"), ("standard", "google"), ("reuse", "register")))
SHOTS = {("light", 1366): ("arm64", "standard", "reuse"),
         ("dark", 390): ("amd64", "google", "register")}


def _inputs(directory, media, *, kit=build_field_check):
    published = kit.metadata()
    for name, expected in published.items():
        _require(_read(directory / name, 128 << 10) == expected, "Guide or checksums changed")
    hashes = {}
    for folder, filename, choices, limit in (
            (directory, kit.app.PACKAGE, kit.PINS, kit.app.LIMIT),
            (media / kit.FOLDER, "Autograde-Portal-{}.zip", kit.app.PINS, 34 << 20)):
        for key, expected in choices.items():
            name = filename.format(key)
            with _regular(folder / name) as (handle, size):
                _require(0 < size <= limit and file_digest(handle, "sha256").hexdigest() == expected,
                         f"Check original {name}")
            hashes[name] = expected
    return published["START.html"], hashes


def _inspect(page, hashes, arch, edition, action, *, kit):
    tool = kit.app.PACKAGE.format(arch)
    archive = f"Autograde-Portal-{edition}.zip"
    destination = f"result-{edition}-{arch}"
    invoke = f"python3.12 -ISB {tool} --archive {archive}"
    run = f"{invoke} --run --output {destination}"
    if action == "register":
        run += " --install-grader"
    assert page.locator("dt:visible").all_inner_texts() == [tool, archive]
    assert page.locator(".digest:visible").all_inner_texts() == [hashes[tool], hashes[archive]]
    assert page.locator("code:visible").all_inner_texts() == [
        "dpkg --print-architecture", f"sha256sum {tool} {archive}", f"{invoke} --verify-only",
        f"{invoke} --check", run, f"{invoke} --verify-report {destination}"]
    assert page.locator("#run aside").is_visible() == (action == "register")
    assert page.locator("#report p[data-edition=google]").is_visible() == (edition == "google")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    boxes = "header,section,fieldset:visible,label:visible,code:visible,dd:visible,footer"
    assert page.locator(boxes).evaluate_all("""els => els.every(el =>
        el.getBoundingClientRect().left >= -1 && el.getBoundingClientRect().right <= innerWidth + 1 &&
        el.scrollWidth <= el.clientWidth + 1)""")


def _keyboard(page, hashes, *, kit):
    assert page.locator("code:visible").all_inner_texts() == ["dpkg --print-architecture"]
    assert page.locator(".prompt:visible").count() == 3
    assert not page.locator("input:checked").count()
    nav = page.locator("nav a")
    assert nav.evaluate_all("els => els.every(a => document.querySelector(a.hash))")
    nav.last.focus()
    for first, second in (("amd64", "arm64"), ("standard", "google"), ("reuse", "register")):
        page.keyboard.press("Tab")
        assert page.locator("#" + first + ":focus-visible").count() == 1
        assert page.locator("label:focus-within").evaluate("el => getComputedStyle(el).outlineWidth") == "3px"
        page.keyboard.press("ArrowRight")
        assert page.locator("#" + second + ":checked:focus").count() == 1
        if first == "amd64":
            assert not page.locator("code[data-step]:visible").count()
        elif first == "standard":
            assert not page.locator("code[data-step=run]:visible").count()
    _inspect(page, hashes, "arm64", "google", "register", kit=kit)
    page.keyboard.press("ArrowLeft")
    _inspect(page, hashes, "arm64", "google", "reuse", kit=kit)
    page.keyboard.press("Tab")
    assert page.locator("summary:focus-visible").count() == 1
    for opened in (True, False):
        page.keyboard.press("Enter")
        assert page.locator("details").evaluate("el => el.open") is opened


def _capture(page, width):
    # A single viewport avoids repeated tiles from Chrome's full-page stitching.
    height = page.evaluate("""Math.max(document.documentElement.scrollHeight,
        Math.ceil(document.querySelector('footer').getBoundingClientRect().bottom + scrollY))""")
    page.set_viewport_size({"width": width, "height": height})
    assert page.evaluate("""document.documentElement.scrollHeight === innerHeight &&
        document.querySelector('header').getBoundingClientRect().top === 0 &&
        document.querySelector('footer').getBoundingClientRect().bottom <= innerHeight""")
    shot = page.screenshot(animations="disabled")
    assert int.from_bytes(shot[16:20]) == width and int.from_bytes(shot[20:24]) == height
    page.set_viewport_size({"width": width, "height": 900})
    return shot


def _browser(html, hashes, *, kit):
    events, images = [], {}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        ctx = browser.new_context(locale="ko-KR", java_script_enabled=False, offline=True, service_workers="block")
        ctx.on("request", lambda request: events.append(request.resource_type))
        ctx.route("**/*", lambda route: route.abort())
        page = ctx.new_page()
        page.on("pageerror", lambda _: events.append("pageerror"))
        page.on("console", lambda msg: events.append(msg.type) if msg.type == "error" else None)
        page.set_default_timeout(4000)
        page.set_content(html.decode("utf-8"))
        assert page.locator("main h1").count() == 1 and kit.RELEASE in page.locator(".version").inner_text()
        assert not page.locator("script,iframe,link,object,embed,form,img").count()
        _keyboard(page, hashes, kit=kit)
        backgrounds = set()
        for theme in THEMES:
            page.emulate_media(color_scheme=theme, media="screen")
            backgrounds.add(page.locator("body").evaluate("el => getComputedStyle(el).backgroundColor"))
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 900})
                for case in CASES:
                    for key in case:
                        page.locator("#" + key).check()
                    _inspect(page, hashes, *case, kit=kit)
                    if SHOTS.get((theme, width)) == case:
                        images[f"guide-{width}.png"] = _capture(page, width)
        assert len(backgrounds) == 2 and len(images) == len(SHOTS)
        page.set_viewport_size({"width": 780, "height": 1100})
        page.emulate_media(media="print")
        assert not page.locator("nav").is_visible()
        for case in CASES:
            for key in case:
                page.locator("#" + key).check()
            _inspect(page, hashes, *case, kit=kit)
        ctx.close()
        assert not events
        return images, browser.version


def check(args):
    kit = profile(args.release)
    _require(args.output.parent.resolve(strict=True) == args.output.parent and not os.path.lexists(args.output)
             and not args.output.is_relative_to(args.kit) and not args.output.is_relative_to(args.media / kit.FOLDER),
             "Use a new output directory outside the original packages")
    html, hashes = _inputs(args.kit, args.media, kit=kit)
    images, version = _browser(html, hashes, kit=kit)
    _require(_inputs(args.kit, args.media, kit=kit) == (html, hashes), "Delivery changed during verification")
    info = dict(passed=True, production_approved=False, release=kit.RELEASE, widths=WIDTHS, themes=THEMES,
                selection_combinations=len(CASES), screen_checks=len(CASES) * len(WIDTHS) * len(THEMES),
                print_checks=len(CASES), keyboard_navigation=True, javascript_enabled=False, external_requests=0,
                chrome=version, guide_sha256=sha256(html).hexdigest(), files=hashes,
                images={name: sha256(raw).hexdigest() for name, raw in images.items()})
    args.output.mkdir(mode=0o700)
    for name, raw in images.items():
        _write(args.output / name, raw)
        assert _read(args.output / name, 4 << 20) == raw
    raw = (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()
    _write(args.output / "summary.json", raw)
    assert _read(args.output / "summary.json", 1 << 16) == raw
    print("Checked", info["screen_checks"], "offline choices,", info["print_checks"], "print choices and keyboard")


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    select_release(parser)
    parser.add_argument("--kit", required=True, type=_cli_path)
    parser.add_argument("--media", type=_cli_path, default=ROOT.parent / "output")
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and
            sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as a regular user")
    os.umask(0o077)
    check(args)
