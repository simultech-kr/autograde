"""Three real Python submissions, a shared teaching point and private acknowledgements."""
import re
from urllib.parse import urlencode, urljoin

import pytest

from classroom_https import ROOT
from python_web_classroom import _seat_login
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


CODE = ROOT / "src/autograde/workshops/python_bicycle/instructor"
COMMON = "31분과 41분의 요금을 비교해 보세요. 10분이 안 되는 구간도 한 구간입니다."
PERSONAL = "작성한 식에서 30분을 뺀 값이 0일 때를 먼저 확인하세요."


def _submit(student, article, endpoint, filename, score):
    from playwright.sync_api import expect

    student.bring_to_front()
    get = student.get_by_test_id
    source = (CODE / filename).read_bytes()
    get("web-submission-open").click()
    get("web-submission-file").set_input_files(dict(name="main.py", mimeType="text/x-python", buffer=source))
    expect(get("web-submission-preview")).to_have_text(source.decode())
    expect(get("web-submission-send")).to_be_disabled()
    get("web-submission-confirm").check()
    with student.expect_response(endpoint) as accepted:
        get("web-submission-send").click()
    assert accepted.value.status == 202
    sid = accepted.value.json()["result"]["submission_id"]
    expect(article.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
    return sid


def _detail(student, course, sid, owner, score=60):
    # Request exactly the same URL in independent, already authenticated profiles.
    path = f"/student/api/course/{course}/submissions/{sid}"
    response = student.request.get(urljoin(student.url, path), max_redirects=0)
    if owner is None:
        assert response.status == 404 and response.json()["error"]["code"] == "result_not_available"
        assert "result" not in response.json()
        return
    assert response.status == 200
    detail = response.json()["result"]
    assert detail["feedback_available"]
    assert (detail["student_key"], detail["submission_id"], detail["result"]["score"]) == (owner, sid, score)
    return detail.get("instructor_guidance")


def _batch(teacher, results, expected_url, failed):
    from playwright.sync_api import expect

    teacher.bring_to_front()
    assert teacher.goto(results).ok
    button = teacher.get_by_test_id("case-failed-3")
    expect(button).to_contain_text(f"{failed}명")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    expect(teacher.get_by_test_id("result-row")).to_have_count(failed)
    with teacher.expect_popup() as opened:
        teacher.get_by_test_id("case-batch-guidance").click()
    tab = opened.value
    expect(tab).to_have_url(expected_url)
    expect(tab.get_by_test_id("batch-preview")).to_be_visible()
    expect(tab.locator('[data-testid="batch-recipient"]:checked')).to_have_count(0)
    return tab


def _preview(tab, targets):
    from playwright.sync_api import expect

    for sid in targets:
        tab.locator(f'[data-testid="batch-recipient"][value="{sid}"]').check()
    tab.locator('textarea[name="message"]').fill(COMMON)
    tab.get_by_test_id("batch-preview").click()
    expect(tab.get_by_test_id("batch-publish")).to_be_visible()
    expect(tab.locator("body")).to_contain_text(COMMON)


def test_python_batch_guidance(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select local Chrome or Chromium with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", origin)
    assignment = demo["publish"](instructor, base, course, admin)
    results = f"{origin}/app?course_key={course}&assignment_id={assignment}"
    batch_url = origin + base + "/submissions/guidance-batch?" + urlencode(
        {"assignment_id": assignment, "case_filter": "failed:3"})
    endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}/submissions"
    errors, acknowledgements = [], []

    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def seat():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.on("request", lambda r: acknowledgements.append(r.url) if r.url.endswith("/guidance/acknowledge") else None)
            ctx.set_default_timeout(15_000)
            return ctx.new_page()

        teacher = seat()
        name, value = instructor.cookie.split("=", 1)
        teacher.context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        assert teacher.goto(f"{origin}{base}/assignments/{assignment}").ok
        # File-only submission needs no installed Pyodide practice package.
        form = teacher.get_by_test_id("web-submission")
        form.locator('input[name="confirm"]').check()
        form.get_by_role("button").click()
        expect(form.locator('input[name="state"]')).to_have_value("off")
        url = teacher.locator("[data-handoff-url]").input_value()
        assert url == f"{origin}/app/student?course_key={course}&assignment={assignment}"

        students, articles, receipts = {}, {}, {}
        first, second, excluded = sorted(pins)
        for key, pin in pins.items():
            student = students[key] = seat()
            assert student.goto(url).ok
            _seat_login(student, key, pin)
            articles[key] = student.locator(f'article[data-score-assignment="{assignment}"]')
            receipts[key] = _submit(student, articles[key], endpoint, "partial.py", 60)
        assert len(set(receipts.values())) == 3

        batch = _batch(teacher, results, batch_url, 3)
        expect(batch.get_by_test_id("batch-recipient")).to_have_count(3)
        batch.set_viewport_size({"width": 1366, "height": 920})
        expect(batch.get_by_test_id("batch-preview")).to_be_disabled()
        batch.locator("[data-batch-all]").click()
        expect(batch.locator("[data-batch-count]")).to_have_text("3명 선택")
        batch.locator("[data-batch-clear]").click()
        expect(batch.locator("[data-batch-count]")).to_have_text("0명 선택")
        search = batch.get_by_role("searchbox", name="학번으로 대상 찾기")
        search.fill(first)
        search.press("Enter")
        batch.get_by_role("button", name="검색 결과 선택").click()
        search.fill(second)
        expect(batch.locator("[data-batch-count]")).to_have_text("검색 결과 1명 · 1명 선택 (목록 밖 1명 포함)")
        search.fill("absent")
        expect(batch.locator("[data-batch-all]")).to_be_disabled()
        batch.locator("[data-batch-clear]").click()
        search.clear()
        expect(batch.locator('[data-testid="batch-recipient"]:checked')).to_have_count(0)
        _preview(batch, [receipts[first], receipts[second]])
        expect(batch.get_by_test_id("batch-publish")).to_have_text("2명에게 공개")
        expect(batch.locator(".batch-list")).not_to_contain_text(excluded)
        batch.locator(".batch-feedback").screenshot(path=tmp_path / "preview.png")
        batch.get_by_role("button", name="대상·내용 수정").click()
        expect(batch.locator("[data-batch-count]")).to_have_text("2명 선택")
        expect(batch.locator("textarea")).to_have_value(COMMON)
        batch.locator(".batch-feedback").screenshot(path=tmp_path / "compose.png")
        batch.set_viewport_size({"width": 375, "height": 812})
        batch.emulate_media(color_scheme="dark")
        assert batch.evaluate("document.documentElement.scrollWidth <= innerWidth")
        batch.locator(".batch-feedback").screenshot(path=tmp_path / "phone.png")
        batch.get_by_test_id("batch-preview").click()
        expect(batch.get_by_test_id("batch-text")).to_have_text(COMMON)
        assert batch.evaluate("document.documentElement.scrollWidth <= innerWidth")
        for key in pins:
            assert _detail(students[key], course, receipts[key], key) is None
        batch.get_by_test_id("batch-publish").click()
        expect(batch.get_by_test_id("batch-success")).to_be_visible()
        batch.close()
        teacher.bring_to_front()
        expect(teacher.get_by_test_id("submission-guidance").filter(
            has_text="피드백 확인 대기")).to_have_count(2, timeout=20_000)
        expect(teacher.get_by_test_id("case-failed-3")).to_have_attribute("aria-pressed", "true")

        for key in pins:
            student = students[key]
            student.bring_to_front()
            note = _detail(student, course, receipts[key], key)
            for other in pins:
                if other != key:
                    _detail(student, course, receipts[other], None)
            card = articles[key].locator('[data-guidance="current"]')
            if key == excluded:
                assert note is None
                expect(card).to_have_count(0)
            else:
                assert note["message"] == COMMON and note["acknowledged_at"] is None
                expect(card).to_be_visible(timeout=25_000)
                card.locator("[data-guidance-open]").click()
                expect(card.locator("[data-guidance-message]")).to_have_text(COMMON)
        assert not acknowledgements

        def pending(count):
            teacher.bring_to_front()
            assert teacher.goto(results).ok
            expect(teacher.get_by_test_id("result-row")).to_have_count(3)
            teacher.get_by_test_id("status-select").select_option("guidance_pending")
            expect(teacher.get_by_test_id("result-row")).to_have_count(count)
            expect(teacher.get_by_test_id("filter-scope")).to_contain_text(f"결과 {count}건")
            assert COMMON not in teacher.locator("body").inner_text()

        pending(2)
        students[first].bring_to_front()
        card = articles[first].locator('[data-guidance="current"]')
        ack = f"{origin}/student/api/course/{course}/submissions/{receipts[first]}/guidance/acknowledge"
        with students[first].expect_response(ack) as response:
            card.locator("[data-guidance-ack]").click()
        assert response.value.status == 200 and response.value.json()["result"]["student_key"] == first
        expect(card.get_by_role("status")).to_contain_text("교수자에게 확인을 알렸습니다")
        pending(1)
        remaining = teacher.get_by_test_id("result-row")
        expect(remaining).to_contain_text(second)
        expect(remaining.get_by_test_id("submission-guidance")).to_contain_text("피드백 확인 대기")

        # An unacknowledged note stays with the 60-point receipt, not its replacement.
        students[second].bring_to_front()
        article = articles[second]
        article.get_by_text("과제로 돌아가기", exact=True).click()
        retry = _submit(students[second], article, endpoint, "solution.py", 100)
        assert retry != receipts[second]
        expect(article.locator("dd").nth(1)).to_have_text("60 / 100점")
        expect(article.locator('[data-guidance="current"]')).to_have_count(0)
        prior = article.locator('[data-guidance="previous"]')
        prior.locator("[data-guidance-open]").click()
        expect(prior.locator("[data-guidance-message]")).to_have_text(COMMON)
        assert _detail(students[second], course, retry, second, 100) is None
        assert _detail(students[second], course, receipts[second], second)["acknowledged_at"] is None
        pending(0)

        # A personal response written in another tab after preview must win.
        stale = _batch(teacher, results, batch_url, 2)
        expect(stale.locator('[data-testid="batch-recipient"]:enabled')).to_have_count(1)
        _preview(stale, [receipts[excluded]])
        teacher.bring_to_front()
        assert teacher.goto(f"{origin}{base}/submissions/{receipts[excluded]}#submission-guidance").ok
        panel = teacher.locator("#submission-guidance")
        panel.locator("details:has(textarea) summary").click()
        panel.locator("textarea").fill(PERSONAL)
        panel.locator("form:has(textarea) button[type=submit]").click()
        expect(panel.locator(".guidance-message")).to_have_text(PERSONAL)
        stale.bring_to_front()
        with stale.expect_response(lambda r: r.request.method == "POST" and "/guidance-batch" in r.url) as sent:
            stale.get_by_test_id("batch-publish").click()
        assert sent.value.status == 409
        expect(stale.get_by_test_id("batch-success")).to_have_count(0)
        assert _detail(students[excluded], course, receipts[excluded], excluded)["message"] == PERSONAL
        assert _detail(students[first], course, receipts[first], first)["acknowledged_at"]
        assert acknowledgements == [ack]
        assert not errors, errors
