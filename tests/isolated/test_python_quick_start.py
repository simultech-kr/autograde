"""Create the editable starter in one click, then use only its actual student downloads."""
from pathlib import Path
import runpy
import shutil
from zipfile import ZipFile

import pytest

from test_python_lesson_export import PAGE, _stock_lab
from test_python_practice_portal import _check_package, _share
from test_python_table_authoring import EVALUATION, HINT
from test_python_teacher_browser import PARTIAL, SOLUTION, STARTER, check_student_practice, validate_and_publish


ROOT = Path(__file__).resolve().parents[2]


def _new_draft(page, root, course, admin):
    from playwright.sync_api import expect

    assert page.goto(root + "/assignments/new").ok
    card = page.locator("[data-python-quick-start]")
    expect(card.locator('[name="preset"]')).to_have_value("python-addition")
    for width, scheme in ((320, "dark"), (1280, "light")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    posts = []

    def record(request):
        if request.method == "POST":
            posts.append(request.url)

    page.on("request", record)
    card.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("1")
    page.remove_listener("request", record)
    assert posts == [root + "/drafts"]
    draft, = admin.list_drafts(course)
    assert draft["visibility"] == "draft" and draft["mode"] == "direct"
    assert not draft["published_assignment_id"] and not draft["latest_check"]
    assert (draft["negative_score"], draft["max_score"]) == (60, 100)
    public, private = draft["tests"]
    assert public["public"] and public["practice"] and public["weight"] == 60
    assert not private["public"] and not private.get("practice") and private["weight"] == 40
    assert private["hint"] == HINT and private["evaluation"] == EVALUATION
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    expect(page.locator("#draft-problem [name=description]")).to_be_editable()
    expect(page.locator("#negative_score")).to_be_editable()
    return draft


def _login(student, url, pin):
    assert student.goto(url).ok
    student.locator("input[name=student_key]").fill("990003")
    student.locator("input[name=password]").fill(pin)
    student.locator("form:has(input[name=student_key]) button").first.click()


def _deliver(teacher, student, detail, portal_link, pin, lesson, stock, path):
    from playwright.sync_api import expect

    assert teacher.goto(detail).ok
    with teacher.expect_download() as saved:
        teacher.get_by_test_id("practice-download").click()
    public_html = _check_package(saved.value, stock, lesson)
    assert teacher.locator("[data-handoff-url]").input_value() == portal_link
    _login(student, portal_link, pin)
    student.locator("[data-privacy-later]").click()
    assert student.url == portal_link
    response = student.reload()
    assert response.ok and response.url == portal_link and response.request.method == "GET"
    if student.locator("[data-privacy-later]").is_visible():
        student.locator("[data-privacy-later]").click()
    claim = student.locator('form[action$="/claims"] button')
    get = student.locator('form[action$="/practice.zip"] button')
    expect(claim).to_be_visible()
    expect(get).to_have_count(0)

    def change_sharing(enabled):
        _share(teacher, enabled)
        # Refresh the assignment without resending the login POST or losing its target.
        with student.expect_response(portal_link) as sent:
            student.get_by_test_id("assignment-refresh").click()
        assert sent.value.ok and sent.value.request.method == "GET"
        assert student.url == portal_link
        expect(get).to_have_count(int(enabled))
        expect(claim).to_be_visible()

    change_sharing(True)
    with student.expect_download() as event:
        get.click()
    html = _check_package(event.value, stock, lesson)
    assert html == public_html
    path.write_bytes(html)
    change_sharing(False)
    claim.click()
    return student.locator("#claim-code code").inner_text()


def _offline_attempts(browser, path):
    from playwright.sync_api import expect

    exports = []
    with browser.new_context(offline=True, locale="ko-KR", service_workers="block") as context:
        page = context.new_page()
        page.goto(path.resolve().as_uri())
        expect(page.locator("#source")).to_have_value(STARTER)
        expect(page.locator("#cases button")).to_have_count(1)
        for source in (PARTIAL, SOLUTION):
            page.locator("#source").fill(source)
            expect(page.locator("#count")).to_be_empty()
            page.locator("#run").click()
            # The hidden case is intentionally absent: both programs pass the public example.
            expect(page.locator("#count")).to_have_text("1 / 1 통과", timeout=20_000)
            page.locator("#export").click()
            with page.expect_download() as saved:
                page.locator("#modal .solid").click()
            assert saved.value.suggested_filename == "main.py"
            exports.append(saved.value.path().read_bytes())
            assert exports[-1] == source.encode()
    return exports


def _reimport(teacher, root, detail, original, readme, course, admin):
    from playwright.sync_api import expect

    assert teacher.goto(detail + "/downloads").ok
    with teacher.expect_download() as delivery:
        teacher.locator('a[href$="/downloads/delivery.zip"]').click()
    with ZipFile(delivery.value.path()) as files:
        assert sorted(files.namelist()) == ["README.md", "main.py"]
        assert files.read("README.md").decode() == readme
        assert files.read("main.py").decode() == STARTER
    with teacher.expect_download() as saved:
        teacher.locator('a[href$="/downloads/all.zip"]').click()
    assert teacher.goto(root + "/assignments/new").ok
    teacher.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
    form = teacher.locator('form[action$="/assignments/import"]')
    form.locator('[name=file]').set_input_files(dict(
        name="등록 자료 전체.zip", mimeType="application/zip", buffer=saved.value.path().read_bytes()))
    form.locator("[name=no_deadline]").check()
    form.locator("[data-import-preview]").click()
    expect(form.locator("[data-import-summary]")).to_be_visible()
    form.get_by_role("button", name="비공개 초안으로 가져오기").click()
    expect(teacher.locator("[data-draft-revision]")).to_have_text("1")
    copy = admin.get_draft(course, teacher.url.partition("?")[0].rsplit("/", 1)[1])
    assert copy["draft_id"] != original["draft_id"] and copy["visibility"] == "draft"
    assert not copy["latest_check"] and not copy["can_publish"] and not copy["published_assignment_id"]
    for field in ("title", "description", "negative_score", "tests", "max_score"):
        assert copy[field] == original[field]


def test_python_quick_start_end_to_end(request, isolated_image, isolated_runtime, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select local Chrome with --python-editor-browser chrome")
    from playwright.sync_api import expect, sync_playwright

    stock = _stock_lab(tmp_path)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, password, pins, admin, bundles = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        installed = admin.paths.root / "python-lab" / PAGE
        installed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stock, installed)
        with pw.chromium.launch(channel=channel) as browser:
            teacher = browser.new_page(locale="ko-KR", service_workers="block", http_credentials=dict(
                origin=origin, username="instructor", password=password))
            student = browser.new_page(locale="ko-KR", service_workers="block")
            errors = []
            for page in (teacher, student):
                page.set_default_timeout(10_000)
                page.context.on("weberror", lambda _: errors.append("script error"))
                page.context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/")
                                   else r.abort())
            draft = _new_draft(teacher, root, course, admin)
            assignment = validate_and_publish(teacher, teacher.url, course, draft["draft_id"], admin)
            detail = root + "/assignments/" + assignment
            link = origin + f"/app/student?course_key={course}&assignment={assignment}"
            lesson = dict(id="assigned", topic="수업 과제", title=draft["title"], task=draft["description"],
                          starter=STARTER, cases=[dict(name="기본 덧셈", input="2 3\n", output="5\n")])
            code = _deliver(teacher, student, detail, link, pins["990003"], lesson, stock, tmp_path / PAGE)
            client = demo["redeem"](api, code, assignment, starter_source=STARTER.encode())
            try:
                readme = check_student_practice(client, assignment)
                partial, correct = _offline_attempts(browser, tmp_path / PAGE)
                first, result = demo["submit"](client, assignment, bundles, partial)
                assert result["score"] == 60 and HINT in result["rubric"]["case_2"]["hint"]
                assert EVALUATION in result["rubric"]["case_2"]["feedback"]
                assert "-10 1" not in str(result) and "부호 확인" not in str(result)
                last, result = demo["submit"](client, assignment, bundles, correct)
                assert last != first and result["score"] == 100 and result["previous_best"]["score"] == 60
                _reimport(teacher, root, detail, draft, readme, course, admin)
                assert check_student_practice(client, assignment) == readme
                # Issuing a code consumes the course grant, but the shared member session
                # lets the student open scores from the handoff screen without retyping a PIN.
                scores = f"{origin}/courses/{course}/results"
                member_menu = student.get_by_role("navigation", name="학생 메뉴")
                expect(member_menu.get_by_role("link")).to_have_text(["내 수업", "수강 선택", "내 계정", "정보 활용 설정"])
                student.get_by_role("navigation", name="수업 메뉴").get_by_role("link", name="내 점수").click()
                expect(student).to_have_url(scores)
                expect(student.locator("input[name=student_key]")).to_have_count(0)
                current = student.locator("#current-" + last)
                expect(current.locator("h3")).to_have_text(draft["title"])
                expect(current.locator(".portal-score")).to_have_text("100 / 100점")
                prior = current.locator("div").filter(has_text="이전 제출 중 최고점").locator("dd")
                expect(prior).to_have_text("60 / 100점")
                expect(student.locator("#history-" + first + " .portal-score")).to_have_text("60 / 100점")
                current.screenshot(path=tmp_path / "student-latest-and-previous.png")
                # A student who explicitly signs out must authenticate on a shared seat.
                student.locator('form[action="/student/logout"] button').click()
                expect(student).to_have_url(origin + "/student")
                _login(student, scores, pins["990003"])
                expect(current.locator(".portal-score")).to_have_text("100 / 100점")
                expect(prior).to_have_text("60 / 100점")
                assert not errors
            finally:
                client.request("/v1/sessions/current", method="DELETE", expected=(204,))
