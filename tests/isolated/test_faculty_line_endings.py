"""Use --python-editor-browser chrome and --isolated-grading-image with a verified public Python lab."""
from io import BytesIO
import json
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from autograde import python_faculty, python_faculty_studio, python_lab_browser
from autograde.assignment_admin import AssignmentAdminService, _assignment_export
from autograde.course_admin import CourseAdminService, initialize_course_admin
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from test_faculty_studio import _run, _save, _verify_download
from test_python_lesson_export import _stock_lab


INSTRUCTOR = "Autograde-Instructor-Python.zip"
PAIRS = [("3\n", "합계 6\n"), ("4\n\n", "합계 8\n\n"), ("5", "합계 10")]


def _new_problem(page):
    from playwright.sync_api import expect

    q = page.locator
    q("#blank").click()
    q("#title").fill("정수 두 배 출력")
    q("#task").fill("두 배를 출력하고 4일 때는 빈 줄을 추가합니다. 5일 때는 줄바꿈을 생략합니다.")
    q("#starter").fill("a = int(input())\n# TODO\n")
    q("[data-step=keys]").click()
    q("#solution").fill('a = int(input())\nprint("합계", a * 2, end="" if a == 5 else "\\n")\nif a == 4: print()\n')
    q("#negative").fill('print("합계", int(input()))\n')
    q("[data-step=grading]").click()
    for i, pair in enumerate(PAIRS):
        if i:
            q("#add").click()
        row = q("#cases details").nth(i)
        row.locator("[name=title]").fill(f"예제 {i + 1}")
        row.locator("[name=weight]").fill(["40", "30", "30"][i])
        row.locator("[name=scope]").select_option("exercise")
        for key, value in zip(("input", "output"), pair, strict=True):
            box = row.locator(f"[name={key}]")
            extra = row.locator(f"[name={key}LF]")
            expect(extra).to_be_checked()
            if i == 0:
                # Chrome text insertion without replacing the user's system clipboard.
                box.focus()
                page.keyboard.insert_text(value.replace("\n", "\r\n"))
            else:
                box.fill(value)
            if i == 2:
                expect(extra).to_be_checked()
                extra.uncheck()
            expect(extra).not_to_be_checked()
            expect(row.locator(f"[data-end={key}]")).to_contain_text(["1개", "2개", "없음"][i])
    expect(q("#bad")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def _check_counts(page):
    from playwright.sync_api import expect

    q = page.locator
    # An explicitly selected extra blank line must survive an edit in the middle.
    row = q("#cases details").first
    extra = row.locator("[name=outputLF]")
    extra.check()
    body = row.locator("[name=output]")
    body.focus()
    body.evaluate("el => el.setSelectionRange(1, 1)")
    body.press("x")
    body.press("Backspace")
    expect(extra).to_be_checked()
    expect(row.locator("[data-end=output]")).to_contain_text("2개")
    _run(page, "정답이 1번")
    details = q("#studio-body details[open]")
    expect(details).to_contain_text("예상 출력 · 마지막 줄바꿈 2개")
    expect(details).to_contain_text("실제 출력 · 마지막 줄바꿈 1개")
    q("#studio-close").click()
    extra.uncheck()
    _run(page, "모의 채점 통과")
    assert q(".trial-metrics strong").all_text_contents() == ["100점", "0점", "0점"]
    q("#studio-preview").click()


def _roundtrip(page, studio):
    from playwright.sync_api import expect

    q = page.locator
    _new_problem(page)
    if studio:
        _check_counts(page)
    else:
        q("#preview").click()
    for ending in ("1개", "2개", "없음"):
        expect(q("#public")).to_contain_text(f"예상 출력 · 마지막 줄바꿈 {ending}")
    q("#close").click()
    q("#approve").check()
    raw = _save(page, "#download", INSTRUCTOR)
    _verify_download(page, raw)
    if studio:
        with ZipFile(BytesIO(_save(page, "#student-export", "student"))) as bundle:
            html = bundle.read(python_lab_browser.PAGE)
        data = json.loads(html.split(python_faculty_studio.SEPARATOR)[1].split(b"</script>")[0])
        assert [(t["input"], t["output"]) for t in data["lessons"][0]["cases"]] == PAIRS
    q("#blank").click()
    q("#file").set_input_files(dict(name=INSTRUCTOR, mimeType="application/zip", buffer=raw))
    expect(q("#title")).to_have_value("정수 두 배 출력")
    q("#approve").check()
    again = _save(page, "#download", INSTRUCTOR)
    assert again == raw
    document, _ = _assignment_export(again)
    assert [(t["input"], t["output"]) for t in document["tests"]] == PAIRS
    return again


def test_new_assignment_preserves_line_endings(tmp_path, request, isolated_runtime, isolated_image):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select --python-editor-browser chrome or chromium")
    from playwright.sync_api import sync_playwright

    root = tmp_path.resolve()
    lab = root / "python-lab"
    lab.mkdir()
    (lab / python_lab_browser.PAGE).write_bytes(_stock_lab(root).read_bytes())
    studio = python_faculty_studio.render(SimpleNamespace(paths=SimpleNamespace(root=root)))
    errors, downloads = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        for name, data, width in (("editor", python_faculty.render(), 320), ("studio", studio, 1366)):
            file = root / f"{name}.html"
            file.write_bytes(data)
            with browser.new_context(offline=True, service_workers="block", viewport=dict(width=width, height=820)) as context:
                context.on("weberror", lambda _: errors.append("script"))
                context.on("request", lambda req: errors.append("network")
                           if req.url.startswith(("http:", "https:")) else None)
                page = context.new_page()
                page.goto(file.as_uri())
                downloads.append(_roundtrip(page, name == "studio"))
                assert not errors
    assert downloads[0] == downloads[1]
    paths = AppPaths.from_value(root / "db").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    service = AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                     grading_runtime=isolated_runtime, runner_image=isolated_image, languages=("python",))
    course, raw = "come2201", downloads[1]
    preview = service.preview_assignment_archive(course, raw)
    draft = service.import_assignment_archive(course, raw, creation_key="line-endings-check-01",
                                              review_sha256=preview["sha256"])
    assert [(t["input"], t["output"]) for t in draft["tests"]] == PAIRS
    job = service.queue_check(course, draft["draft_id"], draft["revision"], trusted_code_confirmed=True)
    assert service.run_one()
    checked = service.get_check(course, job["job_id"])
    assert checked["status"] == "succeeded", checked["details"].get("error_type")
    assert {c["case"]: c["score"] for c in checked["details"]["cases"] if c["passed"]} == {
        "solution": 100, "negative": 0,
    }
