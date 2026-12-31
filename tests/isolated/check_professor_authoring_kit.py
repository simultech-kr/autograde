"""Open the actual teacher handoff and perform the 70/30 exercise in offline Chrome."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from test_faculty_studio import _run, _save, _student, _verify_download

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_professor_authoring_kit as kit
finally:
    sys.path.pop(0)


def validate(root, raw, image):
    """Never run arbitrary archives. Only permit the exact reviewed, synthetic 70/30 edit."""
    from autograde import assignment_admin
    from autograde.course_admin import CourseAdminService, initialize_course_admin
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    assert sha256(raw).hexdigest() == "fc86dc9a085d2c02cbc0f4ebb27ae69b38d2b1d9222ccd4419a4aa59a649e8dc"
    paths = AppPaths.from_value(root / "scratch").ensure()
    state = PlatformStateStore(paths.database)
    initialize_course_admin(state)
    service = assignment_admin.AssignmentAdminService(
        state, paths, course_status=CourseAdminService(state).get_course,
        grading_runtime="docker", runner_image=image, languages=("python",))
    course = "come2201"
    preview = service.preview_assignment_archive(course, raw)
    assert preview["practice_count"] == 1 and preview["language"] == "python"
    draft = service.import_assignment_archive(
        course, raw, creation_key="sample-python-edited-70-30", review_sha256=preview["sha256"])
    assert draft["title"] == "실습 01 · 정수 덧셈" and draft["visibility"] == "draft"
    assert draft["opens_at"] is None and draft["due_at"] is None
    assert [case["weight"] for case in draft["tests"]] == [70, 30] and draft["negative_score"] == 70
    job = service.queue_check(course, draft["draft_id"], draft["revision"], trusted_code_confirmed=True)
    assert service.run_one()
    checked = service.get_check(course, job["job_id"])
    assert checked["status"] == "succeeded", checked["details"].get("error_type")
    scores = {case["case"]: case["score"] for case in checked["details"]["cases"] if case["passed"]}
    assert scores == {"solution": 100, "negative": 70}
    assert service.get_draft(course, draft["draft_id"])["published_assignment_id"] is None
    return dict(imported_private=True, published=False, docker_scores=scores, image=image,
                server_module_sha256=sha256(assignment_admin.__loader__.get_data(assignment_admin.__file__)).hexdigest())


def browser(root, evidence):
    failures = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as chrome, chrome.new_context(
            locale="ko-KR", accept_downloads=True, offline=True, service_workers="block") as ctx:
        ctx.on("weberror", lambda _: failures.append("script"))
        ctx.on("console", lambda message: failures.append("console") if message.type == "error" else None)
        ctx.on("request", lambda request: failures.append("network") if not (
            request.url.startswith(root.as_uri() + "/") or re.fullmatch(r"blob:null/[0-9a-f-]{36}", request.url)) else None)
        page = ctx.new_page()
        page.goto((root / "START.html").as_uri())
        for width in (1366, 768, 375, 320):
            page.set_viewport_size({"width": width, "height": 900})
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                for node in page.locator("details").all():
                    if not node.evaluate("n => n.open"):
                        node.locator("summary").click()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if (width, theme) in {(1366, "light"), (375, "dark")}:
                    page.screenshot(path=evidence / f"guide-{width}.png", full_page=True)
        page.set_viewport_size({"width": 1366, "height": 900})
        page.emulate_media(color_scheme="light")
        for index, node in enumerate(page.get_by_role("checkbox").all()):
            node.check()
            expect(page.locator("#count")).to_have_text(f"직접 확인 {index + 1} / 3")
        page.locator("#reset").click()
        expect(page.locator("#count")).to_have_text("직접 확인 0 / 3")
        for anchor in page.locator('a[href^="#"]').all():
            anchor.click()
            assert page.url.endswith(anchor.get_attribute("href"))
        for anchor in page.locator('a[href^="workshop/"]').all():
            with ctx.expect_page() as event:
                anchor.click()
            tab = event.value
            tab.wait_for_load_state()
            assert tab.url == (root / anchor.get_attribute("href")).as_uri()
            assert tab.evaluate("window.opener===null")
            tab.close()
        sample = _save(page, "a[download]", kit.BICYCLE)
        assert sha256(sample).hexdigest() == kit.PINS[kit.SAMPLE][1]
        with ctx.expect_page() as event:
            page.get_by_role("link", name="과제 편집기 열기").click()
        editor = event.value
        editor.wait_for_load_state()
        assert editor.evaluate("window.opener===null")
        raw = (root / "instructor-only" / kit.EDITOR).read_bytes()
        runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
        runtime.pop("studentShell")
        lesson = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])[0]
        get = editor.locator
        expect(get("#preset")).to_have_value("addition")
        assert lesson["title"] == "부호가 있는 두 정수의 합"
        title = "실습 01 · 정수 덧셈"
        lesson["task"] = lesson["task"].replace(lesson["title"], title)
        lesson["title"] = title
        get("#title").fill(title)
        get("#task").fill(lesson["task"])
        get("[data-step=keys]").click()
        get("[data-step=grading]").click()
        for index, weight in enumerate((70, 30)):
            row = get("#cases details").nth(index)
            if not row.evaluate("n => n.open"):
                row.locator("summary").click()
            row.locator("[name=weight]").fill(str(weight))
            lesson["tests"][index]["weight"] = weight
        get("#expected").fill("70")
        expect(get("#student-export")).to_be_disabled()
        _run(editor, "모의 채점 통과")
        scores = get(".trial-metrics strong").all_text_contents()
        assert scores == ["100점", "70점", "0점"]
        get("#studio-preview").click()
        expect(get("#public")).to_contain_text(title)
        hidden = lesson["tests"][1]
        for secret in (hidden["input"].strip(), hidden["title"], lesson["negative"].strip(), lesson["solution"].strip()):
            expect(get("#public")).not_to_contain_text(secret)
        get("#close").click()
        get("#approve").check()
        private = _save(editor, "#download", kit.SAMPLE)
        _verify_download(editor, private)
        with ZipFile(BytesIO(private)) as archived:
            doc = json.loads(archived.read("document.json"))
            assert doc["title"] == title and doc["description"] == lesson["task"]
            assert doc["tests"] == lesson["tests"] and doc["negative_score"] == 70
        public = _save(editor, "#student-export", "student")
        practice = ctx.new_page()
        assert _student(public, lesson, runtime, practice, root / "public.html") == 1
        assert hidden["input"].strip().encode() not in (root / "public.html").read_bytes()
        practice.screenshot(path=evidence / "student.png")
        # The second exercise must load as a separate assignment. Its public
        # export requires a fresh grading run and approval.
        with editor.expect_file_chooser() as choice:
            get("#open").click()
        choice.value.set_files(dict(name=kit.BICYCLE, mimeType="application/zip", buffer=sample))
        expect(get("#title")).to_have_value("캠퍼스 자전거 대여료 계산하기")
        expect(get("#approve")).not_to_be_checked()
        expect(get("#student-export")).to_be_disabled()
        _run(editor, "모의 채점 통과")
        bicycle_scores = get(".trial-metrics strong").all_text_contents()
        assert bicycle_scores == ["100점", "60점", "0점"]
        assert not failures, failures
        return private, dict(passed=True, synthetic=True, instructor_only=True, production_approved=False,
                    offline_chrome=chrome.version, external_requests=0, widths=[1366, 768, 375, 320],
                    themes=["light", "dark"], public_examples=1, private_cases=1,
                    mock_scores=scores, teacher_download_verified=True, public_payload_checked=True,
                    bicycle_scores=bicycle_scores, approval_reset=True,
                    private_sha256=sha256(private).hexdigest(), public_sha256=sha256(public).hexdigest())


def check(archive, instructor, workshop, evidence, image=None, private_fixture=None):
    if not __debug__:
        raise ValueError("Run Python with assertions enabled")
    files = kit.collect(instructor, workshop)
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        raw = archive.read_bytes()
        with ZipFile(BytesIO(raw)) as candidate:
            assert candidate.namelist() == list(files)
            for name, original in files.items():
                data = candidate.read(name)
                assert data == original
                dest = root / name
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(data)
        evidence.mkdir(mode=0o700)
        private, result = browser(root, evidence)
        if image:
            result["server"] = validate(root, private, image)
        if private_fixture:
            if private_fixture.name != kit.SAMPLE or "python-professor-check" not in private_fixture.resolve().parts:
                raise ValueError("Use the private professor fixture directory")
            with private_fixture.open("xb") as stream:
                private_fixture.chmod(0o600)
                stream.write(private)
        result["archive_sha256"] = sha256(raw).hexdigest()
    assert not root.exists()
    (evidence / "authoring.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("archive", "instructor", "workshop", "evidence"):
        cli.add_argument("--" + key, required=True, type=Path)
    cli.add_argument("--image", help="Optional local Docker image by digest for a fresh SQLite draft check")
    cli.add_argument("--private-fixture", type=Path, help="Optional private ZIP for a follow-up TLS trial")
    check(**vars(cli.parse_args()))
