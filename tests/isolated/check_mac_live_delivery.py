"""Verify the complete offline Finder handoff as delivered, in a new Chrome profile."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


PIN = "826fc377de11f2694d9061443619de3a1eb9b2af384d285e81381fe3dee7d07e"
DOWNLOADS = {
    "mac/Autograde-Python-Classroom-Setup-10.49.14-arm64.zip":
        "9c10b52bf33acc3459f6479f02bc60e4cdf2c79008d1429a1c9525355b07328a",
    "faculty/student/Autograde-Student-Bicycle.zip":
        "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693",
    "faculty/instructor-only/Autograde-Instructor-Bicycle.zip":
        "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a",
}


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verify(archive, evidence):
    assert not archive.is_symlink() and archive.is_file()
    evidence.mkdir(mode=0o700)
    errors = []
    with TemporaryDirectory() as folder, archive.open("rb") as f, sync_playwright() as pw:
        root = Path(folder).resolve()
        assert file_digest(f, "sha256").hexdigest() == PIN
        with ZipFile(f) as z:
            assert all((root / k).resolve().is_relative_to(root) for k in z.namelist())
            z.extractall(root)
        rows = (root / "SHA256SUMS").read_text().splitlines()
        assert len(rows) == 46
        for row in rows:
            expected, name = row.split("  ")
            assert digest(root / name) == expected
        browser = pw.chromium.launch(channel="chrome", chromium_sandbox=True)
        with browser.new_context(offline=True, locale="ko-KR", service_workers="block",
                                 accept_downloads=True) as ctx:
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("request", lambda r: errors.append("network") if
                   not r.url.startswith(("file:", "data:", "blob:")) else None)
            page = ctx.new_page()
            page.on("console", lambda msg: errors.append("console") if msg.type == "error" else None)
            page.goto((root / "START.html").as_uri())
            assert not page.evaluate("navigator.onLine")
            links = page.locator("a").evaluate_all("list => list.map(el => el.getAttribute('href'))")
            assert len(links) == 6 and set(links) == {*DOWNLOADS, "README.md", "faculty/START.html", "preview.png"}
            assert all((root / link).is_file() for link in links)
            assert page.locator("img").evaluate("el => el.complete && el.naturalWidth === 1366")
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for width in (320, 375, 768, 1366):
                    page.set_viewport_size({"width": width, "height": 820})
                    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                    assert page.locator("a").evaluate_all("els => els.every(a => a.getBoundingClientRect().height >= 24)")
                    page.screenshot(path=evidence / f"{width}-{theme}.png", full_page=True)
            for href, pin in DOWNLOADS.items():
                with page.expect_download(timeout=8000) as saved:
                    page.locator(f'a[download][href="{href}"]').click()
                assert saved.value.suggested_filename == Path(href).name
                assert digest(saved.value.path()) == pin
            page.locator('a[href="faculty/START.html"]').click()
            page.locator("a.primary").click()
            for count, (current, previous) in enumerate([("60점", "—"), ("100점", "60점"), ("60점", "100점")], 1):
                if count == 2:
                    page.locator("#revise").click()
                if count == 3:
                    page.locator("#samples").click()
                    page.get_by_role("button", name="처음 코드").click()
                page.locator("#submit").click()
                expect(page.locator("#count")).to_have_text(str(count), timeout=25000)
                expect(page.locator("#current")).to_have_text(current)
                expect(page.locator("#previous")).to_have_text(previous)
            assert not errors, errors
        browser.close()
    report = dict(archive_sha256=PIN, files=len(rows), offline=True, layouts=8, links=6,
                  downloads=DOWNLOADS, simulated_scores=[60, 100, 60], previous_best=100,
                  network_requests=0, production_approved=False)
    (evidence / "handoff.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Offline handoff passed · 46 file checksums, 8 layouts, 6 links, 3 downloads, 3 submissions")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("evidence", type=Path)
    if not __debug__:
        parser.error("Please enable Python assertions")
    args = parser.parse_args()
    verify(args.archive, args.evidence)
