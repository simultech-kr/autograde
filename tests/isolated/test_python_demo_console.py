"""Opt-in guided rehearsal in a fresh browser and disposable, OCI-graded classroom."""
from pathlib import Path
import runpy

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
BICYCLE = SCRIPTS.parent / "src/autograde/workshops/python_bicycle"


@pytest.fixture
def guided_console(request, isolated_image, isolated_runtime):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import Error, sync_playwright

    demo = runpy.run_path(str(SCRIPTS / "demo_python_class.py"))
    console = runpy.run_path(str(SCRIPTS / "python_demo_console.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, sync_playwright() as pw:
        assignment = demo["rehearse"](*session)
        lesson = console["Lesson"](session, assignment, demo["claim"], console["DemoSeat"](None),
                                   demo["submit_example"], demo["StudentWork"])
        with console["console"](lesson) as start:
            browser = pw.chromium.launch(channel=channel, headless=True)
            try:
                # Respond to the ordinary Basic challenge only on this disposable teacher origin.
                web = lesson.web.public_base_url
                teaching = f"{web}/courses/{lesson.course}/instructor/assignments/{assignment}/teach/3"
                practice = teaching.removesuffix("/teach/3") + "/practice/1"
                page = browser.new_page(locale="ko-KR", viewport={"width": 1280, "height": 870},
                                        color_scheme="light", service_workers="block",
                                        http_credentials=dict(origin=web, username="instructor", password=session[3]))
                page.set_default_timeout(8000)
                # Permit only the two exact local projections without any query.
                origin = start.partition("#")[0]
                errors = []
                page.on("pageerror", lambda _: errors.append("script error"))
                page.context.route("**/*", lambda route: route.continue_() if (
                    route.request.url.startswith(origin) or route.request.url in (teaching, practice)) else route.abort())
                try:
                    page.goto(start)
                except Error:
                    pytest.fail("The local rehearsal page did not open", pytrace=False)
                yield page, lesson.ended
                assert not errors
            finally:
                browser.close()


def test_python_rehearsal_scores_feedback_responsive_navigation_and_exit(guided_console):
    from playwright.sync_api import expect

    page, ended = guided_console
    locate = page.locator

    def check_view(index):
        expect(locate("nav [aria-current=step]")).to_have_attribute("data-step", str(index))
        expect(locate("article > section:visible")).to_have_id(f"panel{index}")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    expect(locate("#app")).to_be_visible()
    assert page.evaluate("location.hash === '' && location.search === ''")
    check_view(0)
    expect(locate("#panel0")).to_contain_text("테스트 5개")
    expect(locate("#practiceTip")).to_contain_text("연습 예제 3개")
    with page.expect_popup() as opening:
        page.get_by_test_id("practice-teach").click()
    practice = opening.value
    try:
        expect(practice.get_by_test_id("lesson-input")).to_have_text("30")
        expect(practice.get_by_test_id("lesson-hint")).to_have_count(0)
        expect(practice.get_by_test_id("lesson-output").locator("pre")).to_be_hidden()
    finally:
        practice.close()
    expect(locate("#submitted")).to_have_text("2")
    expect(locate("#full")).to_have_text("1")
    expect(locate("#roster tr")).to_have_count(3)
    student = locate("#roster tr").filter(has_text="990003").locator("td")
    expect(student).to_have_text(["990003", "미제출", "—", "—"])

    locate('[data-next="1"]').click()
    check_view(1)
    expect(locate("#browser")).to_be_visible()
    expect(locate("#ide")).to_be_hidden()
    expect(locate("#second")).to_be_disabled()
    expect(locate("#editGuided")).to_be_enabled()
    expect(locate("#receipt")).to_be_hidden()
    locate("#first").click()
    expect(locate("#current")).to_have_text("1회 제출 · 이번 60점", timeout=160_000)
    expect(locate("#feedback")).to_contain_text("1 // 10")
    expect(locate("#feedback")).to_contain_text("예상한 정수")
    expect(locate("#feedback")).not_to_contain_text("input()")
    expect(locate("#receiptTime")).to_contain_text("1회차")
    expect(locate("#receiptTime")).to_contain_text("KST")
    locate("#receiptTime").click()
    first_receipt = locate("#receiptNumber").inner_text()
    assert first_receipt.startswith("bsub_")
    scores = locate("#studentScores")
    expect(scores).to_be_visible()
    expect(scores).to_have_attribute("rel", "noopener noreferrer")
    assert scores.get_attribute("href").endswith("/results#current-" + first_receipt)
    expect(student).to_have_text(["990003", "채점 완료", "60점", "—"])
    expect(locate("#first")).to_be_disabled()
    expect(locate("#submitted")).to_have_text("3")
    expect(locate("#full")).to_have_text("1")

    light = page.evaluate("getComputedStyle(document.body).backgroundColor")
    page.set_viewport_size({"width": 375, "height": 768})
    page.emulate_media(color_scheme="dark")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") != light
    check_view(1)
    # Interrupt only the presentation of a second attempt. Neither a previous hint
    # nor a waiting message should obscure a failure that requires intervention.
    simulated = "infra_failed"
    attempts = []

    def fail_submit(route):
        attempts.append(route.request.method)
        route.fulfill(status=503, json={})

    def project_failure(route):
        data = route.fetch().json()
        data["students"][2].update(state=simulated, submitted=2, score=None, previous=60)
        data["receipt"]["number"] = "bsub_trial"
        route.fulfill(json=data)

    page.route("**/submit-solution", fail_submit)
    page.route("**/status", project_failure)
    locate("#second").click()
    expect(locate("#current")).to_have_text("채점 중단 · 이전 최고 60점")
    expect(locate("#feedback")).to_contain_text("0점으로 처리되지 않았습니다")
    expect(locate("#feedback")).not_to_contain_text("1 // 10")
    link = locate("#intervention [data-link=interrupted]")
    expect(link).to_be_visible()
    assert link.get_attribute("href").endswith("/instructor/submissions/interrupted")
    expect(locate("#second")).to_be_disabled()
    check_view(1)
    expect(locate("#progress")).to_be_hidden()
    expect(locate("#receiptNumber")).to_be_hidden()
    for simulated, label, step in (("assessment_failed", "채점 기준 확인", None),
                                   ("received", "접수", "접수"), ("queued", "채점 대기", "순서 대기"),
                                   ("running", "채점 중", "채점"), ("graded", "공개 대기", "공개 대기")):
        locate("#refresh").click()
        expect(locate("#score")).to_have_text(label)
        expect(scores).to_be_hidden()
        assert scores.get_attribute("href") is None
        expect(link).to_be_hidden()
        expect(locate("#receiptTime")).to_contain_text("2회차")
        expect(locate("#receiptNumber")).not_to_contain_text(first_receipt)
        expect(locate("#feedback")).not_to_contain_text("1 // 10")
        expect(student.nth(2)).to_have_text("—")
        if step:
            expect(locate("#progress [aria-current=step]")).to_have_text(step)
            expect(locate("#progress")).to_be_visible()
        if simulated == "queued":
            expect(locate("#feedback")).to_contain_text("다시 제출하지 않아도")
            expect(locate("#elapsed")).to_contain_text("자동 확인 중")
        if simulated == "graded":
            expect(locate("#elapsed")).to_be_hidden()
        check_view(1)
    assert attempts == ["POST"]
    page.unroute("**/submit-solution", fail_submit)
    page.unroute("**/status", project_failure)
    locate("#refresh").click()
    expect(locate("#second")).to_be_enabled()
    locate("#second").click()
    expect(locate("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점", timeout=160_000)
    expect(locate("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점")
    expect(locate("#receiptNumber")).not_to_contain_text(first_receipt)
    expect(scores).to_be_visible()
    assert scores.get_attribute("href").endswith("/results#current-" + locate("#receiptNumber").text_content())
    expect(locate("#progress")).to_be_hidden()
    expect(locate("#feedback")).to_contain_text("5개 테스트를 모두 통과")
    expect(locate("#second")).to_be_disabled()
    expect(locate("#editGuided")).to_be_enabled()

    locate('[data-next="2"]').click()
    check_view(2)
    expect(locate("#panel2 [data-link=insights]")).to_be_visible()
    expect(locate("#panel2 [data-link=semester]")).to_be_visible()
    teach = page.get_by_test_id("case-teach")
    expect(teach).to_be_visible()
    expect(teach).to_have_attribute("target", "_blank")
    expect(teach).to_have_attribute("rel", "noopener noreferrer")
    target = locate("[data-link=assignment]").get_attribute("href") + "/teach/3"
    expect(teach).to_have_attribute("href", target)
    expect(locate("#teachTip")).to_contain_text("테스트 3")
    with page.context.expect_page(timeout=8000) as popup:
        teach.click()
    projection = popup.value
    try:
        expect(projection).to_have_url(target)
        expect(projection.get_by_test_id("lesson-topic")).to_have_text(
            "무료 시간을 단 1분 넘겨도 첫 구간 요금이 붙는지 확인합니다.")
        assert projection.evaluate("window.opener === null && !document.referrer")
        expect(projection.get_by_test_id("lesson-input")).to_have_text("31")
        for name, selector, answer in (("lesson-hint", "p", "1 // 10"), ("lesson-output", "pre", "500")):
            detail = projection.get_by_test_id(name)
            expect(detail.locator(selector)).to_be_hidden()
            detail.locator("summary").click()
            expect(detail.locator(selector)).to_be_visible()
            expect(detail.locator(selector)).to_contain_text(answer)
        for personal in ("990001", "990002", "990003", "60점", "100점"):
            expect(projection.locator("body")).not_to_contain_text(personal)
    finally:
        projection.close()
        page.bring_to_front()
    expect(locate("#full")).to_have_text("2")
    expect(student).to_have_text(["990003", "만점", "100점", "60점"])
    locate('[data-step="0"]').click()
    check_view(0)
    locate("#end").click()
    locate("#cancel").click()
    assert not ended.is_set()
    locate("#end").click()
    locate("#confirm").click()
    expect(locate("#message")).to_contain_text("종료")
    assert ended.is_set()
    expect(locate("#app")).to_have_count(0)
    assert page.evaluate("sessionStorage.length === 0")
    page.reload()
    expect(locate("#message")).to_contain_text("권한이 없습니다")
    expect(locate("#app")).to_be_hidden()


def test_guided_partial_can_be_edited_resubmitted_and_reopened(guided_console, tmp_path):
    from playwright.sync_api import expect

    page, _ = guided_console
    ui = page.locator
    submissions = []

    def record(request):
        action = request.url.rsplit("/", 1)[-1]
        if action.startswith("submit-"):
            submissions.append(action)

    page.on("request", record)
    ui('[data-next="1"]').click()
    ui("#first").click()
    expect(ui("#current")).to_have_text("1회 제출 · 이번 60점", timeout=160_000)
    first = ui("#receiptNumber").text_content()
    assert first.startswith("bsub_")
    ui("#editGuided").click()
    partial = (BICYCLE / "instructor/partial.py").read_text(encoding="utf-8")
    expect(ui("#code")).to_have_value(partial, timeout=20_000)
    expect(ui("#first")).to_be_hidden()
    expect(ui("#second")).to_be_hidden()
    expect(ui("#checks details[open]")).to_contain_text("1 // 10")
    expect(ui("#checks summary").filter(has_text=" · 0/20점")).to_have_count(2)
    expect(ui("#checks summary").filter(has_text="20/20점")).to_have_count(3)
    for private in ("63", "125", "세 구간을 채운 뒤 남은 시간"):
        expect(ui("#checks")).not_to_contain_text(private)
    expect(ui("#receiptNumber")).to_have_text(first)
    ui("#code").evaluate("el => el.scrollIntoView({block:'start'})")
    page.screenshot(path=tmp_path / "partial-edit.png")

    # Deliberately use a different fix from the canned solution. Reloading
    # must recover this exact submission, not a template with the same score.
    fixed = partial.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
    assert fixed != partial
    ui("#code").fill(fixed)
    expect(ui("#revisionNote")).to_be_visible()
    ui("#submitCode").click()
    expect(ui("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점", timeout=160_000)
    expect(ui("#revisionNote")).to_be_hidden()
    latest = ui("#receiptNumber").text_content()
    assert latest.startswith("bsub_") and latest != first
    expect(ui("#checks summary").filter(has_text="20/20점")).to_have_count(5)
    expect(ui("#checks")).not_to_contain_text("1 // 10")
    page.set_viewport_size({"width": 360, "height": 800})
    page.emulate_media(color_scheme="dark")
    page.reload()
    expect(ui("#panel1")).to_be_visible()
    expect(ui("#openWork:visible, #code:visible")).to_have_count(1)
    if ui("#openWork").is_visible():
        ui("#openWork").click()
    expect(ui("#code")).to_have_value(fixed)
    expect(ui("#first")).to_be_hidden()
    expect(ui("#second")).to_be_hidden()
    expect(ui("#score")).to_have_text("이번 제출 100점 · 이전 최고 60점")
    expect(ui("#receiptNumber")).to_have_text(latest)
    expect(ui("#checks summary").filter(has_text="20/20점")).to_have_count(5)
    assert submissions == ["submit-partial", "submit-code"]
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert "extra_minutes + 9" not in page.evaluate("JSON.stringify([sessionStorage, localStorage])")
    ui("#submissionCard").evaluate("el => el.scrollIntoView({block:'start'})")
    page.screenshot(path=tmp_path / "latest-mobile.png")


def test_guided_direct_edit_starts_with_student_files_and_reports_syntax_error(guided_console, tmp_path):
    from playwright.sync_api import expect

    page, _ = guided_console
    ui = page.locator
    ui('[data-next="1"]').click()
    ui("#editGuided").click()
    starter = (BICYCLE / "starter/main.py").read_text(encoding="utf-8")
    expect(ui("#code")).to_have_value(starter, timeout=20_000)
    expect(ui("#brief")).to_contain_text("캠퍼스 자전거 대여료")
    expect(ui("#receipt")).to_be_hidden()
    expect(ui("#first")).to_be_hidden()
    expect(ui("#second")).to_be_hidden()
    ui("#code").fill("if True:\nprint(1)\n")
    ui("#submitCode").click()
    expect(ui("#current")).to_have_text("1회 제출 · 이번 0점", timeout=160_000)
    error = ui("#checks details[open]")
    expect(error.locator("summary")).to_contain_text("문법 검사")
    expect(error.locator("summary")).to_contain_text("2행")
    expect(error).to_contain_text("들여쓰기")
    expect(ui("#checks summary").filter(has_text="미실행")).to_have_count(5)
    expect(ui("#feedback")).not_to_contain_text("1 // 10")
    expect(ui("#submitCode")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    ui("#code").evaluate("el => el.scrollIntoView({block:'start'})")
    page.screenshot(path=tmp_path / "syntax-error.png")
    jump = ui("#checks .lineTarget")
    expect(jump).to_have_text("main.py 2행으로 이동")
    jump.click()
    expect(ui("#code")).to_be_focused()
    assert ui("#code").evaluate("a=>a.value.slice(a.selectionStart,a.selectionEnd)") == "print(1)"
    ui("#code").fill("if True:\n    print(1)\n")
    expect(jump).to_be_hidden()
    expect(ui("#revisionNote")).to_be_visible()


def test_console_connection_recovery_does_not_repeat_accepted_submissions(guided_console):
    from playwright.sync_api import expect

    page, ended = guided_console
    ui = page.locator
    attempts = []
    failures = []

    def disconnected(route):
        failures.append("status")
        route.fulfill(status=503, json={})

    def disconnect_after_receipt(route):
        attempts.append("first")
        assert route.fetch(timeout=160_000).ok
        page.route("**/status", disconnected)
        route.abort("connectionreset")

    expect(ui("#app")).to_be_visible()
    page.route("**/status", disconnected)
    page.reload()
    expect(ui("#retry")).to_be_visible()
    expect(ui("#app")).to_be_hidden()
    expect(ui("#end")).to_be_disabled()
    page.unroute("**/status", disconnected)
    expect(ui("#app")).to_be_visible(timeout=10_000)
    expect(ui("#reconnect")).to_be_hidden()
    ui('[data-step="1"]').click()
    expect(ui("#panel1")).to_be_visible()
    page.reload()
    expect(ui("#panel1")).to_be_visible()
    page.route("**/submit-partial", disconnect_after_receipt)
    ui("#first").click()
    expect(ui("#retry")).to_be_visible(timeout=170_000)
    expect(ui("#first")).to_be_hidden()
    page.unroute("**/status", disconnected)
    ui("#retry").click()
    expect(ui("#panel1")).to_be_visible()
    expect(ui("#current")).to_have_text("1회 제출 · 이번 60점", timeout=160_000)
    expect(ui("#feedback")).to_contain_text("1 // 10")
    expect(ui("#first")).to_be_disabled()
    expect(ui("#second")).to_be_enabled()
    assert attempts == ["first"] and len(failures) >= 2

    # A second tab has already submitted the fix. A stale click must only
    # reconcile with the published result, never replay the action.
    def concurrent_fix(route):
        attempts.append("second")
        assert route.fetch(timeout=160_000).ok
        route.fulfill(status=409, json={})

    page.route("**/submit-solution", concurrent_fix)
    ui("#second").click()
    expect(ui("#current")).to_have_text("2회 제출 · 이번 100점 · 이전 최고 60점", timeout=170_000)
    expect(ui("#second")).to_be_disabled()
    assert attempts == ["first", "second"]
    page.route("**/status", lambda route: route.fulfill(status=410, json={}))
    ui("#refresh").click()
    expect(ui("#message")).to_contain_text("종료")
    expect(ui("#app")).to_be_hidden()
    expect(ui("#retry")).to_be_hidden()
    assert page.evaluate("sessionStorage.length === 0")
    assert not ended.is_set()
