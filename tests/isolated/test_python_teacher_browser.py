"""Real ephemeral portal, actual browser, no canned assignment and no host grading."""
import base64
import io
import os
from pathlib import Path
import re
import runpy
import tarfile
import time
import zipfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
STARTER = "# 계산식을 완성하세요.\nx, y = map(int, input().split())\n"
SOLUTION = "x, y = map(int, input().split())\nprint(x + y)\n"
PARTIAL = "x, y = map(int, input().split())\nprint(abs(x + y))\n"


def check_student_practice(client, assignment):
    item, = client.request("/v1/accepted-assignments")["assignments"]
    assert item["assignment_id"] == assignment
    assert item["practice_examples"] == [{"title": "기본 덧셈", "input": "2 3\n", "output": "5\n"}]
    starter = client.request(f"/v1/assignments/{assignment}/starter")
    with tarfile.open(fileobj=io.BytesIO(starter), mode="r:gz") as package:
        readme = package.extractfile("README.md").read().decode()
    assert "제출 전 연습 예제" in readme and "기본 덧셈" in readme and "2 3\n" in readme
    for private in ("-10 1", "부호 확인", "합이 음수인 경우", "print(abs(x + y))"):
        assert private not in readme and private not in str(item)
    return readme


def open_student_preview(page, draft, admin, capture):
    """Compare the authenticated preview against the exact validated student bundle."""
    from playwright.sync_api import expect

    release = admin.state.get_bundle_assignment(draft["latest_check"]["assignment_id"])
    assert not release.ready
    with tarfile.open(release.starter_path, mode="r:gz") as bundle:
        readme = bundle.extractfile("README.md").read().decode()
        source = bundle.extractfile("main.py").read().decode()
    assert source == STARTER
    link = page.locator("#draft-publish [data-student-preview-link]")
    expect(link).to_be_visible()
    description = page.locator('#draft-problem [name="description"]')
    original = description.input_value()
    await_count = len(page.context.pages)
    description.fill(original + " 미저장 수정")
    link.click()
    expect(page.locator("[data-student-preview-status]")).to_contain_text("저장하지 않은 변경")
    assert len(page.context.pages) == await_count
    description.fill(original)
    # A noopener tab still shares the authenticated teacher's browser context.
    with page.context.expect_page(timeout=8000) as opened:
        link.click()
    preview = opened.value
    preview.wait_for_load_state("domcontentloaded")
    ui = preview.locator
    before, result = ui("[data-preview-before]"), ui("[data-preview-result]")
    expect(before).to_be_visible()
    assert ui("[data-preview-readme]").text_content() == readme
    assert ui("[data-preview-source]").text_content() == source
    ui("[data-preview-expand]").check()
    assert ui("[data-preview-readme]").evaluate("el => el.parentElement.scrollHeight <= el.parentElement.clientHeight + 1")
    ui("[data-preview-expand]").uncheck()
    expect(before).to_contain_text(draft["description"])
    expect(before).to_contain_text("기본 덧셈")
    expect(before).not_to_contain_text("합이 음수인 경우")
    expect(result).to_contain_text(re.compile(r"\b60(?:\.0+)?\s*(?:점|/|／)"))
    expect(result).to_contain_text("합이 음수인 경우의 부호를 확인하세요.")
    # Hidden detail elements and inline attributes must not contain teacher data either.
    markup = preview.content()
    for private in ("-10 1", "부호 확인", "print(abs(x + y))", "print(x + y)"):
        assert private not in markup
    for panel in before, result:
        assert not re.search(r"(?<!\d)-9(?!\d)", panel.text_content())
    if capture:
        for width, scheme in ((1280, "light"), (375, "dark")):
            preview.set_viewport_size({"width": width, "height": 900})
            preview.emulate_media(color_scheme=scheme)
            assert preview.evaluate("document.documentElement.scrollWidth <= innerWidth")
            ui("main").screenshot(path=capture / f"student-preview-{width}.png")
    return preview


def check_negative_mismatch(page, path, course, draft_id, admin, statuses):
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        draft = admin.get_draft(course, draft_id)
        if draft["latest_check"] and draft["latest_check"]["status"] not in {"queued", "running"}:
            break
        page.wait_for_timeout(200)
    assert draft["latest_check"]["status"] == "failed" and not draft["can_publish"]
    case = draft["latest_check"]["details"]["cases"][-1]
    assert case["case"] == "negative" and case["test_statuses"] == statuses
    page.goto(path)
    return page.locator("[data-check-breakdown]")


def fill_case(tests, index, title, incoming, expected, score):
    from playwright.sync_api import expect
    for key, text in (("title", title), ("input", incoming), ("output", expected.rstrip("\n")), ("weight", str(score))):
        tests.locator(f"[name=test_{index}_{key}]").fill(text)
    tests.locator("[data-append-newline]:visible").click()
    expect(tests.locator(f"[name=test_{index}_output]")).to_have_value(expected)
    expect(tests.locator("[data-append-newline]:visible")).to_have_count(0)


def fix_wrong_expectation(page, path, course, draft_id, admin):
    """First distinguish the negative from the solution, then correct its partial score."""
    from playwright.sync_api import expect

    feedback = check_negative_mismatch(page, path, course, draft_id, admin, ["passed"])
    expect(feedback).to_contain_text("정답과 오답을 구별할 수 없습니다")
    expect(feedback.locator('a[href="#negative_score"]')).to_have_count(0)
    for width, scheme in ((375, "dark"), (1280, "light")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=scheme)
        assert feedback.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if capture := os.environ.get("AUTOGRADE_HANDOFF_PREVIEW"):
            feedback.screenshot(path=Path(capture) / f"all-passed-{width}.png")
    feedback.get_by_role("link", name="테스트 추가").click()
    tests = page.locator("form[data-form-kind=tests]")
    expect(tests.locator("#test_1_title")).to_be_focused()
    expect(tests.locator("[name=test_0_practice]")).to_be_checked()
    expect(tests.locator("[name=test_1_public]")).not_to_be_checked()
    expect(tests.locator("#negative_score")).to_have_value(re.compile(r"^0(?:\.0+)?$"))
    fill_case(tests, 1, "부호 확인", "-10 1\n", "-9\n", 40)
    tests.locator("[name=test_1_hint]").fill("합이 음수인 경우의 부호를 확인하세요.")
    tests.locator("button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("6")
    expect(feedback).to_be_hidden()
    expect(page.locator("[data-practice-saved]").first).not_to_contain_text("-10 1")

    feedback = check_negative_mismatch(page, path, course, draft_id, admin, ["passed", "failed"])
    expect(feedback).to_contain_text("기대 점수는 0점이고 실제 점수는 60점")
    expect(feedback.locator("li").first).to_contain_text("60 / 60점")
    expect(feedback.locator("li").last).to_contain_text("0 / 40점")
    assert "-10 1" not in feedback.inner_text() and "print(abs" not in feedback.inner_text()
    for width, scheme in ((375, "dark"), (1280, "light")):
        page.set_viewport_size({"width": width, "height": 900})
        page.emulate_media(color_scheme=scheme)
        assert feedback.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        if capture := os.environ.get("AUTOGRADE_HANDOFF_PREVIEW"):
            feedback.screenshot(path=Path(capture) / f"expectation-{width}.png")
    feedback.get_by_role("link", name="케이스 2 · 부호 확인").click()
    expect(page.locator("#test_1_output")).to_be_focused()
    feedback.get_by_role("link", name="오답 기대 점수 수정").click()
    expected = page.locator("#negative_score")
    expect(expected).to_be_focused()
    expected.fill("60")
    page.locator("form[data-form-kind=tests] button[type=submit]").click()
    expect(page.locator("[data-draft-revision]")).to_have_text("7")
    expect(feedback).to_be_hidden()
    expect(page.locator("#draft-validation table")).to_have_count(0)
    expect(page.locator("[data-draft-check-status]")).to_contain_text("저장 버전 7 · 검증을 시작할 수 있습니다.")
    expect(page.locator("[name=trusted_code]")).not_to_be_checked()
    expect(page.locator("[data-student-preview-link]")).to_have_count(0)


def validate_and_publish(page, path, course, draft_id, admin, *, capture=None):
    from playwright.sync_api import expect
    expect(page.locator("[data-student-preview-link]")).to_have_count(0)
    page.locator("[name=trusted_code]").check()
    page.locator('form[action$="/checks"] button[type=submit]').click()
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        draft = admin.get_draft(course, draft_id)
        if draft["latest_check"] and draft["latest_check"]["status"] not in {"queued", "running"}:
            break
        page.wait_for_timeout(200)
    assert draft["can_publish"], draft["latest_check"] and draft["latest_check"]["details"]
    assert [c["score"] for c in draft["latest_check"]["details"]["cases"]] == [100, 60]
    page.goto(path)
    errors = []
    if capture:
        comparison = page.locator("[data-check-passed]")
        expect(comparison).to_contain_text("정답은 2개 모두 통과")
        expect(comparison).to_contain_text("오답은 2번에서 출력이 달랐습니다")
        expect(comparison).to_contain_text("공개 60 / 60점 · 비공개 0 / 40점")
        comparison.locator("summary").click()
        expect(comparison.locator("li")).to_have_count(2)
        expect(comparison.locator("li").last).to_contain_text("출력 불일치")
        assert "-10 1" not in comparison.text_content()
        for width, scheme in ((375, "dark"), (1280, "light")):
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme=scheme)
            assert comparison.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            if folder := os.environ.get("AUTOGRADE_HANDOFF_PREVIEW"):
                comparison.screenshot(path=Path(folder) / f"verified-cases-{width}.png")
        comparison.locator('a[href="#test_1_output"]').click()
        expect(page.locator("#test_1_output")).to_be_focused()
        expect(page.locator("#test_1_output")).to_have_value("-9\n")
        expect(page.locator('form[action$="/publish"] [name=confirm]')).not_to_be_checked()

    def record_error(_):
        errors.append("preview script error")

    page.context.on("weberror", record_error)
    preview = open_student_preview(page, draft, admin, capture)
    try:
        assert not admin.get_draft(course, draft_id)["published_assignment_id"]
        publish = page.locator('form[action$="/publish"]')
        expect(publish.locator("[name=confirm]")).not_to_be_checked()
        publish.locator("[name=confirm]").check()
        publish.locator("button[type=submit]").click()
        expect(page.locator("#draft-publish")).to_contain_text("공개 완료")
        with page.expect_popup() as popup:
            page.get_by_test_id("practice-teach").click()
        first = popup.value
        try:
            expect(first.get_by_test_id("lesson-topic")).to_have_text("기본 덧셈")
            expect(first.get_by_test_id("lesson-input")).to_have_text("2 3")
            expect(first.get_by_test_id("lesson-output").locator("pre")).to_be_hidden()
            first.get_by_text("예상 출력 보기").click()
            expect(first.get_by_test_id("lesson-output").locator("pre")).to_have_text("5")
            assert not any(k in first.content() for k in ("부호 확인", "-10 1", "합이 음수", "990001"))
        finally:
            first.close()
        expect(page.locator("[data-student-preview-link]")).to_have_count(0)
        assert preview.reload().status == 409
        expect(preview.locator("[data-preview-source],[data-preview-result]")).to_have_count(0)
        assert not errors
        assignment = admin.get_draft(course, draft_id)["published_assignment_id"]
        assert assignment == draft["latest_check"]["assignment_id"]
        rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=assignment)
        assert len(rows) == 3 and not any(r.acceptance_count or r.download_count or r.submission_count for r in rows)
        return assignment
    finally:
        preview.close()
        page.context.remove_listener("weberror", record_error)


def test_first_draft_save_never_navigates_away_on_error_or_reposts_on_recovery(isolated_image, isolated_runtime, request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import sync_playwright, expect

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, _, course, teacher, _, admin, _ = session
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        browser = pw.chromium.launch(channel=channel, headless=True)
        context = browser.new_context(locale="ko-KR", viewport={"width": 375, "height": 850})
        page = context.new_page()
        page.set_default_timeout(6000)
        errors, posts, reads = [], [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))

        def interrupt(route):
            req = route.request
            if not req.url.startswith(origin + "/"):
                return route.abort()
            headers = {**req.headers, "Authorization": auth}
            if req.method == "POST" and req.url == root + "/drafts":
                posts.append(req.url)
                if len(posts) == 1:
                    return route.fulfill(status=413, body="proxy error")
                if len(posts) == 2:
                    return route.fulfill(status=403, body="session expired")
                if len(posts) == 3:
                    return route.abort("failed")
                assert route.fetch(headers=headers, max_redirects=0).status == 200
                return route.abort("failed")  # committed before the connection failed
            if "/creation-status?" in req.url:
                reads.append(req.url)
                assert req.method == "GET" and "description" not in req.url and "csrf" not in req.url
            return route.continue_(headers=headers)

        context.route("**/*", interrupt)
        editor = root + "/assignments/new?q=search&page=2"
        assert page.goto(editor).ok
        form = page.locator("#assignment-author form")
        title = "학생용 문제 설명 확인"
        form.locator("[name=title]").fill(title)
        description = form.locator("[name=description]")
        description.fill("두 정수를 더하세요.")
        due = form.locator("[name=due_at]")
        none = form.locator("[name=no_deadline]")
        policy = form.locator("[name=result_policy]")
        submit = form.locator("button[type=submit]")
        message = form.locator("[data-creation-message]")
        recovery = form.locator("[data-creation-recover]")
        opened = form.locator("[data-created-draft]")
        expect(recovery).to_be_hidden()
        expect(opened).to_be_hidden()
        form.locator("summary").click()
        submit.click()
        expect(due).to_be_visible()
        assert "마감 없음을 선택" in due.evaluate("el => el.validationMessage")
        none.check()
        assert due.evaluate("el => el.checkValidity()")
        policy.select_option("after_deadline")
        expect(none).not_to_be_checked()
        none.check()
        submit.click()
        assert "마감 이후 공개" in due.evaluate("el => el.validationMessage")
        form.locator("[name=opens_at]").fill("2038-11-01T14:00")
        due.fill("2038-11-01T13:59")
        submit.click()
        assert "수령 시작 이후" in due.evaluate("el => el.validationMessage")
        assert not posts
        due.fill("2038-11-01T14:30")
        expect(none).not_to_be_checked()
        for hint in ("전송 한도", "로그인", "첫 저장 결과"):
            submit.click()
            expect(message).to_contain_text(hint)
            expect(description).to_have_value("두 정수를 더하세요.")
            assert page.url == editor
        expect(submit).to_be_disabled()
        recovery.click()
        expect(message).to_contain_text("저장 기록이 없습니다")
        expect(submit).to_be_enabled()
        assert len(posts) == 3 and len(reads) == 1 and not admin.list_drafts(course)
        submit.click()
        expect(recovery).to_be_visible()
        description.fill("첫 요청 후에 입력한 문장")
        recovery.click()
        expect(message).to_contain_text("전송 후 수정한 내용")
        expect(description).to_have_value("첫 요청 후에 입력한 문장")
        expect(submit).to_be_disabled()
        assert len(posts) == 4 and len(reads) == 2
        draft, = admin.list_drafts(course)
        with context.expect_page() as tab:
            opened.click()
        stored = tab.value
        expect(stored.locator("#draft-problem [name=description]")).to_have_value("두 정수를 더하세요.")
        assert stored.url == root + "/drafts/" + draft["draft_id"] + "?q=search&page=2"
        assert stored.evaluate("window.opener === null")
        assert page.url == editor and not errors
        assert page.evaluate("!sessionStorage.length && !localStorage.length")
        browser.close()


@pytest.mark.parametrize("mixed", [False, True], ids=["python-only", "mixed"])
def test_teacher_writes_new_problem_in_browser_then_student_submits(isolated_image, isolated_runtime, request, tmp_path, mixed):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import sync_playwright, expect

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, bundles = session
        if mixed:
            from autograde.assignment_languages import authoring_languages
            admin.languages = authoring_languages(isolated_runtime)
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        auth = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        browser = pw.chromium.launch(channel=channel, headless=True)
        context = browser.new_context(locale="ko-KR", viewport={"width": 1280, "height": 900})
        errors = []
        page = context.new_page()
        page.set_default_timeout(7000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        # Never give the synthetic credential to any origin except this disposable web process.
        starter_saves = []

        def local_only(route):
            if not route.request.url.startswith(origin + "/"):
                return route.abort()
            headers = {**route.request.headers, "Authorization": auth}
            if route.request.method == "POST" and route.request.url.endswith("/python-code/starter"):
                # Lose the response after a real database commit. Recovery must never retry the POST.
                response = route.fetch(headers=headers, max_redirects=0)
                starter_saves.append(response.status)
                return route.abort("failed")
            route.continue_(headers=headers)

        # Context routing also covers the very first request in a new preview tab.
        context.route("**/*", local_only)
        assert page.goto(root + "/assignments/new").ok
        create = page.locator(".assignment-create")
        expect(create.locator("input[name=mode]")).to_have_value("direct")
        expect(create.locator("[name=title]")).to_have_value("")
        expect(create.locator("[name=description]")).to_have_value("")
        expect(page.locator(".assignment-hello input[name=mode][value=template]")).to_have_count(5 if mixed else 1)
        language = create.locator("select[name=language]")
        expect(language).to_have_value("python")
        expect(language.locator("option")).to_have_count(3 if mixed else 1)
        if mixed:
            platform = create.locator("select[name=platform]")
            expect(platform.locator("[value=windows]")).to_be_disabled()
            language.select_option("cpp")
            platform.select_option("windows")
            language.select_option("python")
            expect(platform).to_have_value("linux")
            expect(create.locator("input[name=mode]")).to_have_value("direct")
        else:
            expect(create.locator("select[name=platform]")).to_have_count(0)
            expect(create.locator("input[name=platform]")).to_have_value("linux")
        create.locator("[name=title]").fill("부호가 있는 두 정수의 합")
        if mixed:
            # Opening a separate environment check must not discard the custom problem.
            page.locator(".assignment-hello summary").click()
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.locator(".assignment-hello button").first.click()
            expect(create.locator("[name=title]")).to_have_value("부호가 있는 두 정수의 합")
            assert not admin.list_drafts(course)
        explanation = create.locator("[name=description]")
        # Reproduce an entire multi-line replacement and a submit within one
        # frame, without reading or writing the operator's clipboard.
        assert explanation.evaluate("""el => {
          const text = '예제\\n'.repeat(6666) + '끝🐍글';
          el.setRangeText(text, 0, el.value.length, 'end');
          el.dispatchEvent(new InputEvent('input', {bubbles:true, inputType:'insertFromPaste'}));
          const allowed = el.form.dispatchEvent(new SubmitEvent('submit', {bubbles:true, cancelable:true}));
          return !allowed && !el.checkValidity() && el.value === text;
        }""")
        expect(create.locator("[data-problem-count]")).to_contain_text("1자 줄여 주세요")
        # Paste a full-length handout with realistic line lengths. The server
        # test separately exercises a worst-case 6,666 CRLF expansion.
        limit = ("예" * 99 + "\n") * 199 + "제" * 98 + "끝🐍"
        explanation.fill(limit + "글")
        # Both pastes are one character too long, so the previous frame's
        # counter can already match. Wait for the new custom validity result.
        expect(create.locator("[name=description]:invalid")).to_have_count(1)
        expect(create.locator("[data-problem-count]")).to_contain_text("1자 줄여 주세요")
        assert explanation.input_value() == limit + "글" and not explanation.evaluate("el => el.checkValidity()")
        create.locator("button[type=submit]").click()
        assert explanation.input_value() == limit + "글"
        explanation.fill(limit)
        expect(create.locator("[data-problem-count]")).to_contain_text("20,000 / 20,000자")
        assert explanation.evaluate("el => el.checkValidity()")
        create.locator("[name=description]").fill("공백으로 구분한 정수 두 개를 입력받고 합을 한 줄에 출력하세요.")
        create.locator("[name=due_at]").fill("2038-11-01T13:50")
        create.locator("button[type=submit]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        path = page.url.split("?")[0]
        draft_id = path.split("/")[-1]
        assert admin.get_draft(course, draft_id)["due_at"].startswith("2038-11-01T04:50")
        starter = page.locator("[data-python-editor=starter]")
        grading = page.locator("[data-python-editor=grading]")
        expect(starter).to_be_visible()
        expect(grading).to_be_visible()
        expect(page.locator('#missing-validation-materials a[href="#draft-starter"]')).to_contain_text("직접 편집 또는 ZIP")
        expect(page.locator("[data-zip-options][open]")).to_have_count(0)
        starter.locator("[data-open-code]").click()
        starter.locator("[name=starter]").fill(STARTER)
        starter.locator("[name=starter_confirm]").check()
        # Browser protects against approving bytes other than those just reviewed.
        starter.locator("[name=starter]").fill(STARTER + "#\n")
        expect(starter.locator("[name=starter_confirm]")).not_to_be_checked()
        starter.locator("[name=starter]").fill(STARTER)
        starter.locator("[name=starter_confirm]").check()
        starter.locator("button[type=submit]").click()
        page.locator("[data-draft-recover]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("2")
        assert starter_saves == [200]
        expect(starter.locator("[name=starter]")).to_have_value("")
        expect(page.locator("[data-starter-needed]")).to_be_hidden()
        grading.locator("[data-open-code]").click()
        grading.locator("[name=solution]").fill(SOLUTION)
        grading.locator("[name=negative]").fill(SOLUTION)
        grading.locator("button[type=submit]").click()
        expect(grading.locator("[data-save-status]")).to_contain_text("정답과 오답")
        expect(grading.locator("[name=solution]")).to_have_value(SOLUTION)
        grading.locator("[name=negative]").fill(PARTIAL)
        for width, scheme in ((1280, "light"), (375, "dark")):
            page.set_viewport_size({"width": width, "height": 900})
            page.emulate_media(color_scheme=scheme)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert grading.locator("textarea").first.bounding_box()["width"] > 190
            grading.evaluate("el => el.scrollIntoView({block: 'start'})")
            page.screenshot(path=tmp_path / f"python-editor-{width}.png")
        page.set_viewport_size({"width": 1280, "height": 900})
        page.emulate_media(color_scheme="light")
        grading.locator("button[type=submit]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("3")
        expect(grading.locator("[name=solution]")).to_be_hidden()
        expect(grading.locator("[name=solution]")).to_have_value("")
        tests = page.locator("form[data-form-kind=tests]")
        fill_case(tests, 0, "기본 덧셈", "2 3\n", "5\n", 60)
        public, practice = tests.locator("[name=test_0_public]"), tests.locator("[name=test_0_practice]")
        public.check()
        expect(practice).not_to_be_checked()
        practice.check()
        public.uncheck()
        expect(practice).not_to_be_checked()
        public.check()
        practice.check()
        tests.locator("[name=negative_score]").fill("0")
        tests.locator("button[type=submit]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("4")
        preview = page.locator("[data-practice-saved]").first
        expect(preview).to_contain_text("연습 예제 1개")
        expect(preview).to_contain_text("기본 덧셈")
        expect(preview).not_to_contain_text("-10 1")
        approval = page.locator("[name=trusted_code]")
        approval.check()
        grading.locator("[data-open-code]").click()
        expect(grading.locator("[name=solution]")).to_have_value(SOLUTION)
        grading.locator("[name=solution]").fill(SOLUTION + "# 설명\n")
        grading.locator("button[type=submit]").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("5")
        expect(approval).not_to_be_checked()
        fix_wrong_expectation(page, path, course, draft_id, admin)
        assignment = validate_and_publish(page, path, course, draft_id, admin, capture=tmp_path)
        assert not errors
        client = demo["connect"](web, api, course, "990001", pins["990001"], assignment, starter_source=STARTER.encode())
        student_readme = check_student_practice(client, assignment)
        _, first = demo["submit"](client, assignment, bundles, PARTIAL.encode())
        assert first["score"] == 60 and "부호" in first["rubric"]["case_2"]["hint"]
        assert "-10 1" not in str(first)
        # Exercise a newly authored case without an evaluation label, not just
        # the supplied bicycle workshop. The private input stays off the screen.
        page.goto(root + "/assignments/" + assignment)
        with page.expect_popup() as popup:
            page.get_by_test_id("case-teach").click()
        lecture = popup.value
        try:
            expect(lecture.get_by_test_id("lesson-topic")).to_be_visible()
            assert lecture.url == root + "/assignments/" + assignment + "/teach/2"
            assert all(value not in lecture.content() for value in ("-10 1", "990001", "부호 확인"))
            expect(lecture.get_by_test_id("lesson-input")).to_have_count(0)
            expect(lecture.get_by_test_id("lesson-output")).to_have_count(0)
            lecture.get_by_text("힌트 보기").click()
            expect(lecture.get_by_text("합이 음수인 경우의 부호를 확인하세요.")).to_be_visible()
            lecture.get_by_role("link", name="평가 요소 1").click()
            expect(lecture.get_by_test_id("lesson-input")).to_have_text("2 3")
            lecture.get_by_text("예상 출력 보기").click()
            expect(lecture.get_by_test_id("lesson-output").locator("pre")).to_have_text("5")
        finally:
            lecture.close()
        _, last = demo["submit"](client, assignment, bundles, SOLUTION.encode())
        assert last["score"] == 100 and last["previous_best"]["score"] == 60
        print("Chrome · 직접 작성 · 학생 코드, 정답 및 오답, 공개·비공개 테스트 · 60 → 100")
        # A real second release in the same course must not share the example's
        # submission buttons, students' scores or claim codes. No clipboard access.
        console = runpy.run_path(str(ROOT / "scripts/python_demo_console.py"))
        guided = demo["publish"](demo["Browser"](web, auth), f"/courses/{course}/instructor", course, admin)
        lesson = console["Lesson"](session, guided, demo["claim"], console["DemoSeat"](None),
                                   demo["submit_example"], demo["StudentWork"])
        with console["console"](lesson) as start:
            student = browser.new_page(locale="ko-KR", viewport={"width": 375, "height": 800}, color_scheme="dark")
            student.on("pageerror", lambda _: errors.append("demo console"))
            student.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(start.partition("#")[0]) else route.abort())
            student.goto(start)
            ui = student.locator
            expect(ui("#lesson option")).to_have_count(2)
            expect(ui("#submitted")).to_have_text("0")
            ui("#lesson").select_option(assignment)
            expect(ui("#title")).to_have_text("부호가 있는 두 정수의 합")
            expect(ui("#submitted")).to_have_text("1")
            expect(ui("#full")).to_have_text("1")
            assert ui("#panel2 [data-link=history]").get_attribute("href") == root + "/submissions?assignment_id=" + assignment
            assert page.goto(root + "/submissions?assignment_id=" + assignment).ok
            student.reload()
            expect(ui("#title")).to_have_text("부호가 있는 두 정수의 합")
            ui('[data-next="1"]').click()
            expect(ui("#first")).to_be_hidden()
            expect(ui("#second")).to_be_hidden()
            expect(ui("#openWork")).to_be_visible()
            ui("#openWork").click()
            expect(ui("#code")).to_have_value(STARTER, timeout=20_000)
            expect(ui("#brief")).to_contain_text("기본 덧셈")
            for private in ("-10 1", "부호 확인", "합이 음수인 경우", "print(abs(x + y))"):
                expect(ui("#brief")).not_to_contain_text(private)
            ui("#code").fill("print(\n")
            ui("#submitCode").click()
            expect(ui("#score")).to_have_text("이번 제출 0점", timeout=120_000)
            expect(ui("#checks")).to_contain_text("문법")
            expect(ui("#checks")).not_to_contain_text("undefined")
            expect(ui("#checks")).to_contain_text("미실행")
            ui('[data-next="2"]').click()
            syntax = student.get_by_test_id("precheck-teach")
            expect(syntax).to_be_visible()
            projection = root + "/assignments/" + assignment + "/teach/precheck"
            expect(syntax).to_have_attribute("href", projection)
            expect(syntax).to_have_attribute("rel", "noopener noreferrer")
            # The authenticated instructor and the student console use separate contexts.
            assert page.goto(projection).ok
            examples = page.get_by_test_id("python-precheck")
            expect(examples).to_be_visible()
            expect(examples.get_by_role("radio", name="콜론")).to_be_checked()
            page.keyboard.press("Tab")
            page.keyboard.press("ArrowRight")
            expect(examples.get_by_role("radio", name="들여쓰기")).to_be_checked()
            expect(examples.locator("article:visible figure")).to_contain_text("for n in range(3)")
            assert not re.search(r"99000[1-3]|bsub_|부호가 있는|부호 확인", page.content())
            student.bring_to_front()
            ui('[data-step="1"]').click()
            expect(ui("#code")).to_be_visible()
            ui("#code").fill(PARTIAL)
            ui("#lesson").select_option(guided)
            expect(ui("#panel0")).to_be_visible()
            expect(ui("#checks")).to_be_hidden()
            ui("#lesson").select_option(assignment)
            expect(ui("#code")).to_have_value(PARTIAL)
            ui("#submitCode").click()
            expect(ui("#score")).to_have_text("이번 제출 60점 · 이전 최고 0점", timeout=120_000)
            expect(syntax).not_to_have_attribute("href", projection)
            assert page.goto(projection).status == 404
            expect(page.get_by_test_id("python-precheck")).to_have_count(0)
            student.bring_to_front()
            expect(ui("#checks details[open]")).to_contain_text("합이 음수인 경우")
            expect(ui("#checks")).not_to_contain_text("-10 1")
            assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert "print(abs" not in student.evaluate("JSON.stringify([sessionStorage,localStorage])")
            student.reload()
            ui("#openWork").click()
            expect(ui("#code")).to_have_value(PARTIAL)
            assert next(r for r in admin.state.list_bundle_dashboard_rows(
                course_key=course, assignment_id=assignment) if r.student_key == "990003").download_count == 1
            ui("#code").fill(SOLUTION)
            ui("#submitCode").click()
            expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점", timeout=120_000)
            expect(ui("#checks")).not_to_contain_text("합이 음수인 경우")
            expect(ui("#checks")).to_contain_text("통과")
            expect(ui("#checks")).not_to_contain_text("undefined")
            print("Chrome · 학생용 파일 수령 · 문법 오류 0 → 부분점수 60 → 만점 100 · 시연 중 재접속")
            ui("#ideChoice summary").click()
            expect(ui("#claim")).to_be_enabled()
            assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
            student.bring_to_front()
            ui("#claim").click()
            expect(ui("#fallback")).to_be_visible()
            expect(ui("#secretTitle")).to_contain_text("부호가 있는 두 정수의 합")
            assert ui("#secret").evaluate("el => el.hidden && !el.textContent")
            ui("#revealSecret").click()
            assert ui("#secret").is_visible()
            code = ui("#secret").text_content()
            ui("#clear").click()
            expect(ui("#fallback")).to_be_hidden()
            assert ui("#secret").evaluate("el => el.hidden && !el.textContent")
            client = demo["redeem"](api, code, assignment, starter_source=STARTER.encode())
            _, partial = demo["submit"](client, assignment, bundles, PARTIAL.encode())
            assert partial["score"] == 60
            ui("#refresh").click()
            expect(ui("#score")).to_have_text("이번 제출 60점 · 이전 최고 100점")
            expect(ui("#checks")).to_be_hidden()
            expect(ui("#submitCode")).to_be_disabled()
            expect(ui("#feedback")).not_to_contain_text("초과 시간")
            _, fixed = demo["submit"](client, assignment, bundles, SOLUTION.encode())
            assert fixed["score"] == 100
            ui("#refresh").click()
            expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 100점")
            expect(ui("#full")).to_have_text("2")
            ui("#lesson").select_option(guided)
            expect(ui("#panel0")).to_be_visible()
            ui('[data-step="1"]').click()
            expect(ui("#first")).to_be_visible()
            expect(ui("#submitted")).to_have_text("0")
            expect(ui("#score")).to_contain_text("31분")
            ui("#lesson").select_option(assignment)
            expect(ui("#full")).to_have_text("2")
            expect(ui("#panel1")).to_be_visible()
            # Even after switching back to the built-in exercise, the exit
            # dialog must still offer the teacher's own problem for download.
            ui('[data-step="2"]').click()
            downloads = root + "/assignments/" + assignment + "/downloads"
            assert ui('[data-link="downloads"]').get_attribute("href") == downloads
            assert ui('[data-link="copyLesson"]').get_attribute("href") == root + "/assignments/" + assignment + "#reuse-assignment"
            assert ui('[data-link="handoff"]').get_attribute("href") == root + "/assignments/" + assignment + "#student-handoff"
            assert ui('[data-link="student"]').get_attribute("href") == origin + f"/app/student?course_key={course}&assignment={assignment}"
            ui("#lesson").select_option(guided)
            expect(ui("#submitted")).to_have_text("0")
            expect(ui("#panel1")).to_be_visible()
            assert ui('[data-link="student"]').get_attribute("href") == origin + f"/app/student?course_key={course}&assignment={guided}"
            ui("#end").click()
            expect(ui("#saveLessons a")).to_have_count(1)
            expect(ui("#saveLessons a")).to_have_attribute("href", downloads)
            expect(ui("#saveLessons a")).to_contain_text("부호가 있는 두 정수의 합")
            assert student.evaluate("document.querySelector('#exit').scrollWidth <= document.querySelector('#exit').clientWidth")
            # Chromium's download manager uses the browser's credential cache,
            # independent of the page.route fault injection used for saves.
            exporter = browser.new_page(locale="ko-KR", accept_downloads=True, service_workers="block",
                                        http_credentials=dict(origin=origin, username="instructor", password=teacher))
            exporter.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
            assert exporter.goto(downloads).ok
            with exporter.expect_download() as delivery:
                exporter.locator('a[href$="/downloads/delivery.zip"]').click()
            with zipfile.ZipFile(delivery.value.path()) as student_files:
                assert sorted(student_files.namelist()) == ["README.md", "main.py"]
                assert student_files.read("README.md").decode() == student_readme
                assert student_files.read("main.py").decode() == STARTER
            archive = tmp_path / "교수자용 자료 전체.zip"
            with exporter.expect_download() as saving:
                exporter.locator('a[href$="/downloads/all.zip"]').click()
            saving.value.save_as(archive)
            exporter.close()
            ui("#cancel").click()
            ui("#lesson").select_option(assignment)
            expect(ui("#full")).to_have_text("2")
            expect(ui("#panel2")).to_be_visible()
            student.close()
            student = browser.new_page(locale="ko-KR", viewport={"width": 375, "height": 800}, color_scheme="dark")
            student.on("pageerror", lambda _: errors.append("resumed demo console"))
            student.route("**/*", lambda route: route.continue_()
                          if route.request.url.startswith(start.partition("#")[0]) else route.abort())
            student.goto(start)
            ui = student.locator
            expect(ui("#title")).to_have_text("부호가 있는 두 정수의 합")
            expect(ui("#panel2")).to_be_visible()
            expect(ui("#full")).to_have_text("2")
            expect(ui("#fallback")).to_be_hidden()
            expect(ui("#secret")).to_be_empty()
            admin.archive_release(course, assignment)
            ui("#reloadLessons").click()
            expect(ui("#app")).to_be_hidden()
            expect(ui("#title")).to_have_text("선택한 과제를 열 수 없습니다")
            ui("#lesson").select_option(guided)
            expect(ui("#submitted")).to_have_text("0")
            admin.hide_release(course, guided)
            ui("#reloadLessons").click()
            expect(ui("#createLesson")).to_be_visible()
            expect(ui("#lesson")).to_be_disabled()
            ui("#end").click()
            ui("#confirm").click()
            expect(ui("#message")).to_contain_text("종료")
            assert student.evaluate("sessionStorage.length === 0")
            assert not errors
        browser.close()
        print("Chrome · 두 과제 전환 · 과제별 수령·점수 분리와 공개 종료 확인")

    # The first server, including its database and private files, is gone.
    # Re-open only the downloaded ZIP in a brand new course and browser.
    with demo["classroom"](isolated_image, isolated_runtime) as fresh, sync_playwright() as pw:
        web, api, course, teacher, pins, admin, bundles = fresh
        origin = web.public_base_url
        root = origin + f"/courses/{course}/instructor"
        browser = pw.chromium.launch(channel=channel, headless=True)
        page = browser.new_page(locale="ko-KR", viewport={"width": 375, "height": 800}, service_workers="block",
                                http_credentials=dict(origin=origin, username="instructor", password=teacher))
        page.context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(8000)
        assert page.goto(root + "/assignments").ok
        page.get_by_role("link", name="이전 과제 가져오기", exact=True).click()
        form = page.locator('form[action$="/assignments/import"]')
        form.locator('[name=file]').set_input_files(dict(name="empty.zip", mimeType="application/zip", buffer=b""))
        expect(form.locator('[data-save-status]')).to_contain_text("25 MiB")
        assert not form.locator('[name=file]').evaluate("el => el.checkValidity()")
        form.locator('[name=file]').set_input_files(str(archive))
        assert form.locator('[name=file]').evaluate("el => el.checkValidity()")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not form.evaluate("form => form.checkValidity()")
        form.locator('[name=no_deadline]').check()
        assert form.evaluate("form => form.checkValidity()")
        form.locator('[name=due_at]').fill("2039-12-05T19:30")
        expect(form.locator('[name=no_deadline]')).not_to_be_checked()
        form.locator("[data-import-preview]").click()
        expect(form.locator("[data-import-summary]")).to_be_visible()
        form.get_by_role("button", name="비공개 초안으로 가져오기").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        path = page.url.split("?")[0]
        draft_id = path.split("/")[-1]
        imported = admin.get_draft(course, draft_id)
        assert imported["due_at"].startswith("2039-12-05T10:30")
        assert not imported["can_publish"] and not imported["latest_check"] and not imported["published_assignment_id"]
        assert imported["title"] == "부호가 있는 두 정수의 합"
        expect(page.locator('[name=test_0_practice]')).to_be_checked()
        expect(page.locator('[name=test_1_practice]')).not_to_be_checked()
        expect(page.locator("[name=trusted_code]")).not_to_be_checked()
        reused = validate_and_publish(page, path, course, draft_id, admin)
        assert reused != assignment
        rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=reused)
        assert len(rows) == 3 and not any(r.submission_count or r.acceptance_count for r in rows)
        client = demo["connect"](web, api, course, "990003", pins["990003"], reused, starter_source=STARTER.encode())
        check_student_practice(client, reused)
        _, first = demo["submit"](client, reused, bundles, PARTIAL.encode())
        assert first["score"] == 60 and "부호" in first["rubric"]["case_2"]["hint"] and "-10 1" not in str(first)
        _, last = demo["submit"](client, reused, bundles, SOLUTION.encode())
        assert last["score"] == 100 and last["previous_best"]["score"] == 60
        # Next week in the same course: retain the live release and all its
        # grades. Only the teaching materials carry over to the new draft.
        assert page.goto(root + "/assignments/" + reused + "#reuse-assignment").ok
        expect(page.locator("summary#reuse-assignment")).to_be_focused()
        expect(page.locator('form[action$="/reuse"]')).to_be_visible()
        form = page.locator('form[action$="/reuse"]')
        form.locator('[name=confirm]').check()
        assert not form.evaluate("form => form.checkValidity()")
        form.locator('[name=no_deadline]').check()
        assert form.evaluate("form => form.checkValidity()")
        form.locator('[name=due_at]').fill("2039-12-12T19:30")
        expect(form.locator('[name=no_deadline]')).not_to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        form.get_by_role("button", name="독립 과제로 복사").click()
        expect(page.locator("[data-draft-revision]")).to_have_text("1")
        path = page.url.split("?")[0]
        new_id = path.split("/")[-1]
        copy = admin.get_draft(course, new_id)
        assert new_id != draft_id and not copy["can_publish"] and not copy["latest_check"]
        assert copy["due_at"].startswith("2039-12-12T10:30")
        assert copy["title"] == "부호가 있는 두 정수의 합 (복사)"
        expect(page.locator('[name=test_0_practice]')).to_be_checked()
        expect(page.locator('[name=trusted_code]')).not_to_be_checked()
        independent = validate_and_publish(page, path, course, new_id, admin)
        assert independent and independent != reused
        rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=independent)
        assert len(rows) == 3 and not any(r.submission_count or r.acceptance_count for r in rows)
        rows = admin.state.list_bundle_dashboard_rows(course_key=course, assignment_id=reused)
        original, = [r for r in rows if r.student_key == "990003"]
        assert original.submission_count == 2 and original.latest_score == 100
        assert {r.assignment_id for r in admin.state.list_operator_bundle_assignments(
            course_key=course, ready_only=True, active_only=True)} == {reused, independent}
        assert not errors
        browser.close()
        print("Chrome · 시연 종료 후 별도 수업에 ZIP 가져오기 · 새 마감과 재검증 · 학생 기록 없이 60 → 100")
