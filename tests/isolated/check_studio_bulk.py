"""Exercise the offline Python instructor batch editor, then import and grade in a disposable portal.

Run with a reviewed MAKE-LESSON.html, desktop Chrome, and a preloaded Docker grading image.
No web server, network service, student account, or persistent course is used.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).resolve().parent)]
try:
    from autograde import python_faculty, python_faculty_studio
    from autograde.assignment_admin import AssignmentAdminService, _assignment_export
    from autograde.course_admin import CourseAdminService, initialize_course_admin
    from autograde.platform_state import PlatformStateStore
    from autograde.platform_runner_image import normalize_runner_image
    from autograde.settings import AppPaths
    from test_faculty_studio import _run, _save, _student, _verify_download
finally:
    del sys.path[:2]


DIGEST = "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
IMAGE = f"docker.io/library/autograde-kit-python-312-{DIGEST[:16]}@sha256:{DIGEST}"
INSTRUCTOR = "Autograde-Instructor-Python.zip"
CASES = [
    dict(title="세 번째 구간의 시작", input="51\n", output="1500\n", public=False, weight=10,
         evaluation="올림이 필요한 다음 구간을 확인합니다.", hint="몫과 나머지를 함께 비교하세요."),
    dict(title="상한 도달 직전", input="71\n", output="2500\n", public=False, weight=10,
         evaluation="상한을 적용하기 직전의 비용을 확인합니다.", hint="상한보다 낮은 구간도 검토하세요."),
]


def _rehearse_batch(page, lesson):
    get = page.locator
    get("#preset").select_option("bicycle")
    get("[data-step=grading]").click()
    expect(get("#cases details")).to_have_count(5)
    get("#bulk-open").click()
    expect(get("#bulk-dialog")).to_be_visible()
    expect(get("#bulk-weight")).to_have_value("10")
    expect(get("#bulk-format")).to_have_value("lines")
    expect(get("#bulk-lf")).to_be_checked()
    initial_task = get("#task").input_value()
    inputs = get("#bulk-input")
    status = get("#bulk-status")
    apply = get("#bulk-apply")
    rows = get("#bulk-rows fieldset")

    # Invalid batches, even after a valid first run, cannot leave partial changes.
    too_many = "\n".join(map(str, range(200, 246)))  # five existing + 46 new
    for invalid, reason in (("30\n51", "기존"), ("51\n51", "같습니다"),
                            (too_many, "50"), ("51\ninvalid", "2번")):
        inputs.fill(invalid)
        get("#bulk-run").click()
        expect(status).to_have_attribute("data-state", "error", timeout=30000)
        expect(status).to_contain_text(reason)
        expect(apply).to_be_disabled()
        expect(rows).to_have_count(0)
        expect(get("#cases details")).to_have_count(5)
        expect(get("iframe")).to_have_count(0)

    # The solution reads the first line. The remaining bytes still belong to the input.
    get("#bulk-format").select_option("blocks")
    get("#bulk-lf").uncheck()
    inputs.fill("51\n 1\n---\n71\n 2")
    get("#bulk-run").click()
    expect(status).to_have_attribute("data-state", "ready", timeout=30000)
    assert rows.locator("pre").all_text_contents() == ["51\n 1", "71\n 2"]
    expect(get("#bulk-review")).to_be_disabled()
    expect(get("#bulk-run")).to_be_disabled()
    get("#bulk-task-fix").click()
    expect(get("#bulk-task")).to_have_value(initial_task.replace(
        "공개 예시 세 개와 비공개 테스트 두 개가 각각 20점입니다.", "공개 예시와 비공개 테스트를 함께 채점합니다."))
    rows.first.locator("[name=title]").fill("기억할 제목")
    rows.first.locator("details summary").click()
    rows.first.locator("[name=hint]").fill("올림 위치를 확인하세요.")
    rows.first.locator("[name=output]").fill("9999\n")
    get("#bulk-review").check()
    expect(apply).to_be_enabled()
    inputs.fill("61")
    expect(apply).to_be_disabled()
    expect(get("#bulk-review")).not_to_be_checked()
    expect(rows).to_have_count(0)
    inputs.fill("61\n---\n51\n 1")
    get("#bulk-run").click()
    expect(status).to_have_attribute("data-state", "ready", timeout=30000)
    expect(rows.last.locator("[name=title]")).to_have_value("기억할 제목")
    expect(rows.last.locator("[name=hint]")).to_have_value("올림 위치를 확인하세요.")
    expect(rows.first.locator("[name=hint]")).to_have_value("")
    expect(rows.last.locator("[name=output]")).to_have_value("1500\n")
    expect(get("#bulk-review")).to_be_enabled()
    expect(get("#bulk-review")).not_to_be_checked()
    get("#bulk-close").click()

    text = "".join(c["input"] for c in CASES)
    get("#bulk-open").click()
    get("#bulk-example").click()
    expect(inputs).to_have_value(text.rstrip("\n"))
    get("#bulk-run").click()
    expect(get("#bulk-stop")).to_be_visible()
    get("#bulk-stop").click()
    expect(get("iframe")).to_have_count(0)
    get("#bulk-close").click()
    expect(get("#cases details")).to_have_count(5)
    expect(get("#total")).to_have_text("100점")

    get("#bulk-open").click()
    inputs.focus()
    page.keyboard.insert_text(text)
    get("#bulk-run").click()
    expect(status).to_have_attribute("data-state", "ready", timeout=30000)
    expect(rows).to_have_count(2)
    expect(get("iframe")).to_have_count(0)
    expect(apply).to_be_disabled()
    expect(get("#bulk-score")).to_contain_text("120")
    get("#bulk-weight").fill("0")
    expect(status).to_have_attribute("data-state", "error")
    expect(apply).to_be_disabled()
    get("#bulk-weight").fill("10")
    expect(status).to_have_attribute("data-state", "ready")
    if not get("#bulk-task").is_visible():
        get("#bulk-problem summary").click()
    expect(get("#bulk-task")).to_have_value(initial_task)
    get("#bulk-task").fill(lesson["task"])
    expect(get("#task")).to_have_value(initial_task)
    for i, case in enumerate(CASES):
        row = rows.nth(i)
        expect(row.locator("[name=output]")).to_have_value(case["output"])
        row.locator("details summary").click()
        for name in ("title", "evaluation", "hint"):
            row.locator(f"[name={name}]").fill(case[name])
    for width, theme in ((320, "dark"), (768, "light"), (1280, "light")):
        page.set_viewport_size(dict(width=width, height=820))
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert get("#bulk-dialog").evaluate("d => d.scrollWidth <= d.clientWidth + 1")
    expect(get("#cases details")).to_have_count(5)
    get("#bulk-review").check()
    expect(apply).to_be_enabled()
    # An edit after review invalidates that approval even if the value is changed back.
    output = rows.first.locator("[name=output]")
    output.fill("1501\n")
    expect(apply).to_be_disabled()
    output.fill(CASES[0]["output"])
    expect(get("#bulk-review")).not_to_be_checked()
    get("#bulk-review").check()
    apply.click()
    expect(get("#bulk-dialog")).not_to_be_visible()
    expect(get("#task")).to_have_value(lesson["task"])
    expect(get("#bulk-note")).to_contain_text("120")
    expect(get("#cases details")).to_have_count(7)
    expect(get("#total")).to_have_text("120점")
    expect(get("#examples")).to_have_text("3개")
    expect(get("#approve")).not_to_be_checked()
    expect(get("#student-export")).to_be_disabled()
    for i in (5, 6):
        expect(get("#cases details").nth(i).locator("[name=scope]")).to_have_value("private")
    print("PASS · input limits, blocks, stale preview, stop, explicit review, private cases and 3 widths", flush=True)


def _export(page, lesson):
    get = page.locator
    _run(page, "모의 채점 통과")
    assert get(".trial-metrics strong").all_text_contents() == ["120점", "0점", "0점"]
    get("#studio-preview").click()
    expect(get("#sample")).to_be_visible()
    for case in CASES:
        expect(get("#public")).not_to_contain_text(case["title"])
        assert case["output"].strip() not in get("#public").inner_text()
    get("#close").click()
    get("#approve").check()
    private = _save(page, "#download", INSTRUCTOR)
    _verify_download(page, private)
    public = _save(page, "#student-export", "student")
    for data, state in ((private, "private"), (public, "verified")):
        with page.expect_file_chooser() as chooser:
            get("#student-verify").click()
        chooser.value.set_files(dict(name="lesson.zip", mimeType="application/zip", buffer=data))
        expect(get("#student-proof")).to_have_attribute("data-status", state, timeout=20000)
    # Reopening a reviewed teacher file must retain the seven tests, not approval.
    get("#blank").click()
    get("#file").set_input_files(dict(name=INSTRUCTOR, mimeType="application/zip", buffer=private))
    expect(get("#saved")).to_contain_text("과제를 열었습니다")
    expect(get("#task")).to_have_value(lesson["task"])
    expect(get("#total")).to_have_text("120점")
    expect(get("#cases details")).to_have_count(7)
    expect(get("#student-export")).to_be_disabled()
    expect(get("#approve")).not_to_be_checked()
    return private, public


def _portal(private, lesson, work, image):
    document, archives = _assignment_export(private)
    assert document["description"] == lesson["task"] and document["tests"] == lesson["tests"]
    for role, data in archives.items():
        with ZipFile(BytesIO(data)) as code:
            assert code.read("main.py").decode() == lesson[role]
            if role == "starter":
                text = code.read("README.md").decode()
                assert all(case["title"] not in text for case in CASES)
    paths = AppPaths.from_value(work / "db").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    admin = AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                   grading_runtime="docker", runner_image=image, languages=("python",))
    course = "come2201"
    preview = admin.preview_assignment_archive(course, private)
    assert (preview["practice_count"], preview["test_count"], preview["max_score"]) == (3, 7, 120)
    draft = admin.import_assignment_archive(course, private, creation_key="bulk-bicycle-draft-01",
                                            review_sha256=preview["sha256"])
    assert draft["visibility"] == "draft" and draft["tests"] == lesson["tests"]
    job = admin.queue_check(course, draft["draft_id"], draft["revision"], trusted_code_confirmed=True)
    assert admin.run_one()
    result = admin.get_check(course, job["job_id"])
    assert result["status"] == "succeeded", result["details"].get("error_type")
    assert {t["case"]: t["score"] for t in result["details"]["cases"] if t["passed"]} == {
        "solution": 120, "negative": 0}
    assert admin.get_draft(course, draft["draft_id"])["published_assignment_id"] is None
    print("PASS · private portal draft, seven cases, Docker 120/0, unpublished")


def check(studio, digest, image, *, example=None):
    if not __debug__:
        raise ValueError("Use Python without -O.")
    if example is not None:
        example = Path(os.path.abspath(example))
        if (digest != python_faculty_studio.BULK_STUDIO_SHA256 or image != normalize_runner_image(IMAGE)
                or example.resolve() != example or example.exists() or not example.parent.is_dir()):
            raise ValueError("Use the reviewed studio and grading image, and a new folder for sample files.")
    if not studio.is_file() or studio.is_symlink() or studio.stat().st_size > 24 << 20:
        raise ValueError("Use a reviewed local MAKE-LESSON.html")
    raw = studio.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Expected a reviewed bulk instructor studio")
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    lesson = next(item for item in python_faculty._examples() if item["key"] == "bicycle")
    # Keep the task's score description accurate after adding two 10-point private cases.
    lesson["task"] = lesson["task"].rsplit("\n\n", 1)[0] + "\n\n총점은 120점입니다."
    lesson["tests"].extend(CASES)
    errors = []
    with TemporaryDirectory(prefix="bulk-studio-") as scratch:
        work = Path(scratch).resolve()
        path = work / "MAKE-LESSON.html"
        path.write_bytes(raw)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome, \
                chrome.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
            ctx.on("weberror", lambda _: errors.append("script"))
            ctx.on("request", lambda req: errors.append("network") if req.url.startswith(("https:", "http:")) else None)
            teacher = ctx.new_page()
            teacher.goto(path.as_uri())
            _rehearse_batch(teacher, lesson)
            private, public = _export(teacher, lesson)
            student = ctx.new_page()
            assert _student(public, lesson, runtime, student, work / "autograde.html") == 3
            for case in CASES:
                assert case["title"].encode() not in (work / "autograde.html").read_bytes()
            assert not errors, errors
            print("PASS · Chrome 120/0/0, private ZIP reload, handout verification, only 3 public exercises", flush=True)
        _portal(private, lesson, work, image)
    assert not work.exists()
    if example is not None:
        # No saved work or browser profile is copied. Release only the two
        # in-memory downloads after both offline practice and server checks pass.
        example.mkdir(mode=0o700)
        for role, name, data in (("student", "Autograde-Python-Lab.zip", public),
                                 ("instructor-only", INSTRUCTOR, private)):
            folder = example / role
            folder.mkdir(mode=0o700)
            with (folder / name).open("xb") as dest:
                dest.write(data)
            print(sha256(data).hexdigest(), role + "/" + name)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--studio-sha256", help="Independent SHA-256 for a pre-release studio build")
    parser.add_argument("--image", default=IMAGE, help="Preloaded Python image pinned by digest")
    parser.add_argument("--example", type=Path, help="New folder for the verified student and instructor sample ZIPs")
    args = parser.parse_args()
    os.umask(0o077)
    check(args.studio, args.studio_sha256 or python_faculty_studio.BULK_STUDIO_SHA256,
          normalize_runner_image(args.image), example=args.example)
