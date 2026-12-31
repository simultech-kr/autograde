"""Exercise the local profile picker with the real six archives. No portal, accounts or networking."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_compact_guide import TARGETS, EDITIONS, hashes


def geometry(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.locator("aside").is_visible() == (width > 940)
    nav = {}
    for panel in ("aside", "header"):
        links = page.locator(panel + " nav a")
        nav[panel] = links.evaluate_all("""items=>items.map(a=>{
          const {x,y,width,height}=a.getBoundingClientRect();
          return [a.hash,a.textContent,x,y,width,height,!!document.getElementById(a.hash.slice(1))];
        })""")
        rows = nav[panel]
        assert len(rows) == 4 and all(r[-1] for r in rows)
        if panel == "header" or width > 940:
            assert all(r[4] > 43 and r[5] >= 44 for r in rows)
            assert len({r[2 if panel == "aside" else 3] for r in rows}) == 1
    if width > 940:
        assert nav["header"][0][2] == page.locator("main").bounding_box()["x"]
    return nav


def real_comparison(page, root, pins, output, prefix):
    target = "ubuntu-amd64"
    page.locator(f'input[value="{target}"]').check()
    page.locator('input[value="standard"]').check()
    page.evaluate("scrollTo(0,0)")
    page.screenshot(path=output / "choose.png")
    name = f"{prefix}-standard-{target}.zip"
    archive = root / name
    with page.expect_download(timeout=15000) as transfer:
        page.locator("article:visible a[download]").click()
    assert transfer.value.suggested_filename == name
    with transfer.value.path().open("rb") as handle:
        assert file_digest(handle, "sha256").hexdigest() == pins[name]
    transfer.value.delete()
    file, result = page.locator("#file"), page.locator("#result")
    page.locator('header a[href="#check"]').click()
    file.set_input_files(archive)
    expect(result).to_have_attribute("data-state", "match", timeout=20000)
    page.screenshot(path=output / "verify.png")
    page.locator('input[value="google"]').check()
    assert file.evaluate("e=>e.files.length") == 0
    expect(result).to_have_attribute("data-state", "idle")
    file.set_input_files(archive)
    expect(result).to_have_attribute("data-state", "error")
    with TemporaryDirectory() as work:
        wrong = Path(work) / name
        with wrong.open("xb") as dest:
            dest.truncate(archive.stat().st_size)
        page.locator('input[value="standard"]').check()
        file.set_input_files(wrong)
        expect(result).to_have_attribute("data-state", "error", timeout=20000)
    # Switch selection before the async SHA-256 of a valid archive resolves.
    file.set_input_files(archive)
    page.locator('input[value="google"]').check()
    expect(result).to_have_attribute("data-state", "idle")
    assert file.evaluate("e=>e.files.length") == 0


def check(browser, root, pins, width, theme, js, output, prefix):
    url = (root / "START.html").as_uri()
    errors = []
    with browser.new_context(locale="ko-KR", offline=True, java_script_enabled=js, color_scheme=theme,
                             viewport={"width": width, "height": 880}, accept_downloads=True) as ctx:
        page = ctx.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda req: errors.append("network request") if not req.url.startswith("file:") else None)
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(url)
        before = geometry(page, width)
        assert page.evaluate("new Set([...document.querySelectorAll('[id]')].map(e=>e.id)).size === document.querySelectorAll('[id]').length")
        for edition in EDITIONS:
            for target in TARGETS:
                name = f"{prefix}-{edition}-{target}.zip"
                if js:
                    page.locator(f'input[value="{target}"]').check()
                    page.locator(f'input[value="{edition}"]').check()
                card = page.locator(f'article[data-edition="{edition}"][data-target="{target}"]')
                assert card.is_visible() and card.locator("a").get_attribute("href") == name
                assert card.locator("code").text_content() == pins[name]
                assert page.locator("article:visible").count() == (1 if js else 6)
                assert geometry(page, width) == before
        for anchor in ("#files", "#check", "#next", "#choose"):
            link = page.locator(f'header a[href="{anchor}"]')
            link.focus()
            page.keyboard.press("Enter")
            expect(page).to_have_url(url + anchor)
            if js:
                expect(link).to_have_attribute("aria-current", "location")
                selected = page.locator("aside nav a[aria-current]")
                if anchor == "#next":
                    expect(selected).to_have_count(0)
                else:
                    expect(selected).to_have_attribute("href", {"#check": "#verify", "#files": "#download",
                                                                "#choose": "#machine"}[anchor])
        if js and theme == "light" and width == 1280:
            real_comparison(page, root, pins, output, prefix)
        if js and theme == "dark" and width == 320:
            page.screenshot(path=output / "choose-mobile.png")
        assert not errors, errors[:3]


def main():
    p = ArgumentParser()
    p.add_argument("--kits", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--combined", action="store_true")
    p.add_argument("--release", type=int, choices=(52, 53, 54), default=52)
    args = p.parse_args()
    prefix = f"Autograde-Server-R10.49.{args.release}" if args.combined else "Autograde-Compact"
    root, output = args.kits.absolute(), args.output.absolute()
    if not __debug__:
        p.error("Use Python without -O")
    pins = hashes(root / "SHA256SUMS")
    assert len(pins) == 7 and sha256((root / "START.html").read_bytes()).hexdigest() == pins["START.html"]
    output.mkdir(mode=0o700)
    widths = [320, 375, 670, 671, 780, 781, 940, 941, 1280]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        version = browser.version
        for width in widths:
            for theme in ["light", "dark"]:
                for js in (True, False):
                    check(browser, root, pins, width, theme, js, output, prefix)
        browser.close()
    data = dict(chrome=version, widths=widths, combinations=4 * len(widths), js=[True, False],
                themes=["light", "dark"], stable_navigation=True, network_requests=0,
                valid_zip=True, same_size_corruption_rejected=True, cleared_after_selection=True,
                download_matches=True, tested_file=f"{prefix}-standard-ubuntu-amd64.zip",
                start_sha256=pins["START.html"], production_approved=False)
    (output / "report.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
