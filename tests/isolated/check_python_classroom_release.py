"""Verify links, role boundaries and local file integrity at the classroom entry point."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import argparse
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_python_faculty_brief as faculty  # noqa: E402


def verify_downloads(root, teacher_sha):
    release = faculty.opening.SEAT_RELEASE
    operations = root / "operations"
    teacher_file = root / f"Autograde-Python-{release}-Instructor-Only.zip"
    carrier = operations / f"Autograde-Python-Institution-{release}.zip"
    seat = operations / "Autograde-Student-Seat.zip"
    pins = {teacher_file: teacher_sha, carrier: faculty.opening.ubuntu.RELEASES[release], seat: faculty.SEAT_KIT}
    for path, pin in pins.items():
        assert path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == pin
    published = {
        "Autograde-Student-Bicycle.zip": faculty.BICYCLE_STUDENT,
        **faculty.STUDENT,
    }
    with ZipFile(teacher_file) as teacher:
        loose = {p.relative_to(root / "faculty").as_posix(): p for p in (root / "faculty").rglob("*") if p.is_file()}
        assert sorted(teacher.namelist()) == sorted(loose)
        for name, path in loose.items():
            assert path.resolve(strict=True) == path and path.read_bytes() == teacher.read(name)
        assert {k for k in loose if k.startswith("student/")} == {"student/" + name for name in published}
        for name, digest in published.items():
            assert sha256(teacher.read("student/" + name)).hexdigest() == digest
    with ZipFile(carrier) as outer:
        assert (operations / "README.md").read_bytes() == outer.read("README.md")
        for edition in ("standard", "google"):
            data = outer.read(edition + "/classroom-20.json")
            assert data == (root / f"faculty/checks/{edition}/classroom-20.json").read_bytes()
            assert sha256(data).hexdigest() == faculty.opening.SEAT_RECORDS[edition]
            raw, _ = faculty.default_report(edition, release)
            assert raw == (root / f"faculty/checks/{edition}/default.json").read_bytes()
            if edition == "standard":
                for workers, expected in ((4, raw), (8, data)):
                    assert expected == (operations / f"comparison/web-{workers}.json").read_bytes()
    assert (operations / "Autograde-Ubuntu.pyz").read_bytes() == faculty.opening.ubuntu.archive(release)


def review(root, teacher_sha, evidence):
    from playwright.sync_api import expect, sync_playwright

    verify_downloads(root, teacher_sha)
    start = root / "START.html"
    assert start.read_bytes() == (ROOT / "scripts/faculty_tryout/python-seat-start.html").read_bytes()
    evidence.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        with browser.new_context(offline=True, accept_downloads=True, locale="ko-KR", service_workers="block") as ctx:
            ctx.on("weberror", lambda _: errors.append("page error"))
            ctx.on("request", lambda request: errors.append("unexpected request")
                   if not request.url.startswith(("file:", "blob:", "data:")) else None)
            page = ctx.new_page()
            page.goto(start.as_uri())
            links = page.locator("a").evaluate_all("nodes => nodes.map(n => n.getAttribute('href'))")
            assert len(links) == len(set(links)) == 12
            for name in links:
                target = root / name
                assert target.is_file() and target.resolve() == target and target.is_relative_to(root)
            # The public handout is the only download outside the staff drawer.
            public = page.locator("a[download]:visible")
            expect(public).to_have_count(1)
            expect(public).to_have_attribute("href", "faculty/student/Autograde-Student-Bicycle.zip")
            with page.expect_download() as event:
                public.click()
            assert sha256(event.value.path().read_bytes()).hexdigest() == faculty.BICYCLE_STUDENT
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for width in (1366, 820, 768, 375, 320):
                    page.set_viewport_size(dict(width=width, height=920))
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    if width in (1366, 375):
                        page.screenshot(path=evidence / f"{theme}-{width}.png", full_page=True)
                    page.locator("summary").click()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    expect(page.locator("details a:visible")).to_have_count(6)
                    page.locator("summary").click()
            for name in links:
                if name.endswith(".html"):
                    page.locator(f'a[href="{name}"]').click()
                    expect(page).to_have_url((root / name).as_uri())
                    expect(page.locator("body")).not_to_be_empty()
                    page.go_back()
            assert not errors
    return dict(offline=True, links=len(links), layouts=10, public_downloads=1, network_requests=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--teacher-sha256", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.root.resolve(strict=True), args.teacher_sha256, args.evidence), sort_keys=True))
