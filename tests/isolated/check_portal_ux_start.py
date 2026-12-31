"""Check the eight-file R10.49.50 operator kit in offline Chrome, without installing it."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright


INDEX = "index.html"
START = "START.html"
SUMS = "SHA256SUMS"
UPDATE = "Autograde-Portal-Update-R10.49.50.zip"
CHECK = "Autograde-Portal-Check.zip"
EDITIONS = {"standard": "Autograde-Portal-standard.zip", "google": "Autograde-Portal-google.zip"}
WIDTHS = (1366, 1101, 961, 960, 768, 640, 375, 320)


def verify(root, pins, landing):
    assert set(pins) == {START, "release.json", CHECK, UPDATE, *EDITIONS.values()}
    entries = {p.name for p in root.iterdir()}
    assert entries == {INDEX, SUMS, *pins}
    assert all(f.is_file() and not f.is_symlink() for f in root.iterdir())
    expected = {**pins, INDEX: sha256(landing).hexdigest()}
    for name, digest in expected.items():
        path = root / name
        assert path.stat().st_size <= 32 << 20 and sha256(path.read_bytes()).hexdigest() == digest, name
    sums = "".join(f"{pin}  {name}\n" for name, pin in sorted(expected.items()))
    assert (root / SUMS).read_bytes() == sums.encode("ascii")
    return sums


def measure(page, width, *, expanded=False):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, expanded)
    buttons = page.locator("nav a").evaluate_all(
        "els=>els.map(el=>{const {x,y,width,height}=el.getBoundingClientRect();return [x,y,width,height]})")
    assert len(buttons) == 3 and all(height >= 44 for _, _, _, height in buttons)
    for left, right in zip(buttons, buttons[1:]):
        if width > 960:
            assert abs(left[1] - right[1]) <= 1 and abs(left[3] - right[3]) <= 1, (width, buttons)
            assert left[0] + left[2] < right[0]
        else:
            assert abs(left[0] - right[0]) <= 1 and abs(left[2] - right[2]) <= 1, (width, buttons)
            assert left[1] + left[3] < right[1]
    return buttons


def exercise(root, output, pins, sums):
    report = dict(kit="R10.49.50", verified_files=8, layouts=[], downloads=[],
                  external_requests=[], production_approved=False)
    local = {(root / name).as_uri() for name in (INDEX, SUMS, START, CHECK, UPDATE, *EDITIONS.values())}
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        report["chrome"] = browser.version
        for width in WIDTHS:
            theme = "dark" if width in (960, 640, 320) else "light"
            with browser.new_context(viewport={"width": width, "height": 900}, offline=True,
                                     locale="ko-KR", color_scheme=theme, accept_downloads=True,
                                     forced_colors="active" if width == 1101 else "none",
                                     java_script_enabled=False, service_workers="block") as context:
                def restrict(route):
                    if route.request.url in local and route.request.method == "GET":
                        route.continue_()
                    else:
                        report["external_requests"].append("unexpected request")
                        route.abort()

                context.route("**/*", restrict)
                page = context.new_page()
                page.set_default_timeout(5000)
                page.goto((root / INDEX).as_uri())
                expect(page.locator("h1")).to_have_text("수업 포털 설치와 점검")
                expect(page.locator("main")).to_contain_text("R10.49.49")
                assert page.locator("a").evaluate_all("a=>a.map(el=>el.getAttribute('href'))") == [
                    START, UPDATE, CHECK, SUMS]
                assert page.locator("script, form, iframe").count() == 0
                report["layouts"].append(dict(width=width, theme=theme, buttons=measure(page, width)))
                if width in (1366, 768, 375, 320):
                    page.screenshot(path=output / f"operator-{width}.png", full_page=True)
                for selector in [f'a[href="{name}"]' for name in (START, UPDATE, CHECK)] + ["summary"]:
                    page.keyboard.press("Tab")
                    expect(page.locator(selector)).to_be_focused()
                page.keyboard.press("Enter")
                rows = page.locator("details[open] p:has(code)")
                expect(rows).to_have_count(4)
                for row in rows.all():
                    name = row.evaluate("e=>e.firstChild.textContent.trim()")
                    assert row.locator("code").text_content() == pins[name]
                assert {r.evaluate("e=>e.firstChild.textContent.trim()") for r in rows.all()} == {
                    UPDATE, CHECK, *EDITIONS.values()}
                measure(page, width, expanded=True)
                page.keyboard.press("Tab")
                expect(page.locator('a[href="SHA256SUMS"]')).to_be_focused()
                if width == 375:
                    page.locator('a[href="SHA256SUMS"]').click()
                    expect(page).to_have_url((root / SUMS).as_uri())
                    assert page.locator("body").inner_text().strip() == sums.strip()
                    report["manifest_opened"] = True
                    page.go_back()
                    for name in (UPDATE, CHECK):
                        download(page, name, pins, report)
                page.locator('nav a[href="START.html"]').click()
                expect(page).to_have_url((root / START).as_uri())
                expect(page.locator("#standard")).to_be_checked()
                for edition, name in EDITIONS.items():
                    if edition == "google":
                        page.locator('label:has(#google)').click()
                    expect(page.locator("#" + edition)).to_be_checked()
                    expect(page.locator(f'a[href="{name}"]')).to_be_visible()
                    expect(page.locator(f"div.{edition}:has(a[download]) .hash")).to_have_text(pins[name])
                    if width == 1366:
                        download(page, name, pins, report)
                assert not context.cookies() and not context.storage_state()["origins"]
    assert not report["external_requests"] and set(report["downloads"]) == {CHECK, UPDATE, *EDITIONS.values()}
    (output / "check.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def download(page, name, pins, report):
    with page.expect_download() as saved:
        page.locator(f'a[href="{name}"]').click()
    assert saved.value.suggested_filename == name
    assert sha256(saved.value.path().read_bytes()).hexdigest() == pins[name]
    saved.value.delete()
    report["downloads"].append(name)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--folder", "--delivery", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or args.folder.is_symlink():
        parser.error("Enable Python assertions and choose a physical kit folder.")
    root = args.folder.resolve(strict=True)
    if args.output.resolve().is_relative_to(root):
        parser.error("Keep browser captures outside the operator kit.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from scripts.assemble_ux_delivery import PINS, landing
    finally:
        sys.path.pop(0)
    sums = verify(root, PINS, landing())
    args.output.mkdir(mode=0o700)
    exercise(root, args.output, PINS, sums)
    print("R10.49.50 verified offline: 8 files, 8 widths, keyboard navigation, 4 ZIP downloads and manifest")


if __name__ == "__main__":
    main()
