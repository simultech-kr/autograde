"""Interrupt instructor ZIP imports on either side of a real loopback HTTP commit."""
from base64 import b64encode
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import runpy
from zipfile import ZipFile

import pytest

from autograde.assignment_admin import RunnerImageAvailabilityChecker
from autograde.course_admin import CourseAdminService
from autograde.instructor_assignment_downloads import InstructorAssignmentDownloads


def _archives(admin):
    """Export two synthetic exercises from a different course, using the same filename."""
    courses = CourseAdminService(admin.state)
    source = courses.create_course(code="py102", name="이전 수업", year=2025, semester="2")["course_key"]
    courses.set_status(source, "active")
    downloads = InstructorAssignmentDownloads(admin)
    for preset in ("python-addition", "python-bicycle"):
        draft = admin.create_python_workshop(source, creation_key="source-" + preset, preset=preset)
        archive = downloads.download(source, "all", draft_id=draft["draft_id"])
        yield draft["title"], dict(name="교수자 자료.zip", mimeType="application/zip", buffer=archive["path"].read_bytes())


@contextmanager
def _instructor(request, monkeypatch):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import expect, sync_playwright

    # Authoring and importing never run code. Only the startup OCI probe is simulated.
    monkeypatch.setattr(RunnerImageAvailabilityChecker, "check", lambda self, image: None)
    image = "registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64
    demo = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/demo_python_class.py"))
    with demo["classroom"](image) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        origin = web.public_base_url
        auth = "Basic " + b64encode(("instructor:" + teacher).encode()).decode()
        browser = pw.chromium.launch(channel=channel, headless=True)
        context = browser.new_context(locale="ko-KR", timezone_id="America/Los_Angeles",
                                      viewport={"width": 375, "height": 850}, service_workers="block")
        page = context.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        context.route("**/*", lambda route: route.continue_(headers={**route.request.headers, "Authorization": auth})
                      if route.request.url.startswith(origin + "/") else route.abort())
        yield page, origin + f"/courses/{course}/instructor", course, admin, auth, expect
        assert not errors and page.evaluate("!localStorage.length && !sessionStorage.length")
        browser.close()


def test_assignment_file_guidance_prevents_wrong_upload_and_stale_review(request, monkeypatch):
    with _instructor(request, monkeypatch) as (page, root, course, admin, _, expect):
        target = root + "/assignments/import"
        assert page.goto(target).ok
        form = page.locator('form[action$="/assignments/import"]')
        get = form.locator
        archive, review = get("[name=file]"), get("[data-import-preview]")
        summary, status = get("[data-import-summary]"), get("[data-import-status]")
        save = form.get_by_role("button", name="비공개 초안으로 가져오기")
        first, second = _archives(admin)
        posts = []
        page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        get("[name=no_deadline]").check()
        get(".import-guide summary").click()
        expect(get(".import-guide")).to_contain_text("Autograde-Instructor-Python.zip")
        page.set_viewport_size({"width": 320, "height": 900})
        page.emulate_media(color_scheme="dark")
        for kind, instruction in [
            ("Feedback.html", "professor/Autograde-Instructor-Python.zip"),
            ("START.html", "instructor-only"), ("00-START-HERE.txt", "MAKE-LESSON.html"),
            ("Autograde-Python-Lab.html", "학생용 연습 ZIP"), ("0/problem.json", "학기 ZIP"),
            ("tests.json", "일부 파일"),
        ]:
            blob = BytesIO()
            with ZipFile(blob, "w") as z:
                z.writestr(kind, "hidden-test-content")
            archive.set_input_files(dict(first[1], buffer=blob.getvalue()))
            expect(save).to_be_disabled()
            review.click()
            expect(status).to_contain_text(instruction)
            expect(status).to_contain_text("전송하지 않았습니다")
            assert "hidden-test-content" not in page.content()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert posts == []
        for index, (title, data) in enumerate((first, second)):
            archive.set_input_files(data)
            expect(summary).to_be_hidden()
            expect(save).to_be_disabled()
            expect(get("[name=review_sha256]")).to_have_count(0)
            form.evaluate("form => form.requestSubmit()")
            assert posts == [target] * index
            review.click()
            expect(summary).to_contain_text(title)
            expect(save).to_be_enabled()
            expect(get("[name=review_sha256]")).to_have_value(sha256(data["buffer"]).hexdigest())
            assert posts == [target] * (index + 1)
            assert not admin.list_drafts(course)
        save.click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        draft, = admin.list_drafts(course)
        assert draft["title"] == second[0] and draft["visibility"] == "draft"
        assert posts == [target] * 3


def test_oversized_visit_bundle_keeps_limit_and_cannot_replace_a_new_selection(request, monkeypatch):
    with _instructor(request, monkeypatch) as (page, root, course, admin, _, expect):
        # A low limit exercises both branches without allocating a 25 MiB filler.
        monkeypatch.setattr("autograde.assignment_admin.MAX_ASSIGNMENT_ARCHIVE_BYTES", 64 * 1024)
        target = root + "/assignments/import"
        assert page.goto(target).ok
        form = page.locator('form[action$="/assignments/import"]')
        picker = form.locator("#assignment-archive")
        preview = form.locator("[data-import-preview]")
        status = form.locator("[data-import-status]")
        save = form.get_by_role("button", name="비공개 초안으로 가져오기")
        title, valid = next(_archives(admin))
        raw = BytesIO()
        with ZipFile(raw, "w") as z:
            z.writestr("Feedback.html", b"." * (64 * 1024))
        wrong = dict(valid, buffer=raw.getvalue())
        posts = []
        page.on("request", lambda req: posts.append(req.url) if req.method == "POST" else None)
        form.locator("[name=no_deadline]").check()
        picker.set_input_files(wrong)
        expect(status).to_contain_text("professor/Autograde-Instructor-Python.zip")
        expect(status).to_contain_text("전송하지 않았습니다")
        expect(preview).to_be_disabled()
        expect(save).to_be_disabled()
        assert not picker.evaluate("el => el.checkValidity()")
        picker.set_input_files(dict(wrong, buffer=b"!" * (64 * 1024 + 1)))
        expect(status).to_have_text("")
        expect(preview).to_be_disabled()
        # Hold a local header read until a different ZIP has a valid preview.
        page.evaluate("""() => {
          const read = Blob.prototype.arrayBuffer;
          Blob.prototype.arrayBuffer = function() {
            if (this.size !== 126) return read.call(this);
            Blob.prototype.arrayBuffer = read;
            return new Promise(done => {
              window.finishHeader = async () => {
                done(await read.call(this));
                await new Promise(resolve => setTimeout(resolve, 0));
              };
            });
          };
        }""")
        picker.set_input_files(wrong)
        page.wait_for_function("typeof window.finishHeader === 'function'")
        assert not posts
        picker.set_input_files(valid)
        preview.click()
        expect(form.locator("[data-import-summary]")).to_contain_text(title)
        page.evaluate("window.finishHeader()")
        expect(status).to_contain_text("ZIP 확인 완료")
        expect(save).to_be_enabled()
        assert posts == [target] and not admin.list_drafts(course)


def test_mixed_scope_import_can_be_repaired_without_disclosing_private_values(request, monkeypatch):
    with _instructor(request, monkeypatch) as (page, root, course, admin, auth, expect):
        source = admin.create_python_workshop(course, creation_key="archive-for-repair", preset="python-addition")
        tests = [dict(case, input="41\n", output="private-sentinel\n") for case in source["tests"]]
        admin.update_draft(course, source["draft_id"], source["revision"], tests=tests)
        archive = InstructorAssignmentDownloads(admin).download(course, "all", draft_id=source["draft_id"])
        assert page.goto(root + "/assignments/import").ok
        form = page.locator('form[action$="/assignments/import"]')
        form.locator("[name=file]").set_input_files(
            dict(name="자료.zip", mimeType="application/zip", buffer=archive["path"].read_bytes()))
        form.locator("[name=no_deadline]").check()
        form.locator("[data-import-preview]").click()
        summary = form.locator("[data-import-summary]")
        expect(summary).to_contain_text("검증 전 수정 필요")
        expect(summary).to_contain_text("공개와 비공개")
        expect(summary).not_to_contain_text("private-sentinel")
        expect(form.locator("[data-import-status]")).to_contain_text("테스트·배점을 수정")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        form.get_by_role("button", name="비공개 초안으로 가져오기").click()
        check = page.locator('form[action$="/checks"] button[type=submit]')
        expect(check).to_be_disabled()
        edit = page.get_by_text("테스트·배점 직접 편집", exact=True)
        edit.click()
        tests = page.locator("[data-form-kind=tests]")
        duplicates = tests.locator("[data-case-repeat]")
        expect(duplicates).to_contain_text("공개와 비공개")
        duplicates.get_by_role("link", name="케이스 2").click()
        tests.locator('[name="test_1_public"]').check()
        expect(duplicates).to_contain_text("연습 예제 제공 여부")
        tests.locator('[name="test_1_public"]').uncheck()
        tests.locator("#test_1_input").fill("42\n")
        expect(duplicates).to_be_hidden()
        tests.locator("button[type=submit]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("2")
        expect(check).to_be_enabled()


@pytest.mark.parametrize(("failure", "no_deadline"), [
    ("lost-response", False), ("not-sent", False), ("replace-after-loss", False),
    ("proxy-413", False), ("wrong-receipt", False),
    pytest.param("not-sent", True, id="retry-reviewed-no-deadline-all-filters"),
])
def test_instructor_zip_import_recovery(request, monkeypatch, failure, no_deadline):
    with _instructor(request, monkeypatch) as (page, root, course, admin, auth, expect):
        (title, first), (other_title, replacement) = _archives(admin)
        target = root + "/assignments/import"
        filters = "?q=practice&visibility=draft&page=2"
        posts, reads = [], []

        def interrupt(route):
            req = route.request
            if req.method == "POST":
                posts.append(req.url)
                # The first POST is the read-only review. Interrupt the first save only.
                if len(posts) == 2 and req.url == target:
                    if failure == "proxy-413":
                        return route.fulfill(status=413, content_type="text/html", body="Request Entity Too Large")
                    if failure == "not-sent":
                        return route.abort("failed")
                    saved = route.fetch(headers={**req.headers, "Authorization": auth}, max_redirects=0)
                    assert saved.status == 200 and saved.headers["cache-control"] == "no-store"
                    if failure == "wrong-receipt":
                        stale = dict(saved.json(), creation_key="different-creation-key", draft_id="draft_other")
                        return route.fulfill(status=200, json=stale)
                    return route.abort("failed")
            if "/creation-status?" in req.url:
                assert req.method == "GET" and not req.post_data_buffer
                reads.append(req.url)
                if failure == "wrong-receipt" and len(reads) == 1:
                    return route.fulfill(status=503, body="unavailable")
            return route.fallback()

        page.route(root + "/**", interrupt)
        assert page.goto(target + filters).ok
        form = page.locator('form[action$="/assignments/import"]')
        archive = form.locator("[name=file]")
        due = form.locator("[name=due_at]")
        none = form.locator("[name=no_deadline]")
        key = form.locator("[name=creation_key]").input_value()
        status = form.locator("[data-import-status]")
        preview = form.locator("[data-import-preview]")
        digest = form.locator("[name=review_sha256]")
        save = form.get_by_role("button", name="비공개 초안으로 가져오기")
        recover = form.locator("[data-import-recover]")
        opened = form.locator("[data-import-open]")
        archive.set_input_files(first)
        if no_deadline:
            # The browser sends the empty due_at as well as the checked no_deadline.
            none.check()
        else:
            due.fill("2099-12-20T13:50")
        preview.click()
        expect(digest).to_have_value(sha256(first["buffer"]).hexdigest())
        expect(form.locator("[data-import-summary]")).to_contain_text(title)
        assert not admin.list_drafts(course)
        save.click()
        if failure == "proxy-413":
            expect(status).to_contain_text("413")
            expect(recover).to_be_hidden()
        else:
            expect(recover).to_be_visible()
            expect(status).to_contain_text("저장 여부 확인")
            expect(save).to_be_disabled()
            expect(preview).to_be_disabled()
        expect(opened).to_be_hidden()
        expect(digest).to_have_value(sha256(first["buffer"]).hexdigest())
        expect(due).to_have_value("" if no_deadline else "2099-12-20T13:50")
        expect(none).to_be_checked(checked=no_deadline)
        assert archive.evaluate("el => el.files[0].size") == len(first["buffer"])
        assert page.url == target + filters and posts == [target] * 2 and not reads
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        if failure in {"replace-after-loss", "proxy-413"}:
            archive.set_input_files(replacement)
            expect(digest).to_have_count(0)
            expect(form.locator("[data-import-summary]")).to_be_hidden()
            expect(opened).to_be_hidden()
        if failure != "proxy-413":
            if failure == "wrong-receipt":
                recover.click()
                expect(status).to_contain_text("503")
                expect(opened).to_be_hidden()
                expect(save).to_be_disabled()
            recover.click()
            expect(recover).to_be_hidden()
            attempts = 2 if failure == "wrong-receipt" else 1
            assert reads == [root + "/drafts/creation-status?creation_key=" + key] * attempts
            assert posts == [target] * 2 and page.url == target + filters
        if failure not in {"not-sent", "proxy-413"}:
            expect(save).to_be_disabled()
            expect(opened).to_be_visible()
            expect(status).to_contain_text("이전 요청")
            if failure == "replace-after-loss":
                expect(status).to_contain_text("추가로 저장되지 않았습니다")
                assert archive.evaluate("el => el.files[0].size") == len(replacement["buffer"])
            elif failure == "wrong-receipt":
                # An edit made after recovery also belongs to the current tab only.
                due.fill("2099-12-21T09:30")
                expect(status).to_contain_text("추가로 저장되지 않았습니다")
            with page.context.expect_page() as tab:
                opened.click()
            stored = tab.value
            assert stored.evaluate("window.opener === null")
            assert page.url == target + filters and posts == [target] * 2
        else:
            assert not admin.list_drafts(course)
            expect(opened).to_be_hidden()
            if failure == "proxy-413":
                title = other_title
                preview.click()
                expect(digest).to_have_value(sha256(replacement["buffer"]).hexdigest())
            else:
                expect(status).to_contain_text("저장 기록이 없습니다")
                expect(digest).to_have_value(sha256(first["buffer"]).hexdigest())
            expect(due).to_have_value("" if no_deadline else "2099-12-20T13:50")
            expect(none).to_be_checked(checked=no_deadline)
            with page.expect_response(target) as sent:
                save.click()
            assert sent.value.status == 200
            stored = page
            assert posts == [target] * (4 if failure == "proxy-413" else 3)

        expect(stored.locator("[data-draft-revision]")).to_have_text("1")
        draft, = admin.list_drafts(course)
        assert stored.url == root + "/drafts/" + draft["draft_id"] + filters
        assert admin.created_draft_id(course, key) == draft["draft_id"]
        assert draft["title"] == title
        if no_deadline:
            assert draft["due_at"] is None
        else:
            assert draft["due_at"].startswith("2099-12-20T04:50")
        assert not draft["can_publish"] and not draft["published_assignment_id"] and not draft["latest_check"]


def test_zip_conflict_explains_capacity_without_echoing_unrelated_errors(request, monkeypatch):
    with _instructor(request, monkeypatch) as (page, root, course, admin, _, expect):
        title, archive = next(_archives(admin))
        target = root + "/assignments/import"
        assert page.goto(target).ok
        form = page.locator('form[action$="/assignments/import"]')
        form.locator("[name=file]").set_input_files(archive)
        form.locator("[name=no_deadline]").check()
        key = form.locator("[name=creation_key]").input_value()
        save = form.locator("button[type=submit]")
        status = form.locator("[data-import-status]")
        recover = form.locator("[data-import-recover]")

        # Fill the active course after the form opens, as another instructor could.
        form.locator("[data-import-preview]").click()
        expect(form.locator("[data-import-summary]")).to_contain_text(title)
        for index in range(100):
            draft = admin.create_draft(course, title=f"기존 과제 {index}")
        save.click()
        expect(status).to_contain_text("저장 가능한 초안 한도")
        expect(status).to_contain_text("409")
        expect(save).to_be_disabled()
        recover.click()
        expect(status).to_contain_text("저장 기록이 없습니다")
        admin.delete_draft(course, draft["draft_id"], draft["revision"])

        error = dict(code="draft_conflict", message="unrelated details")
        for response in (
            dict(content_type="text/html", body="unrelated details"),
            dict(json=dict(ok=False, error=dict(error, code="draft_input"))),
            dict(json=dict(ok=True, error=error)),
            dict(json=dict(ok=False, error=dict(error, message=["unrelated details"]))),
        ):
            page.route(target, lambda route: route.fulfill(status=409, **response), times=1)
            save.click()
            expect(status).to_contain_text("409")
            expect(status).not_to_contain_text("unrelated details")
            expect(save).to_be_disabled()
            recover.click()
            expect(status).to_contain_text("저장 기록이 없습니다")
            assert admin.created_draft_id(course, key) is None
        save.click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        imported = admin.get_draft(course, admin.created_draft_id(course, key))
        assert imported["title"] == title and imported["due_at"] is None
