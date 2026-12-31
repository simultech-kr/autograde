"""Exercise the portable bicycle editor and the actual files it hands to each audience."""
import argparse
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from test_faculty_studio import _run, _save, _student, _verify_download
    from check_student_delivery import _select as verify_handout
finally:
    sys.path.pop(0)

EDITOR = "1120a4c6e3bfd3e61323b71f41cedbe59a3a57fd1de13ee79be54ede2bbf4521"
TITLE = "2주차 · 자전거 이용료"
INSTRUCTOR = "Autograde-Instructor-Python.zip"


def check_archives(private, public, task, shell):
    with ZipFile(BytesIO(private)) as archive:
        assert sorted(archive.namelist()) == [
            "document.json", "download-info.json", "grading.zip", "negative.zip", "solution.zip", "starter.zip"]
        doc = json.loads(archive.read("document.json"))
        assert doc["title"] == TITLE and doc["description"] == task["task"]
        assert doc["tests"] == task["tests"] and doc["negative_score"] == 0
        for key in ("starter", "negative", "solution"):
            with ZipFile(BytesIO(archive.read(key + ".zip"))) as bundle:
                assert bundle.read("main.py").decode().strip() == task[key].strip()
        with ZipFile(BytesIO(archive.read("grading.zip"))) as rubric:
            assert json.loads(rubric.read("tests.json")) == {"tests": task["tests"], "negative_score": 0}
    with ZipFile(BytesIO(public)) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        html = archive.read("Autograde-Python-Lab.html")
    head, tail = map(b64decode, shell)
    assert html.startswith(head) and html.endswith(tail)
    hidden = [t for t in task["tests"] if not t["public"]]
    assert len(hidden) == 2
    secrets = [task[k].strip() for k in ("solution", "negative")]
    secrets.extend(t[k] for t in hidden for k in ("title", "evaluation", "hint"))
    for secret in secrets:
        assert secret.encode() not in html
        assert json.dumps(secret, ensure_ascii=False).encode() not in html


def export(page, task, out):
    get = page.locator
    expect(get("#preset")).to_have_value("bicycle")
    get("#title").fill(TITLE)
    get("#task").fill(task["task"])
    expect(get("#student-export")).to_be_disabled()
    _run(page, "모의 채점 통과")
    # The authoring preset's deliberately wrong answer is not the 60-point student attempt.
    expect(get(".trial-metrics strong")).to_have_text(["100점", "0점", "0점"])
    page.screenshot(path=out / "01-grading.png")
    get("#studio-preview").click()
    expect(get("#public h3").first).to_have_text(TITLE)
    for test in task["tests"]:
        assert (test["title"] in get("#public").inner_text()) == test["public"]
    for key in ("negative", "solution"):
        expect(get("#public")).not_to_contain_text(task[key].strip())
    page.screenshot(path=out / "02-preview.png")
    get("#close").click()
    expect(get("#student-export")).to_be_disabled()
    get("#approve").check()
    private = _save(page, "#download", INSTRUCTOR)
    _verify_download(page, private)
    public = _save(page, "#student-export", "student")
    name = f"Autograde-Student-2주차-자전거-이용료-{sha256(public).hexdigest()[:10]}.zip"
    expect(get("#student-saved")).to_contain_text(name)
    with TemporaryDirectory(dir=out) as workspace:
        candidate = Path(workspace) / name
        candidate.write_bytes(private)
        verify_handout(page, candidate, "private")
        expect(get("#student-proof")).to_contain_text("학생에게 보내지 마세요")
        candidate.write_bytes(public)
        verify_handout(page, candidate, "verified")
        expect(get("#student-proof")).to_contain_text(TITLE)
        expect(get("#student-proof")).to_contain_text(name)
        get("#student-proof").scroll_into_view_if_needed()
        page.screenshot(path=out / "04-handout.png")
    get("#title").fill(TITLE + " 수정")
    expect(get("#student-verify")).to_be_disabled()
    expect(get("#student-proof")).not_to_contain_text(name)
    expect(get("#approve")).not_to_be_checked()
    expect(get("#student-export")).to_be_disabled()
    expect(get("#download")).to_be_disabled()
    expect(get("#studio-preview")).to_be_hidden()
    get("#approve").check()
    expect(get("#student-export")).to_be_disabled()
    return private, public, name


def check(home, out):
    editor = home / "MAKE-LESSON.html"
    if not editor.is_file() or editor.is_symlink() or editor.stat().st_size != 18_477_600:
        raise ValueError("교수자용 이동 ZIP을 모두 풀고 MAKE-LESSON.html을 확인하세요.")
    raw = editor.read_bytes()
    if sha256(raw).hexdigest() != EDITOR:
        raise ValueError("검토한 자전거 과제 편집기와 다릅니다.")
    lessons = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])
    task = next(lesson for lesson in lessons if lesson["key"] == "bicycle")
    task["task"] = task["task"].replace(task["title"], TITLE)
    task["title"] = TITLE
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    shell = runtime.pop("studentShell")
    out.mkdir(mode=0o700)
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True) as browser, browser.new_context(
            offline=True, accept_downloads=True, service_workers="block", locale="ko-KR",
            viewport={"width": 1366, "height": 940}) as context:
        context.on("weberror", lambda err: errors.append(str(err.error)))
        context.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        context.on("request", lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None)
        start = context.new_page()
        start.goto((home / "START.html").as_uri())
        with start.expect_popup() as opened:
            start.locator('a[href="MAKE-LESSON.html"]').click()
        page = opened.value
        expect(page).to_have_url(editor.as_uri())
        expect(page.locator("header a")).to_have_attribute("href", "START.html")
        private, public, name = export(page, task, out)
        check_archives(private, public, task, shell)
        # The student receives the downloaded HTML, not the instructor preview.
        # Compare its entire lesson payload and runtime before running an independent answer.
        attempt = task["starter"].replace("return -1", "return min(3000, (max(0, minutes - 30) + 9) // 10 * 500)")
        with TemporaryDirectory(dir=out) as work:
            student = context.new_page()
            count = _student(public, dict(task, solution=attempt), runtime, student,
                             Path(work) / "Autograde-Python-Lab.html")
            assert count == 3
            expect(student.locator("#title")).to_contain_text(TITLE)
            student.screenshot(path=out / "03-student.png")
            student.locator("#export").click()
            expect(student.locator("#body")).to_contain_text("공용 PC")
            with student.expect_download() as saved:
                student.locator("#modal .solid").click()
            assert saved.value.suggested_filename == "main.py"
            submission = out / "student-work" / "main.py"
            submission.parent.mkdir(mode=0o700)
            saved.value.save_as(submission)
            assert submission.read_bytes() == attempt.encode()
            student.close()
        assert not context.cookies() and not errors, errors[:2]
        report = dict(offline=True, chrome=browser.version, editor_sha256=EDITOR, title=TITLE,
                      mock_scores=[100, 0, 0], public_passed=count, private_cases=2, edit_invalidated=True,
                      instructor_sha256=sha256(private).hexdigest(), student_sha256=sha256(public).hexdigest(),
                      student_zip=name, submission_sha256=sha256(submission.read_bytes()).hexdigest(), published=False)
    for folder, filename, data in (("instructor-only", INSTRUCTOR, private), ("student", name, public)):
        (out / folder).mkdir(mode=0o700)
        (out / folder / filename).write_bytes(data)
    (out / "authoring.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("PASS · offline Chrome, mock 100/0/0, preview, instructor and student ZIPs, edit lock, 3 public examples")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled.")
    os.umask(0o077)
    check(args.home.resolve(strict=True), args.evidence.absolute())
