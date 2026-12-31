"""Export the bicycle workshop through offline Chrome, then import and validate in a scratch portal.

Use PYTHONPATH=src and a reviewed instructor-only studio, local Chrome, and the trial Docker image.
The destination must not exist. Only the student/ folder is suitable for distribution to students.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from autograde.assignment_admin import AssignmentAdminService
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.platform_state import PlatformStateStore
from autograde.python_faculty_studio import STUDIO_SHA256
from autograde.settings import AppPaths
from test_professor_studio import _check_instructor, _run, _save, _student, _verify_download

ROOT = Path(__file__).resolve().parents[2]
COURSE = "come2201"
INSTRUCTOR = "Autograde-Instructor-Python.zip"


def validate(raw, image, work):
    paths = AppPaths.from_value(work / "db").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    service = AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course,
        grading_runtime="docker", runner_image=image, languages=("python",))
    preview = service.preview_assignment_archive(COURSE, raw)
    assert preview["language"] == "python" and preview["practice_count"] == 3
    draft = service.import_assignment_archive(
        COURSE, raw, creation_key="bicycle-delivery-trial-01", review_sha256=preview["sha256"])
    assert draft["visibility"] == "draft" and draft["published_assignment_id"] is None
    assert draft["opens_at"] is draft["due_at"] is None
    assert len(draft["tests"]) == 5 and draft["negative_score"] == 60
    job = service.queue_check(COURSE, draft["draft_id"], draft["revision"], trusted_code_confirmed=True)
    assert service.run_one()
    checked = service.get_check(COURSE, job["job_id"])
    assert checked["status"] == "succeeded", checked["details"].get("error_type")
    cases = checked["details"]["cases"]
    scores = {case["case"]: case["score"] for case in cases if case["passed"]}
    assert scores == {"solution": 100, "negative": 60}
    assert service.get_draft(COURSE, draft["draft_id"])["published_assignment_id"] is None
    return scores


def export(studio, image, output):
    raw = studio.read_bytes()
    if sha256(raw).hexdigest() != STUDIO_SHA256 or not __debug__:
        raise ValueError("Run Python without -O and use the reviewed studio.")
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    presets = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])
    partial = (ROOT / "src/autograde/workshops/python_bicycle/instructor/partial.py").read_text(encoding="utf-8")
    lesson = dict(next(d for d in presets if d["key"] == "bicycle"), negative=partial, negative_score=60)
    errors = []
    with TemporaryDirectory(prefix="bicycle-") as scratch:
        work = Path(scratch).resolve()
        editor = work / "MAKE-LESSON.html"
        editor.write_bytes(raw)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
            offline=True, service_workers="block", accept_downloads=True, locale="ko-KR"
        ) as ctx:
            ctx.on("weberror", lambda _: errors.append("browser script error"))
            ctx.on("console", lambda m: errors.append("console error") if m.type == "error" else None)
            ctx.on("request", lambda req: errors.append("unexpected request") if not (
                req.url.startswith(work.as_uri() + "/") or re.fullmatch("blob:null/[0-9a-f-]{36}", req.url)) else None)
            page = ctx.new_page()
            page.goto(editor.as_uri())
            get = page.locator
            get("#preset").select_option("bicycle")
            get("[data-step=keys]").click()
            get("#negative").fill(partial)
            get("[data-step=grading]").click()
            get("#expected").fill("60")
            _run(page, "모의 채점 통과")
            scores = get(".trial-metrics strong").all_text_contents()
            assert scores == ["100점", "60점", "0점"], scores
            get("#studio-preview").click()
            expect(get("#public")).to_contain_text(lesson["title"])
            get("#close").click()
            get("#approve").check()
            private = _save(page, "#download", INSTRUCTOR)
            _verify_download(page, private)
            _check_instructor(private, lesson)
            public = _save(page, "#student-export", "student")
            filename = re.search(r"Autograde-Student-[^/\\]+?\.zip", get("#student-saved").inner_text())[0]
            assert filename.endswith("-" + sha256(public).hexdigest()[:10] + ".zip")
            student = ctx.new_page()
            assert _student(public, lesson, runtime, student, work / "practice.html") == 3
            student.locator("#source").fill(partial)
            student.locator("#run").click()
            expect(student.locator("#count")).to_have_text("2 / 3 통과", timeout=20000)
            assert not errors, errors
            report = dict(offline_chrome=chrome.version, studio_sha256=STUDIO_SHA256, title=lesson["title"],
                          public_passes=[3, 2], public_cases=3, private_cases=2, instructor_mock=scores,
                          instructor_sha256=sha256(private).hexdigest(), student_sha256=sha256(public).hexdigest(),
                          runner_image=image, published=False, approval=False)
        report["docker_scores"] = validate(private, image, work)
    output.mkdir(mode=0o700)
    for folder, name, data in (("student", filename, public), ("instructor-only", INSTRUCTOR, private)):
        (output / folder).mkdir(mode=0o700)
        (output / folder / name).write_bytes(data)
    (output / "bicycle.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Use a new output directory")
    export(args.studio, args.image, args.output)
