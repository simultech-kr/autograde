"""Run with AUTOGRADE_PROFESSOR_STUDIO_KIT set to the R10.49.2 standard trial tar."""
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from runpy import run_path
from zipfile import ZipFile

import pytest

from test_faculty_studio import _run, _save, _student, _verify_download


ROOT = Path(__file__).resolve().parents[2]


def _check_instructor(data, lesson):
    with ZipFile(BytesIO(data)) as archive:
        assert sorted(archive.namelist()) == [
            "document.json", "download-info.json", "grading.zip", "negative.zip", "solution.zip", "starter.zip"]
        doc = json.loads(archive.read("document.json"))
        assert doc["title"] == lesson["title"] and doc["description"] == lesson["task"]
        assert doc["tests"] == lesson["tests"] and doc["negative_score"] == 60
        for role in ("starter", "solution", "negative"):
            with ZipFile(BytesIO(archive.read(role + ".zip"))) as code:
                assert code.read("main.py").decode().strip() == lesson[role].strip()
        with ZipFile(BytesIO(archive.read("grading.zip"))) as grading:
            assert json.loads(grading.read("tests.json")) == {"tests": doc["tests"], "negative_score": 60}


def test_reviewed_kit_professor_studio(tmp_path):
    kit = os.environ.get("AUTOGRADE_PROFESSOR_STUDIO_KIT")
    if not kit:
        pytest.skip("Requires the reviewed R10.49.2 standard kit and offline Chrome")
    from playwright.sync_api import expect, sync_playwright

    build = run_path(str(ROOT / "scripts/build_professor_studio.py"))["build"]
    instructor, student = tmp_path / "instructor-only", tmp_path / "student"
    instructor.mkdir(mode=0o700)
    student.mkdir(mode=0o700)
    editor = instructor / "MAKE-LESSON.html"
    report = build(Path(kit), editor)
    source = (ROOT / "src/autograde/python_faculty_studio.py").read_bytes()
    assert sha256(source).hexdigest() == report["module_sha256"]
    assert report["sha256"] == "8d2a232ba82f9ae7cb22b853133e5698d4fb96e14262e38e7d80c1b8f13281dc"
    raw = editor.read_bytes()
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    head, tail = map(b64decode, runtime.pop("studentShell"))
    lesson = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])[0]
    assert lesson["key"] == "addition"
    title = "파이썬 실습 01 · 두 정수의 합"
    lesson["task"] = lesson["task"].replace(lesson["title"], title)
    lesson["title"] = title
    lesson["solution"] += "# INSTRUCTOR_ONLY\n"
    hidden = lesson["tests"][1]
    assert not hidden["public"]
    hidden.update(title="음수 결과 검산", input="-537 29\n", output="-508\n")
    secrets = ("INSTRUCTOR_ONLY", "print(x + y)", "print(abs(x + y))", hidden["title"], hidden["input"].strip())
    errors = []
    flags = ["--disable-background-networking", "--disable-component-update", "--disable-sync",
             "--no-default-browser-check", "--password-store=basic", "--use-mock-keychain"]
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", args=flags) as chrome, chrome.new_context(
        locale="ko-KR", service_workers="block", offline=True, accept_downloads=True
    ) as context:
        context.on("weberror", lambda e: errors.append("script error"))
        context.on("console", lambda m: errors.append("console error") if m.type == "error" else None)
        context.on("request", lambda req: errors.append("unexpected request") if not (
            req.url.startswith(tmp_path.as_uri() + "/") or re.fullmatch("blob:null/[0-9a-f-]{36}", req.url)) else None)
        page = context.new_page()
        page.goto(editor.as_uri())
        get = page.locator
        expect(get("#preset")).to_have_value("addition")
        get("#title").fill(title)
        get("#task").fill(lesson["task"])
        get("[data-step=keys]").click()
        get("#solution").fill(lesson["solution"])
        get("[data-step=grading]").click()
        row = get("#cases details").last
        if not row.evaluate("el => el.open"):
            row.locator("summary").click()
        for key in ("title", "input", "output"):
            row.locator(f"[name={key}]").fill(hidden[key].strip())
        expect(get("#student-export")).to_be_disabled()
        _run(page, "모의 채점 통과")
        scores = get(".trial-metrics strong").all_text_contents()
        assert scores == ["100점", "60점", "0점"]
        page.screenshot(path=tmp_path / "mock-grading.png")
        get("#studio-preview").click()
        expect(get("#public")).to_contain_text(title)
        for secret in secrets:
            expect(get("#public")).not_to_contain_text(secret)
        get("#close").click()
        expect(get("#student-export")).to_be_disabled()
        get("#approve").check()
        name = "Autograde-Instructor-Python.zip"
        private = _save(page, "#download", name)
        _verify_download(page, private)
        _check_instructor(private, lesson)
        (instructor / name).write_bytes(private)
        public = _save(page, "#student-export", "student")
        filename = re.search(r"Autograde-Student-[^/\\]+?\.zip", get("#student-saved").inner_text())[0]
        assert filename.endswith("-" + sha256(public).hexdigest()[:10] + ".zip")
        student_page = context.new_page()
        lab = tmp_path / "public.html"
        # Enter a student's own implementation in the practice page. The
        # instructor's canary and answer must stay out of the demo screenshot.
        attempt = "a, b = map(int, input().split())\nresult = a + b\nprint(result)\n"
        count = _student(public, dict(lesson, solution=attempt), runtime, student_page, lab)
        html = lab.read_bytes()
        assert count == 1 and html.startswith(head) and html.endswith(tail)
        assert all(s.encode() not in html for s in secrets)
        expect(student_page.locator("#source")).to_have_value(attempt)
        student_page.screenshot(path=tmp_path / "student-practice.png")
        assert not errors, errors
        (student / filename).write_bytes(public)
        report.update(title=title, chrome=chrome.version, offline=True, errors=errors, scores=scores,
                      public_passed=count, private_cases=1, private_markers_absent=True,
                      instructor_zip_sha256=sha256(private).hexdigest(), student_zip_name=filename,
                      student_zip_sha256=sha256(public).hexdigest(), instructor_zip_rechecked=True)
    (tmp_path / "studio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
