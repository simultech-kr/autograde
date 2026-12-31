"""Check an extracted teaching packet in offline Chrome. No LMS or account required."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
from autograde.assignment_admin import _read_assignment_archive
from build_python_teaching_4920 import STUDIO, SCREENS, CAFE, start


def check(home, output):
    home = home.resolve(strict=True)
    target = home / "START.html"
    assert target.read_bytes() == start()
    for name, digest in {**STUDIO, **SCREENS}.items():
        path = home / ("student/Autograde-Bicycle.zip" if name == "Student.zip" else
                       "screens/" + name if name in SCREENS else name)
        assert not path.is_symlink() and path.resolve() == path and sha256(path.read_bytes()).hexdigest() == digest
    with ZipFile(home / "student/Autograde-Cafe.zip") as archive:
        assert archive.namelist() == ["Autograde-Cafe.html"]
        assert sha256(archive.read("Autograde-Cafe.html")).hexdigest() == CAFE
    assert {f.name for f in (home / "student").iterdir()} == {"Autograde-Bicycle.zip", "Autograde-Cafe.zip"}
    doc, uploads = _read_assignment_archive((home / "Instructor.zip").read_bytes())
    assert set(uploads) == {"starter", "negative", "solution"} and len(doc["tests"]) == 5
    output.mkdir(mode=0o700)
    errors = []
    widths = (320, 375, 768, 1024, 1366)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        with chrome.new_context(offline=True, accept_downloads=True, service_workers="block", locale="ko-KR") as ctx:
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("request", lambda req: errors.append("external") if not req.url.startswith(
                (home.as_uri() + "/", "blob:", "data:")) else None)
            ctx.set_default_timeout(5500)
            page = ctx.new_page()
            page.on("console", lambda msg: errors.append(msg.text[:100]) if msg.type == "error" else None)
            page.goto(target.as_uri())
            for width in widths:
                page.set_viewport_size(dict(width=width, height=900))
                page.evaluate("scrollTo(0,0)")
                if width in (375, 1366):
                    page.screenshot(path=output/f"home-{width}.png")
                for key, pair in ((30, ("0", "0")), (40, ("500", "500")),
                                  (101, ("3,000", "3,000")), (41, ("500", "1,000"))):
                    page.locator(f'[data-m="{key}"]').click()
                    expect(page.locator("#old")).to_have_text(pair[0]+"원")
                    expect(page.locator("#new")).to_have_text(pair[1]+"원")
                    expect(page.locator('[data-m][aria-pressed="true"]')).to_have_count(1)
                for shot in page.locator("[data-shot]").all():
                    shot.click()
                    filename = shot.get_attribute("data-shot")
                    assert page.locator("#shot").get_attribute("src") == f"screens/{filename}.png"
                    page.locator("#shot").evaluate("i => i.decode()")
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                for link in page.locator('a[href^="#"]').all():
                    link.click()
                    assert page.url.endswith(link.get_attribute("href"))
            for summary in page.locator("summary").all():
                summary.click()
            for link in page.locator("a[download]").all():
                expected = home / link.get_attribute("href")
                with page.expect_download() as event:
                    link.click()
                assert event.value.suggested_filename == expected.name
                assert event.value.path().read_bytes() == expected.read_bytes()
            with page.expect_popup() as popup:
                page.locator('a[href="MAKE-LESSON.html"]').click()
            faculty = popup.value
            expect(faculty.locator("#preset option:enabled")).to_have_count(12)
            faculty.locator("#preset").select_option("bicycle")
            expect(faculty.locator("#title")).to_have_value(doc["title"])
            assert not faculty.evaluate("navigator.onLine || !!window.opener")
            faculty.locator("#preset").select_option("addition")
            expect(faculty.locator("#title")).not_to_have_value(doc["title"])
            faculty.locator("#file").set_input_files(home / "Instructor.zip")
            expect(faculty.locator("#title")).to_have_value(doc["title"])
            expect(faculty.locator("#fileIssue")).to_have_text("")
            assert not errors, errors
            result = dict(passed=True, chrome=chrome.version, widths=widths, external_requests=0,
                          learner_downloads=2, faculty_downloads=1, screenshots=4, examples=12,
                          instructor_import=True, synthetic=True, production_approved=False)
    (output/"verified.json").write_text(json.dumps(result, indent=2)+"\n")
    print(result)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    if not __debug__:
        parser.error("Assertions are required")
    check(**vars(parser.parse_args()))
