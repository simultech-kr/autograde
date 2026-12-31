"""Fresh installation only. Use a reviewed, generated Python lesson over loopback HTTPS."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest

import test_faculty_portal_rehearsal as faculty
import test_institution_table_browser as classroom
import test_python_institution_install as installation
from python_web_classroom import _grant_browser, _seat_login
from test_python_lesson_export import PAGE, _expected_course_shell, _unpack_page

SEAT = "992005"
STUDIO_SIZES = {18_495_891, 18_498_224, 18_507_640, 18_507_868}
# Only this exact synthetic artifact, including its three Python programs,
# may be approved for execution by the installed grading worker.
PRIVATE_ZIP = "7579278a36842ea40aedae89e73289e5810011271616f4d12c98fb2e6374af90"


def _author(raw, work):
    from playwright.sync_api import sync_playwright
    from autograde import python_faculty
    from check_studio_bulk import CASES, _export, _rehearse_batch

    assert len(raw) in STUDIO_SIZES and sha256(raw).hexdigest() == faculty.STUDIO_PINS[len(raw)]
    target = work / "MAKE-LESSON.html"
    target.write_bytes(raw)
    lesson = next(item for item in python_faculty._examples() if item["key"] == "bicycle")
    lesson["task"] = lesson["task"].rsplit("\n\n", 1)[0] + "\n\n총점은 120점입니다."
    lesson["tests"].extend(CASES)
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(locale="ko-KR", offline=True, service_workers="block") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        editor = ctx.new_page()
        assert not ctx.cookies()
        editor.goto(target.as_uri())
        _rehearse_batch(editor, lesson)
        private, public = _export(editor, lesson)
        assert sha256(private).hexdigest() == PRIVATE_ZIP
        assert faculty._student(public, lesson, runtime, ctx.new_page(), work / PAGE) == 3
        assert not errors and not ctx.cookies()
    with ZipFile(BytesIO(private)) as archive:
        document = json.loads(archive.read("document.json"))
    assert document["tests"] == lesson["tests"]
    print("PASS · installed editor, offline 120/0/0, public ZIP 3/3, exact private ZIP", flush=True)
    return private, document, (work / PAGE).read_bytes()


@dataclass(frozen=True)
class Lesson:
    digest: str
    total: int
    partial: int
    tests: int
    public: int


BICYCLE = Lesson(PRIVATE_ZIP, total=120, partial=0, tests=7, public=3)


def _publish(page, admin, course, base, content, document, screens, *, lesson=BICYCLE):
    from playwright.sync_api import expect

    assert sha256(content).hexdigest() == lesson.digest
    assert len(document["tests"]) == lesson.tests
    assert sum(test["weight"] for test in document["tests"]) == lesson.total
    assert document["negative_score"] == lesson.partial
    assert page.goto(base + "/assignments/import").ok
    form = page.locator('form[action$="/assignments/import"]')
    from datetime import datetime, timedelta, timezone
    tomorrow = datetime.now(timezone(timedelta(hours=9))) + timedelta(days=1)
    form.locator("[name=due_at]").fill(tomorrow.strftime("%Y-%m-%dT13:50"))
    form.locator("[name=file]").set_input_files(dict(name="Autograde-Instructor-Python.zip",
                                                       mimeType="application/zip", buffer=content))
    form.get_by_role("button", name="저장 전 확인").click()
    summary = form.locator("[data-import-summary]")
    for part in (document["title"], f"채점 테스트 {lesson.tests}개",
                 f"공개 {lesson.public}개 · 비공개 {lesson.tests - lesson.public}개", f"공개 예제 {lesson.public}개",
                 f"{lesson.total}점 만점 · 오답 기대 {lesson.partial}점"):
        expect(summary).to_contain_text(part)
    expect(form.locator("[name=review_sha256]")).to_have_value(lesson.digest)
    assert not admin.list_drafts(course)
    summary.screenshot(path=screens / "review.png")
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    key = urlsplit(page.url).path.rsplit("/", 1)[1]
    draft = admin.get_draft(course, key)
    assert draft["visibility"] == "draft" and draft["published_assignment_id"] is None
    assert draft["tests"] == document["tests"] and draft["description"] == document["description"]
    assert not draft["latest_check"] and not draft["can_publish"]
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    preview = page.locator("[data-student-preview-link]")
    expect(preview).to_be_visible(timeout=130_000)
    with page.context.expect_page() as opened:
        preview.click()
    student = opened.value
    expect(student.locator("[data-browser-readiness]")).to_contain_text("브라우저 실습 사전 점검 3/3")
    expect(student.locator("[data-preview-before]")).to_contain_text(f"제출 전 연습 예제 {lesson.public}개")
    result = student.locator("[data-preview-result]")
    expect(result).to_contain_text(f"{lesson.partial} / {lesson.total}점")
    for case in document["tests"][-min(2, lesson.tests - lesson.public):]:
        expect(result).to_contain_text(case["hint"])
        assert case["title"] not in student.content()
    student.close()
    checked = admin.get_draft(course, key)["latest_check"]
    assert checked["status"] == "succeeded"
    assert {row["case"]: row["score"] for row in checked["details"]["cases"] if row["passed"]} == {
        "solution": lesson.total, "negative": lesson.partial}
    publish = page.locator('form[action$="/publish"]')
    publish.locator("[name=confirm]").check()
    publish.locator("button[type=submit]").click()
    expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
    assignment = admin.get_draft(course, key)["published_assignment_id"]
    assert assignment and page.goto(f"{base}/assignments/{assignment}").ok
    print(f"PASS · {lesson.tests}-case review, private draft, Docker {lesson.total}/{lesson.partial}, "
          "preview and publication", flush=True)
    return assignment


def _practice_zip(raw, editor_html, *, root, lesson=BICYCLE):
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.namelist() == [PAGE]
        page = archive.read(PAGE)
    shell, lessons = _unpack_page(page)
    assert shell == _expected_course_shell((root / "source/src/autograde/python_lab_browser.py").read_bytes())
    assert lessons == _unpack_page(editor_html)[1]
    assert len(lessons) == 1 and len(lessons[0]["cases"]) == lesson.public


def _recover(page, url, source, *, before_admission):
    """Exercise the installed browser against real HTTPS admissions and receipt lookups."""
    from playwright.sync_api import expect

    get = page.get_by_test_id
    posts = []

    def intercept(route):
        posts.append(route.request.post_data)
        if before_admission and len(posts) == 1:
            route.abort("connectionreset")
        else:
            route.continue_()

    page.route(url, intercept)
    try:
        if before_admission:
            get("web-submission-send").click()
        else:
            # Keep Chrome's pinned certificate and original request. Lose only
            # the real 202 at the fetch boundary, without mocking the server.
            # Drain the response in Chrome. Asking Playwright for a discarded
            # response's JSON can wait forever after the application loses it.
            page.evaluate("""url => {
                const original = window.fetch;
                window.fetch = async (...args) => {
                    const response = await original(...args);
                    if (response.url === url && response.status === 202) {
                        window.fetch = original;
                        const {submission_id, replayed} = (await response.json()).result;
                        window.__receiptForTest = {submission_id, replayed};
                        throw new TypeError("Test: interrupted after admission");
                    }
                    return response;
                };
            }""", url)
            with page.expect_response(url) as first:
                get("web-submission-send").click()
            assert first.value.status == 202
            page.wait_for_function("() => Boolean(window.__receiptForTest?.submission_id)", timeout=15_000)
            original = page.evaluate("""() => {
                const receipt = window.__receiptForTest;
                delete window.__receiptForTest;
                return receipt;
            }""")
            assert original["replayed"] is False
        lookup = get("web-receipt-lookup")
        expect(lookup).to_be_enabled()
        get("web-receipt-issue").get_by_role("link", name="이 과제 제출 기록과 점수 확인").click()
        expect(get("web-submission-preview")).to_have_count(0)
        expect(get("web-receipt-review")).to_have_count(0)
        assert len(posts) == 1
        with page.expect_response(url) as query:
            lookup.click()
        assert len(posts) == 2
        fields = parse_qs(posts[1], keep_blank_values=True)
        assert fields["action"] == ["lookup"] and "source" not in fields
        assert fields["request_id"] == parse_qs(posts[0])["request_id"]
        if before_admission:
            assert query.value.status == 404 and query.value.json()["error"]["code"] == "receipt_not_found"
            get("web-receipt-review").click()
            expect(get("web-submission-preview")).to_have_text(source.decode())
            expect(get("web-submission-confirm")).not_to_be_checked()
            expect(get("web-submission-send")).to_be_disabled()
            get("web-submission-confirm").check()
            with page.expect_response(url) as accepted:
                get("web-submission-send").click()
            assert accepted.value.status == 202 and len(posts) == 3 and posts[0] == posts[2]
            original = accepted.value.json()["result"]
            assert not original["replayed"]
            print("PASS · installed portal · no receipt, scores, exact preview and same-ID retry", flush=True)
        else:
            assert query.value.ok
            replay = query.value.json()["result"]
            assert replay["replayed"] and replay["submission_id"] == original["submission_id"]
            assert len(posts) == 2
            print("PASS · installed portal · lost 202, original receipt restored without resubmission", flush=True)
        expect(get("web-receipt-issue")).to_have_count(0)
        return original
    finally:
        page.unroute(url, intercept)


def _reselect_saved_file(page, path, source):
    """Select the same path twice, changing bytes but not file size or mtime."""
    from playwright.sync_api import expect

    get = page.get_by_test_id
    get("practice-editor-close").click()
    get("web-submission-open").click()
    stale = b"print(0)".ljust(len(source), b" ")
    assert len(stale) == len(source) and stale != source
    for index, content in enumerate((stale, source)):
        path.write_bytes(content)
        os.utime(path, (1_700_000_000, 1_700_000_000))
        with page.expect_file_chooser() as dialog:
            get("web-submission-pick").click()
        dialog.value.set_files(path)
        expect(get("web-submission-preview")).to_have_text(content.decode())
        expect(get("web-submission-confirm")).not_to_be_checked()
        expect(get("web-submission-send")).to_be_disabled()
        if not index:
            get("web-submission-confirm").check()
            expect(get("web-submission-send")).to_be_enabled()
    print("PASS · reselected main.py at the same path and size, stale approval cleared", flush=True)


def _submit(page, endpoint, assignment, source, expected, previous, document, editor_html, capture,
            *, root, lesson=BICYCLE, passed=None):
    from playwright.sync_api import expect

    get = page.get_by_test_id
    with page.expect_response(endpoint + "/practice.zip") as package:
        get("practice-open").click()
    assert package.value.status == 200
    _practice_zip(package.value.body(), editor_html, root=root, lesson=lesson)
    get("practice-editor-code").fill(source.decode())
    get("practice-editor-run").click()
    if passed is None:
        assert lesson == BICYCLE
        passed = 3 if expected == 120 else 2
    expect(get("practice-editor-results")).to_have_text(f"{passed} / {lesson.public} 통과", timeout=30_000)
    expect(get("practice-editor-case")).to_have_count(lesson.public)
    review = os.environ.get("AUTOGRADE_TEST_PUBLIC_OUTPUT") == "1"
    if review:
        import python_practice_review
        python_practice_review.review_feedback(page, capture.parent, passed, lesson.public)
        if lesson.public == 1 and passed == 0:
            python_practice_review.review_newline(page, capture.parent)
            get("practice-editor-code").fill(source.decode())
            expect(get("practice-difference")).to_have_count(0)
            get("practice-editor-run").click()
            expect(get("practice-editor-results")).to_have_text("0 / 1 통과", timeout=30_000)
            expect(get("practice-difference")).to_contain_text("첫 차이 1행 410열")
    if lesson == BICYCLE and previous == 120 and os.environ.get("AUTOGRADE_TEST_FILE_RESELECTION") == "1":
        # Exercise the saved-file path on the lower-scoring resubmission.
        # Both this submission and the previous best are checked in exports.
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix="ag-reselect-") as folder:
            _reselect_saved_file(page, Path(folder) / "main.py", source)
    else:
        get("practice-editor-use").click()
    expect(get("web-submission-preview")).to_have_text(source.decode())
    expect(get("web-submission-send")).to_be_disabled()
    if review:
        python_practice_review.review_confirmation(page, source)
    get("web-submission-confirm").check()
    recovery = lesson == BICYCLE and os.environ.get("AUTOGRADE_TEST_RECEIPT_RECOVERY") == "1"
    if recovery and previous in (None, 60):
        receipt = _recover(page, endpoint + "/submissions", source, before_admission=previous is None)
    else:
        with page.expect_response(endpoint + "/submissions") as accepted:
            get("web-submission-send").click()
        assert accepted.value.status == 202
        receipt = accepted.value.json()["result"]
    sid = receipt["submission_id"]
    assert not receipt["replayed"]
    expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", sid)
    article = page.locator(f'article[data-score-assignment="{assignment}"]')
    scores = article.locator("dd")
    expect(scores.nth(0)).to_have_text(f"{expected} / {lesson.total}점", timeout=75_000)
    expect(scores.nth(1)).to_have_text("—" if previous is None else f"{previous} / {lesson.total}점")
    article.screenshot(path=capture)
    if expected != lesson.total:
        article.get_by_role("button", name=re.compile("^평가 항목")).first.click()
        expect(article.locator("details[data-status]")).to_have_count(lesson.tests + 1)
        for case in document["tests"][-min(2, lesson.tests - lesson.public):]:
            expect(article).to_contain_text(case["hint"])
            assert case["title"] not in article.text_content()
    # Browser fetch inherits the disposable HTTPS origin's pinned certificate.
    # Playwright's separate API client does not use Chromium's SPKI policy.
    overview = page.evaluate("""async url => {
        const response = await fetch(url, {mode:"same-origin", redirect:"error", cache:"no-store"});
        if (!response.ok) throw new Error("Assignment overview HTTP " + response.status);
        return (await response.json()).result.overview;
    }""", endpoint)
    latest, = overview["latest"]
    if recovery:
        assert len(overview["history"]) == {None: 1, 60: 2, 120: 3}[previous]
    assert (latest["submission_id"], latest["score"], latest.get("previous_best_score")) == (sid, expected, previous)
    assert not overview["assignments"][0]["accepted_at"]
    print(f"PASS · browser {passed}/{lesson.public} → official {expected}/{lesson.total} · previous {previous}", flush=True)
    return (sid, expected, latest["code_version"]), source


def _classroom(demo, teacher, *, seat=SEAT, section="05"):
    csrf = demo["field"](teacher.request("/instructor/admin"), "csrf")
    base = teacher.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py1" + section, name="Python 비공개 테스트", year="2026", semester="2",
        section=section, description="합성 수업"))
    course = base.split("/")[2]
    installation._start_course(teacher, base, csrf)
    pin = installation.enroll_one(demo, teacher, course, seat)
    settings = base + "/settings"
    form = installation._results_form(teacher.request(settings), settings, demo["field"])
    assert form["action"] == "enable"
    teacher.request(settings + "/results-screen", expected=(303,), form=form)

    return course, base, pin


def _exercise(demo, teacher, root, web, admin, folder, screens):
    from playwright.sync_api import expect

    course, base, pin = _classroom(demo, teacher)
    editor, studio = faculty._installed_editor(teacher, root, web, base, folder, has_studio=True)
    faculty._reviewed_editor(editor)
    content, document, editor_html = _author(studio, folder)
    origin = web.public_base_url
    with classroom._teacher_page(teacher, root, web, base) as owner:
        assignment = _publish(owner, admin, course, origin + base, content, document, screens)
        _grant_browser(owner, folder)
        url = owner.locator("[data-handoff-url]").input_value()
        assert url == f"{origin}/app/student?course_key={course}&assignment={assignment}"
        endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}"
        code = root / "source/src/autograde/workshops/python_bicycle/instructor"
        partial, correct = ((code / name).read_bytes() for name in ("partial.py", "solution.py"))
        attempts = []
        errors = []
        with owner.context.browser.new_context(locale="ko-KR", service_workers="block") as ctx:
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            ctx.on("weberror", lambda _: errors.append("student script"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            seat = ctx.new_page()
            assert not ctx.cookies() and seat.goto(url).ok
            _seat_login(seat, SEAT, pin)
            for payload, grade, previous in ((partial, 60, None), (correct, 120, 60),
                                             (partial + b"\n# independent revision\n", 60, 120)):
                if attempts:
                    link = "복습하러 가기" if previous == 120 else "과제로 돌아가기"
                    seat.locator(f'article[data-score-assignment="{assignment}"]').get_by_text(
                        link, exact=True).click()
                capture = screens / f"result-{len(attempts) + 1}.png"
                attempts.append(_submit(seat, endpoint, assignment, payload, grade, previous, document, editor_html,
                                        capture, root=root))
            assert len({record[0] for record, _ in attempts}) == 3
            assert len({record[2] for record, _ in attempts}) == 3
            assert not errors
        owner.bring_to_front()
        assert owner.goto(f"{origin}/app?course_key={course}&assignment_id={assignment}").ok
        row = owner.get_by_test_id("result-row").filter(has_text=SEAT)
        expect(row.get_by_test_id("current-score")).to_contain_text("60 / 120점")
        expect(row.get_by_test_id("previous-best")).to_contain_text("120 / 120점")
        row.locator("xpath=ancestor::table").screenshot(path=screens / "teacher.png")
    for policy, attempt in (("latest", attempts[-1]), ("best", attempts[1])):
        installation._check_grade_files(teacher, course, policy, *attempt, student_key=SEAT, checker=True)
    print("PASS · HTTPS dashboard, previous best 120, latest 60, semester CSV and exact sources", flush=True)


def _fresh_class(request, isolated_image, monkeypatch, tmp_path, run_lesson):
    option = request.config.getoption
    if not option("--rehearse-institution-install") or option("--python-editor-browser") != "chrome":
        pytest.skip("Requires an explicit disposable installation rehearsal and Chrome")
    if not option("--candidate-archive") or not option("--candidate-sha256"):
        pytest.skip("Provide the trusted installer and its independent SHA-256")
    if any(option(key) for key in ("--upgrade-from-archive", "--upgrade-from-sha256",
                                   "--institution-class-size", "--institution-web-class-size")):
        pytest.skip("Requires a fresh installation separate from rollback and timed classes")
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    from tempfile import TemporaryDirectory

    original = installation._check_precheck_lesson
    completed = []

    def exercise(demo, teacher, root, web, api, admin, phase, saved):
        original(demo, teacher, root, web, api, admin, phase, saved)
        assert phase == "fresh" and not completed
        # Only the scoped panels from this synthetic class are retained for visual review.
        screens = tmp_path / "panels"
        screens.mkdir(mode=0o700)
        run_lesson(demo, teacher, root, web, admin, work, screens)
        print(f"Generated demonstration panels in {screens}", flush=True)
        completed.append(phase)

    monkeypatch.setattr(installation, "_check_precheck_lesson", exercise)
    with TemporaryDirectory(prefix="ag-bulk-class-") as scratch:
        work = Path(scratch).resolve()
        installation.test_python_institution_from_clean_archive(request, isolated_image, work)
        assert completed == ["fresh"], "The installer did not run the classroom exercise"
    assert not work.exists()



def test_institution_bulk_class(request, isolated_image, monkeypatch, tmp_path):
    _fresh_class(request, isolated_image, monkeypatch, tmp_path, _exercise)
