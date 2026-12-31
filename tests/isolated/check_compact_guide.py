"""Offline Chrome check of locally built .51 START pages. Never launch the installer."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


TARGETS = {"macos-arm64": "macOS · Apple Silicon", "ubuntu-amd64": "Ubuntu 24.04 · x86-64",
           "ubuntu-arm64": "Ubuntu 24.04 · ARM64"}
EDITIONS = {"standard": "표준판", "google": "Google 연동판"}
MAIN = ["#prepare", "#install", "#review", "#files"]
STEPS = ["#verify", "#tools", "#build", "#activate"]
COMMANDS = ["python3.12 -ISB prepare.py --output ../class-kit", ". ../class-kit/offline.sh"]
SAMPLE = "google/ubuntu-arm64"
WIDTHS = (320, 375, 670, 671, 940, 941, 1280)
FILES = ("START.html", "README.md", "SHA256SUMS", "manifest.json", "review.json", "NOTICES.txt")
MOCK = """Object.defineProperty(navigator, 'clipboard', {value: {writeText: async text => {
    if (window.denied) throw new Error('Denied'); window.copied = text;
}}})"""


def hashes(path):
    found = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  (.+)", line)
        assert match and match[2] not in found, "Invalid or repeated checksum"
        found[match[2]] = match[1]
    return found


def extract(archive, pin, folder, edition, target, release=51):
    # Read from a known local build. The co-located checksums detect mixups, not authorship.
    folder.mkdir(mode=0o700)
    assert archive.is_file() and not archive.is_symlink()
    with archive.open("rb") as handle:
        assert file_digest(handle, "sha256").hexdigest() == pin
        handle.seek(0)
        with ZipFile(handle) as z:
            for name in FILES:
                assert z.namelist().count(name) == 1 and 0 < z.getinfo(name).file_size <= 8 << 20
                (folder / name).write_bytes(z.read(name))
    checks = hashes(folder / "SHA256SUMS")
    for name in set(FILES) - {"SHA256SUMS"}:
        assert sha256((folder / name).read_bytes()).hexdigest() == checks[name]
    manifest = json.loads((folder / "manifest.json").read_bytes())
    board = json.loads((folder / "review.json").read_bytes())
    assert manifest["release"] == board["release"] == f"R10.49.{release}"
    assert (manifest["edition"], manifest["target"]) == (edition, target)
    assert board["profile"] == f"{edition}/{target}"
    items = board["rows"]
    assert len(items) == len({r["id"] for r in items}) == 33 + (edition == "google") + (target == "ubuntu-arm64")
    return items, checks["START.html"]


def layout(page, width):
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.locator("aside").is_visible() == (width > 940)
    for menu, links in (("header", MAIN), ("aside", STEPS)):
        nav = page.locator(menu + " nav a")
        assert nav.evaluate_all("nodes => nodes.map(n => n.hash)") == links
        if menu == "aside" and width <= 940:
            continue
        boxes = nav.evaluate_all("""links => links.map(a => {
            const {x,y,width,height} = a.getBoundingClientRect();
            return {x,y,width,height};
        })""")
        axis, edge = ("y", "x") if menu == "header" else ("x", "y")
        dimension = "width" if edge == "x" else "height"
        assert len({round(box[axis]) for box in boxes}) == 1
        assert all(b["height"] >= 44 and b["x"] >= 0 and b["x"] + b["width"] <= width for b in boxes)
        assert all(a[edge] + a[dimension] <= b[edge] + .5 for a, b in zip(boxes, boxes[1:]))


def search(page, items):
    field = page.locator("#query")
    field.fill(items[-1]["id"].upper())
    visible = page.locator("#cases tbody tr:visible")
    expect(visible).to_have_count(1)
    expect(visible.locator("code")).to_have_text(items[-1]["id"])
    expect(page.locator("#count")).to_contain_text("중 1건")
    field.fill("no-such-component-000000")
    expect(page.locator("#empty")).to_be_visible()
    expect(visible).to_have_count(0)
    page.keyboard.press("Tab")
    expect(page.locator("#reset")).to_be_focused()
    page.keyboard.press("Enter")
    expect(field).to_be_focused()
    expect(field).to_have_value("")
    expect(visible).to_have_count(len(items))
    expect(page.locator("#empty")).to_be_hidden()


def check_page(page, edition, target, items, width, js, capture):
    layout(page, width)
    expect(page.locator("dl dd")).to_have_text([TARGETS[target], EDITIONS[edition],
                                                "78개" if edition == "standard" else "86개"])
    assert page.locator(".command code").all_text_contents() == COMMANDS
    rows = page.locator("#cases tbody tr")
    assert rows.locator("th code").all_text_contents() == [i["id"] for i in items]
    assert rows.locator("th bdi").all_text_contents() == [i["title"] for i in items]
    assert rows.locator("td").all_text_contents() == [i["remaining"] for i in items]
    assert rows.locator("small").all_text_contents() == [
        i["group"] + " · " + (i["version"] or "버전 미확인") for i in items]
    for href in page.locator("a").evaluate_all("nodes => nodes.map(a => a.getAttribute('href'))"):
        if href.startswith("#"):
            expect(page.locator(href)).to_have_count(1)
        else:
            assert href in FILES[1:], href
    expect(page.locator("#cases tbody tr:visible")).to_have_count(len(items))
    assert page.locator("#filters").is_visible() == js
    expect(page.locator("button.copy:visible")).to_have_count(2 if js else 0)
    if capture and width == 1280:
        page.screenshot(path=capture)
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("main")).to_be_focused()
    for anchor in ("#install", "#review", "#files", "#prepare"):
        item = page.locator(f'header nav a[href="{anchor}"]')
        item.focus()
        page.keyboard.press("Enter")
        expect(page.locator(anchor)).to_be_in_viewport()
        if js:
            expect(item).to_have_attribute("aria-current", "location")
            selected = page.locator("aside nav a[aria-current]")
            if anchor in ("#prepare", "#install"):
                expect(selected).to_have_attribute("href", "#verify" if anchor == "#prepare" else "#build")
            else:
                expect(selected).to_have_count(0)
        if anchor == "#review":
            if capture and width == 320:
                page.screenshot(path=capture)
            if js:
                search(page, items)
        elif anchor == "#install" and js:
            for button, cmd in zip(page.locator(".copy").all(), COMMANDS, strict=True):
                button.click()
                assert page.evaluate("window.copied") == cmd
            page.evaluate("window.denied = true")
            page.locator(".copy").first.click()
            expect(page.locator(".copy").first).to_have_text("직접 복사")
            assert page.evaluate("getSelection().toString()") == COMMANDS[0]
        layout(page, width)
    if width > 940:
        for anchor in STEPS:
            item = page.locator(f'aside nav a[href="{anchor}"]')
            item.click()
            expect(page.locator(anchor)).to_be_in_viewport()
            if js:
                expect(item).to_have_attribute("aria-current", "location")


def check(browser, kits, pins, output, tmp, edition, target, release=51):
    name = f"Autograde-Compact-{edition}-{target}.zip"
    profile = f"{edition}/{target}"
    folder = tmp / name[:-4]
    items, digest = extract(kits / name, pins[name], folder, edition, target, release)
    url = (folder / "START.html").as_uri()
    errors = []
    cases = [(w, theme, enabled) for w in WIDTHS for theme in ("dark", "light") for enabled in (True, False)]
    if profile != SAMPLE:
        cases = [(1280, "light", True), (320, "dark", False)]
    for width, theme, js in cases:
        context = browser.new_context(locale="ko-KR", offline=True, java_script_enabled=js,
                                      color_scheme=theme, viewport=dict(width=width, height=840))
        if js:
            context.add_init_script(MOCK)
        context.on("request", lambda req: errors.append("unexpected request") if req.url.split("#")[0] != url else None)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(url)
        capture = profile == SAMPLE and js and (width, theme) in ((320, "dark"), (1280, "light"))
        check_page(page, edition, target, items, width, js, output / f"start-{width}.png" if capture else None)
        context.close()
        assert not errors, errors[:2]
    return dict(profile=profile, zip_sha256=pins[name], start_sha256=digest, review_rows=len(items),
                checks=len(cases), viewports=sorted({x[0] for x in cases}))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--kits", type=Path, required=True)
    parser.add_argument("--release", type=int, choices=(51, 52), default=51)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with Python assertions enabled.")
    pins = hashes(args.kits / "SHA256SUMS")
    args.output.mkdir(mode=0o700)
    with TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", chromium_sandbox=True)
        reports = [check(browser, args.kits, pins, args.output, Path(tmp).resolve(), edition, target, args.release)
                   for edition in EDITIONS for target in TARGETS]
        version = browser.version
        browser.close()
    result = dict(release=f"R10.49.{args.release}", chrome=version, profiles=reports, sample=SAMPLE, themes=["light", "dark"],
                  javascript=[True, False], other_cases=[[1280, "light", True], [320, "dark", False]],
                  checks=sum(r["checks"] for r in reports), keyboard=True, clipboard="simulated success and denial",
                  external_requests=0, production_approved=False)
    (args.output / "report.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
