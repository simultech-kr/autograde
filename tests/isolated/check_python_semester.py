"""Test all ten instructor ZIPs via course web import and isolated Python grading."""
import argparse
import base64
import json
from pathlib import Path
import runpy
import sys

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
WORKSHOP = ROOT / "examples/python-workshop"


def grade(folder, image, *, batch=False):
    from autograde.python_semester import STEPS
    kit = runpy.run_path(str(WORKSHOP / "semester/build_semester.py"))
    # Trust only the checked-in examples. Never run arbitrary instructor downloads.
    data = {}
    for name in STEPS:
        expected = kit["teacher_archive"](name)
        filename = folder / (name + "-all.zip")
        if filename.is_symlink() or filename.stat().st_size != len(expected) or filename.read_bytes() != expected:
            raise ValueError(f"검토한 과제와 다른 파일입니다. {name}")
        data[name] = expected
    sys.path.insert(0, str(WORKSHOP / "lessons"))
    try:
        helpers = runpy.run_path(str(WORKSHOP / "lessons/check.py"))
    finally:
        sys.path.pop(0)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    completed = []
    with demo["classroom"](image) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(locale="ko-KR")
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.route("**/*", lambda r: r.continue_(headers={**r.request.headers, "Authorization": auth})
                       if r.request.url.startswith(origin + "/") else r.abort())
            if batch:
                import check_semester_picker as picker
                form = picker.open_picker(page, root)
                form.locator("[data-term-all]").click()
                picker.submit(page, form, 303)
                picker.check_private(admin, course, tuple(STEPS))
                links = dict(zip(STEPS, picker.receipt(page, tuple(STEPS)), strict=True))
            for name, payload in data.items():
                if batch:
                    assert page.goto(links[name]).ok
                    draft = helpers["verify_and_publish"](page, course, admin)
                else:
                    draft = helpers["import_and_publish"](page, root, course, admin, name, payload)
                helpers["student_attempts"](demo, session, draft, payload)
                completed.append({"lesson": name, "first": draft["negative_score"], "latest": 100})
            assert not errors, errors
        finally:
            browser.close()
    return dict(synthetic=True, approved_for_production=False, graded=completed, batch=batch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instructor", type=Path)
    parser.add_argument("--image", required=True)
    parser.add_argument("--batch", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not disable assertions")
    print(json.dumps(grade(args.instructor, args.image, batch=args.batch)))
