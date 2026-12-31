"""Exercise an independently pinned faculty ZIP offline in a fresh Chrome profile."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_faculty_brief as kit
finally:
    sys.path.pop(0)


def check(archive, pin, screenshots):
    raw = kit.opening.kit.read(archive.resolve(strict=True), pin, 64)
    screenshots.mkdir(mode=0o700)
    errors = []
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp).resolve()
        with ZipFile(BytesIO(raw)) as bundle:
            assert all((root / name).resolve().is_relative_to(root) for name in bundle.namelist())
            bundle.extractall(root)
        for entry in (root / "SHA256SUMS").read_text().splitlines():
            digest, name = entry.split("  ")
            assert (root / name).resolve().is_relative_to(root)
            assert sha256((root / name).read_bytes()).hexdigest() == digest
        public = root / "student/Autograde-Student-Bicycle.zip"
        private = root / "instructor-only/Autograde-Instructor-Bicycle.zip"
        kit.bicycle_pair(public, private)
        browser = pw.chromium.launch(channel="chrome")
        with browser.new_context(locale="ko-KR", service_workers="block", offline=True,
                                 accept_downloads=True) as ctx:
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("request", lambda r: errors.append("network request")
                   if not r.url.startswith(("file:", "data:", "blob:")) else None)
            page = ctx.new_page()
            page.goto((root / "START.html").as_uri())
            assert not page.evaluate("navigator.onLine")
            paths = page.locator("a").evaluate_all("items => items.map(i => i.getAttribute('href'))")
            shared = archive.name == f"Autograde-Python-{kit.opening.SEAT_RELEASE}-Instructor-Only.zip"
            assert len(paths) == len(set(paths)) == (14 if shared else 13)
            if shared:
                assert "seat/START.html" in paths
                assert not list(root.rglob("*.pyz"))
                page.locator('a[href="seat/START.html"]').click()
                expect(page.get_by_role("heading", level=1)).to_contain_text("다음 학생")
                assert page.evaluate("document.images.length === 4 && [...document.images].every(i => i.complete && i.naturalWidth)")
                page.go_back()
            for path in paths:
                target = root / path
                assert target.resolve().is_relative_to(root) and target.is_file()
                if path.endswith(".zip"):
                    with page.expect_download() as download:
                        page.locator(f'a[href="{path}"]').click()
                    assert download.value.suggested_filename == target.name
                    assert download.value.path().read_bytes() == target.read_bytes()
                elif path.startswith("checks/"):
                    child = ctx.new_page()
                    child.goto(target.as_uri())
                    expect(child.locator("h1")).to_contain_text("모의 수업 통과")
                    expect(child.locator("body")).to_contain_text(
                        "채점 작업자 4개" if "default" in path else "채점 작업자 8개")
                    child.close()
            for summary in page.locator("summary").all():
                summary.click()
            assert "로그아웃" in page.locator("textarea[readonly]").input_value()
            for theme in ("light", "dark"):
                for width in (1366, 768, 375, 320):
                    page.set_viewport_size({"width": width, "height": 860})
                    page.emulate_media(color_scheme=theme)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert page.locator("table td").evaluate_all("cells => cells.every(c=>c.scrollWidth<=c.clientWidth+1)")
                    page.screenshot(path=screenshots / f"{width}-{theme}.png", full_page=True)
            page.set_viewport_size({"width": 1366, "height": 880})
            page.emulate_media(color_scheme="light")
            page.locator("a.primary").click()
            assert page.url == (root / "instructor-only/START.html").as_uri()
            for i, (current, prev) in enumerate([("60점", "—"), ("100점", "60점"), ("60점", "100점")], 1):
                if i == 2:
                    page.locator("#revise").click()
                if i == 3:
                    page.locator("#samples").click()
                    page.get_by_role("button", name="처음 코드", exact=False).click()
                page.locator("#submit").click()
                expect(page.locator("#count")).to_have_text(str(i), timeout=25_000)
                expect(page.locator("#current")).to_have_text(current)
                expect(page.locator("#previous")).to_have_text(prev)
            page.locator("#history").click()
            for policy in ("best", "latest"):
                page.locator("#" + policy).click()
                expect(page.locator("#" + policy)).to_have_attribute("aria-pressed", "true")
        assert not errors
        browser.close()
    return dict(sha256=pin, offline=True, links=len(paths), downloads=4, layouts=8,
                scores=[60, 100, 60], previous_best=100, network_requests=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Use a Python interpreter with assertions enabled.")
    print(json.dumps(check(args.archive, args.sha256, args.evidence)))
