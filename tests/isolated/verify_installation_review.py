"""Open only the pinned installation review ZIP, in disposable offline Chrome contexts."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


REVIEWED = {
    "db1c12c47c5b7fb5785f46436d826fad09a20d9d155d0b05f003f53ff0ff90a7": "R10.10",
    "e653c144a0658f6affa3d3cacbf0780291b841f0354590ef43457192e6ae4e35": "R10.22",
    "f87a4eb084b0bd2ba2e9fc9496299b240ec0678311d3227c8d1dbd38d01d1c7e": "R10.23",
}
WIDTHS = (320, 390, 768, 820, 1240)


def unpack(archive, root):
    data = archive.read_bytes()
    release = REVIEWED.get(sha256(data).hexdigest())
    if not release:
        raise ValueError("Only the reviewed installation ZIP may be opened")
    expected_folder = "Autograde-Installation-Review-" + release
    with ZipFile(BytesIO(data)) as bundle:
        assert len(bundle.namelist()) == len(set(bundle.namelist())) == 11
        assert all(name.startswith(expected_folder + "/") and ".." not in Path(name).parts for name in bundle.namelist())
        bundle.extractall(root)
    folder = root / expected_folder
    for section in (folder, folder / "installed", folder / "differences"):
        expected = {p.relative_to(section).as_posix(): sha256(p.read_bytes()).hexdigest()
                    for p in section.rglob("*") if p.is_file() and p != section / "SHA256SUMS"}
        checks = (section / "SHA256SUMS").read_text().splitlines()
        assert len(checks) == len(expected)
        assert {name: digest for digest, name in (row.split("  ") for row in checks)} == expected
    return folder


def run(browser, folder, shots):
    release = folder.name.removeprefix("Autograde-Installation-Review-")
    errors = []
    for script in (True, False):
        with browser.new_context(offline=True, locale="ko-KR", java_script_enabled=script) as context:
            context.on("weberror", lambda _: errors.append("script"))
            context.on("request", lambda req: errors.append("network") if not req.url.startswith("file:") else None)
            page = context.new_page()
            page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            page.set_default_timeout(4000)
            for section in ("installed", "differences"):
                page.goto((folder / "START.html").as_uri())
                expect(page.locator("header")).to_contain_text(release)
                if release == "R10.23":
                    expect(page.locator("main")).to_contain_text("제출 1명, 미제출 0명")
                    expect(page.locator("body")).not_to_contain_text("R10.22")
                page.locator("summary").press("Enter")
                expect(page.locator("pre")).to_contain_text("Autograde-Inspect.pyz")
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 850})
                    page.emulate_media(color_scheme="dark" if width in (320, 820) else "light")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if script and section == "installed" and width in (320, 1240):
                        # Chromium can tile a repeated viewport into tall full-page
                        # captures when an expanded disclosure has keyboard focus.
                        height = page.evaluate("document.documentElement.scrollHeight")
                        page.set_viewport_size({"width": width, "height": height})
                        page.evaluate("window.scrollTo(0, 0)")
                        page.screenshot(path=shots / f"start-{width}.png")
                page.locator(f'a[href="{section}/index.html"]').press("Enter")
                expect(page).to_have_url((folder / section / "index.html").as_uri())
                inventory = json.loads((folder / section / "inventory.json").read_bytes())
                passed = section == "installed"
                assert inventory["release"] == release and inventory["passed"] == passed
                assert inventory["practice_lab"]["matched"] == passed and inventory["production_approved"] is False
                expect(page.locator("header")).to_contain_text(release)
                expect(page.locator("#evidence")).to_contain_text(inventory["kit_sha256"])
                if not passed:
                    marker = "instructor_case_table.py" if release == "R10.10" else "instructor_semester_picker.py"
                    expect(page.locator("#source-changes")).to_contain_text(marker)
                    if release == "R10.23":
                        expect(page.locator("#source-changes")).to_contain_text("instructor_draft_browser.py")
                rows = page.locator("tbody tr:visible")
                expect(rows).to_have_count(len(inventory["components"]))
                for width in WIDTHS:
                    page.set_viewport_size({"width": width, "height": 850})
                    page.emulate_media(color_scheme="dark" if width in (320, 820) else "light")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if script and width in (320, 1240):
                        page.screenshot(path=shots / f"{section}-{width}.png")
                if not script:
                    expect(page.locator("#controls")).to_be_hidden()
                    continue
                page.locator("#status").select_option("issue")
                expect(rows).to_have_count(0 if passed else 2)
                page.locator("#ecosystem").select_option("python")
                expect(rows).to_have_count(0 if passed else 1)
                page.locator("#clear").press("Enter")
                expect(page.locator("#search")).to_be_focused()
                page.locator("#search").fill("school-autograde")
                expect(rows).to_have_count(1)
                page.locator("#search").fill("no-such-package-1010")
                expect(page.locator("#empty")).to_be_visible()
                page.locator("#clear").click()
                page.emulate_media(media="print")
                if not passed:
                    expect(rows).to_have_count(2)
                page.emulate_media(media="screen")
    assert not errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--screenshots", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    args.screenshots.mkdir(mode=0o700, parents=True)
    with TemporaryDirectory() as work, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome:
        folder = unpack(args.archive, Path(work).resolve())
        run(chrome, folder, args.screenshots)
        print(json.dumps(dict(release=folder.name.split("-")[-1], chrome=chrome.version, offline=True, keyboard=True,
                              no_script=True, widths=WIDTHS, print=True)))
