"""Recheck the .62 internal handout from file:// in an offline, temporary Chrome profile."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sys
from urllib.parse import unquote

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.build_compact_portal import sums
from scripts.delivery_signature.verify import _regular
from scripts.institution_receiving import receive
from scripts.portal_update import receipt_install as spec
from scripts.qa_files import _cli_path, _read, _require
from scripts.receipt_source.institution import HANDOFF, ISSUED

START = "START.html"
DOCS = ("SHA256SUMS", "UPDATE.md", "REPLACEMENT.md")
FRAGMENTS = ("#main", "#verify", "#upgrade", "#replacement")
WIDTHS = (320, 375, 720, 768, 928, 1024, 1366)
THEMES = ("light", "dark")
REPLACEMENT, = ISSUED.keys() - {spec.UPDATE}
LINKS = (*FRAGMENTS, "SHA256SUMS", "UPDATE.md", spec.UPDATE, "REPLACEMENT.md", REPLACEMENT)


def check_files(folder):
    expected = {START, *DOCS, *ISSUED}
    stamp = receive._directory(folder, expected)
    _require({entry.name for entry in folder.iterdir()} == expected, "Expected exactly six files")
    files = {name: _read(folder / name, 128 << 10) for name in (START, *DOCS)}
    _require(files[START] == _read(ROOT / "scripts/receipt_source/start.html", 64 << 10), "Unknown start page")
    for name, pin in ISSUED.items():
        with _regular(folder / name) as (stream, size):
            _require(0 < size <= 24 << 20 and file_digest(stream, "sha256").hexdigest() == pin, name)
    hashes = {name: sha256(data).hexdigest() for name, data in files.items() if name != "SHA256SUMS"}
    _require(files["SHA256SUMS"] == sums({**hashes, **ISSUED}), "Checksum list differs")
    _require(sha256(files["SHA256SUMS"]).hexdigest() == HANDOFF, "Unknown handout contents")
    return stamp, files


def check_links(page, width, theme):
    _require(page.evaluate("""width => document.documentElement.lang === 'ko' && !navigator.onLine
        && innerWidth === width && [document.documentElement, document.body,
        ...document.querySelectorAll('section, nav, .actions, dl, h1, h2, a')].every(
        e => e.scrollWidth <= e.clientWidth + 1)""", width), f"Layout or offline mode: {width}/{theme}")
    _require(page.evaluate("matchMedia('(prefers-color-scheme: dark)').matches") == (theme == "dark"), theme)
    expect(page.get_by_text("미서명 내부 시험본", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", level=1)).to_have_count(1)
    anchors = page.get_by_role("link")
    _require(anchors.evaluate_all("links => links.map(a => a.getAttribute('href'))") == list(LINKS), "Link order")
    for link, name in zip(anchors.all(), LINKS, strict=True):
        _require((link.get_attribute("download") is not None) == (name in ISSUED), name)
        page.keyboard.press("Tab")
        _require(link.evaluate("""a => {
            const s = getComputedStyle(a);
            return document.activeElement === a && a.matches(':focus-visible') && a.innerText.trim()
                && parseFloat(s.outlineWidth) >= 2 && s.outlineStyle !== 'none'
                && Array.from(a.getClientRects()).some(r => r.left >= 0 && r.right <= innerWidth
                    && r.bottom > 0 && r.top < innerHeight
                    && a.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2)));
        }"""), f"Keyboard focus: {width}/{theme} {name}")
    return page.evaluate("getComputedStyle(document.body).backgroundColor")


def navigate(page, folder, files):
    start = page.url
    for fragment in FRAGMENTS:
        link = page.locator(f'a[href="{fragment}"]')
        link.focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(start + fragment)
        target = page.locator(fragment)
        expect(target).to_be_focused()
        expect(target.get_by_role("heading").first).to_be_in_viewport()
    for name in DOCS:
        back = page.url
        link = page.locator(f'a[href="{name}"]')
        link.click()
        page.wait_for_url(lambda url: unquote(url) == unquote((folder / name).as_uri()))
        _require(page.locator("body").text_content().strip() == files[name].decode().strip(), name)
        page.go_back()
        expect(page).to_have_url(back)
        expect(link).to_be_in_viewport()


def download_zip(page, name, mobile):
    link = page.locator(f'a[href="{name}"]')
    with page.expect_download() as event:
        if mobile:
            link.tap()
        else:
            link.click()
    download = event.value
    try:
        _require(download.failure() is None and download.suggested_filename == name, "ZIP download failed")
        temporary = download.path()
        with temporary.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        _require(digest == ISSUED[name], f"Downloaded ZIP differs: {name}")
        return digest
    finally:
        download.delete()


def browser(folder, files, screenshots):
    allowed = {unquote((folder / name).as_uri()) for name in (START, *DOCS, *ISSUED)}
    errors, external = [], []
    images, downloads, colors = {}, {}, {}
    captures = {(1366, "light"): "desktop-light.png", (375, "dark"): "mobile-dark.png"}
    with sync_playwright() as p, p.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        for theme in THEMES:
            for width in WIDTHS:
                mobile = width <= 375
                with chrome.new_context(
                    locale="ko-KR", offline=True, service_workers="block", accept_downloads=True,
                    color_scheme=theme, viewport=dict(width=width, height=812 if mobile else 900),
                    is_mobile=mobile, has_touch=mobile,
                ) as ctx:
                    ctx.set_default_timeout(5000)
                    ctx.on("request", lambda r: external.append(r) if unquote(r.url) not in allowed else None)
                    page = ctx.new_page()
                    page.on("pageerror", errors.append)
                    page.goto((folder / START).as_uri())
                    if screenshots and (width, theme) in captures:
                        images[captures[width, theme]] = page.screenshot(full_page=True, animations="disabled")
                    colors[theme] = check_links(page, width, theme)
                    navigate(page, folder, files)
                    # Save just one copy per ZIP, one using touch and one using the mouse.
                    if (width, theme) in captures:
                        name = REPLACEMENT if mobile else spec.UPDATE
                        downloads[name] = download_zip(page, name, mobile)
                    _require(ctx.pages == [page] and not errors and not external, "Unexpected page, request or error")
        _require(colors["dark"] != colors["light"] and downloads == ISSUED, "Missing theme or download")
        return dict(chrome=chrome.version, widths=WIDTHS, themes=THEMES, views=len(WIDTHS)*len(THEMES),
                    keyboard_links_per_view=len(LINKS), fragments=FRAGMENTS, opened_and_returned=DOCS,
                    downloads=downloads, offline=True, errors=0, external_requests=0), images


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--folder", type=Path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--screenshots", type=_cli_path)
    args = cli.parse_args()
    _require(sys.flags.isolated and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0,
             "Run with python3.12 -IB as a regular user")
    _require(args.folder.is_absolute() and args.output != args.screenshots, "Use separate paths and an absolute folder")
    for path in (args.output, args.screenshots):
        if path:
            _require(path.parent.resolve(strict=True) == path.parent and not os.path.lexists(path)
                     and not path.is_relative_to(args.folder), "Use new output paths outside the handout")
    stamp, files = check_files(args.folder)
    summary, images = browser(args.folder, files, args.screenshots)
    _require(check_files(args.folder) == (stamp, files), "Handout changed during test")
    if args.screenshots:
        args.screenshots.mkdir(mode=0o700)
        for name, data in images.items():
            receive._write(args.screenshots / name, data)
            _require(_read(args.screenshots / name, len(data)) == data, "Screenshot verification failed")
    summary.update(passed=True, release=spec.VERSION, production_approved=False,
                   start_sha256=sha256(files[START]).hexdigest(), sums_sha256=sha256(files["SHA256SUMS"]).hexdigest(),
                   images={name: sha256(data).hexdigest() for name, data in images.items()})
    receive._write(args.output, (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode())
    print(args.output)


if __name__ == "__main__":
    os.umask(0o077)
    main()
