"""Two independent web profiles and real Python grading over loopback HTTPS."""
from hashlib import sha256
import os
import re
import shutil
from pathlib import Path

import pytest

from faculty_bicycle import _publish_bicycle
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab

CODE = Path(__file__).resolve().parents[2] / "src/autograde/workshops/python_bicycle/instructor"


def _practice_offline(browser, folder, tmp_path, errors):
    from python_bicycle_student import _checked, PORTAL_PAGE
    from playwright.sync_api import expect

    content, lesson = _checked(folder / "student/Autograde-Student-Bicycle.zip")
    assert sha256(content).hexdigest() == PORTAL_PAGE
    html = tmp_path / PAGE
    html.write_bytes(content)
    ctx = browser.new_context(offline=True, accept_downloads=True, service_workers="block", locale="ko-KR")
    ctx.on("weberror", lambda _: errors.append("offline page error"))
    ctx.on("request", lambda r: errors.append("unexpected request")
           if r.url != html.as_uri() and not r.url.startswith(("blob:", "data:")) else None)
    lab = ctx.new_page()
    lab.goto(html.as_uri())
    assert not lab.evaluate("navigator.onLine")
    expect(lab.locator("#source")).to_have_value(lesson["starter"])
    lab.locator("#run").click()
    expect(lab.locator("#count")).to_have_text("0 / 3 통과", timeout=30_000)
    return lab


def test_python_teacher_response_and_student_confirmation(classroom_tls, request, tmp_path):
    _session(classroom_tls, request, tmp_path)


def test_paired_handouts_through_official_grading(classroom_tls, request, tmp_path):
    folder = os.getenv("AUTOGRADE_PYTHON_FACULTY_BRIEF")
    if not folder:
        pytest.skip("Set AUTOGRADE_PYTHON_FACULTY_BRIEF to the extracted instructor briefing")
    _session(classroom_tls, request, tmp_path, Path(folder))


def _session(classroom_tls, request, tmp_path, folder=None):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a local Chrome with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser, _seat_login

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    errors, acknowledgements = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def seat():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.on("request", lambda r: acknowledgements.append(r.method) if r.url.endswith("/guidance/acknowledge") else None)
            ctx.set_default_timeout(15_000)
            return ctx.new_page()

        teacher = seat()
        name, value = instructor.cookie.split("=", 1)
        teacher.context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        if folder:
            assignment = _publish_bicycle(teacher, origin + base, course, admin, folder)
            lab = _practice_offline(browser, folder, tmp_path, errors)
        else:
            assignment = demo["publish"](instructor, base, course, admin)
        endpoint = f"{origin}/student/api/course/{course}/assignments/{assignment}/submissions"
        if not folder:
            assert teacher.goto(origin + base + "/assignments/" + assignment).ok
        _grant_browser(teacher, tmp_path)
        url = teacher.locator("[data-handoff-url]").input_value()
        student = seat()
        assert student.goto(url).ok
        _seat_login(student, "990003", pins["990003"])
        get = student.get_by_test_id
        article = student.locator(f'article[data-score-assignment="{assignment}"]')

        def attempt(filename, passed, score):
            payload = (CODE / filename).read_text(encoding="utf-8")
            if folder:
                lab.bring_to_front()
                lab.locator("#source").fill(payload)
                lab.locator("#run").click()
                expect(lab.locator("#count")).to_have_text(f"{passed} / 3 통과", timeout=30_000)
                lab.locator("#export").click()
                expect(lab.locator("#body")).to_contain_text("공용 PC")
                with lab.expect_download() as saved:
                    lab.locator("#modal .solid").click()
                assert saved.value.suggested_filename == "main.py"
                exported = tmp_path / "main.py"
                saved.value.save_as(exported)
                assert exported.read_bytes() == payload.encode()
                student.bring_to_front()
                get("web-submission-open").click()
                get("web-submission-file").set_input_files(exported)
                expect(get("web-submission-preview")).to_have_text(payload)
            else:
                get("practice-open").click()
                get("practice-editor-code").fill(payload)
                get("practice-editor-run").click()
                expect(get("practice-editor-results")).to_have_text(f"{passed} / 3 통과", timeout=30_000)
                if score == 60:
                    get("practice-editor").screenshot(path=tmp_path / "practice.png")
                get("practice-editor-use").click()
            expect(get("web-submission-send")).to_be_disabled()
            get("web-submission-confirm").check()
            with student.expect_response(endpoint) as response:
                get("web-submission-send").click()
            assert response.value.status == 202
            sid = response.value.json()["result"]["submission_id"]
            expect(article.locator("dd").first).to_have_text(f"{score} / 100점", timeout=60_000)
            return sid

        student.set_viewport_size(dict(width=1280, height=880))
        teacher.set_viewport_size(dict(width=1366, height=850))
        first = attempt("partial.py", 2, 60)
        article.screenshot(path=tmp_path / "student-60.png")
        teacher.bring_to_front()
        results = f"{origin}/app?course_key={course}&assignment_id={assignment}"
        assert teacher.goto(results).ok
        row = teacher.get_by_test_id("result-row").filter(has_text="990003")
        expect(row.get_by_test_id("current-score")).to_contain_text("60 / 100점")
        link = row.get_by_test_id("submission-guidance")
        expect(link).to_contain_text("피드백 작성")
        expect(link).to_have_attribute("href", f"{base}/submissions/{first}?assignment_id={assignment}#submission-guidance")
        link.click()
        panel = teacher.locator("#submission-guidance")
        expect(panel).to_be_visible()

        def comment(text):
            panel.locator("details:has(textarea) summary").click()
            panel.locator("textarea").fill(text)
            panel.locator('form:has(textarea) button[type=submit]').click()
            expect(panel.locator(".guidance-message")).to_have_text(text)
            expect(panel.get_by_role("status")).to_contain_text("학생의 확인 응답 없음")

        original = "31분을 입력했을 때 추가 요금이 얼마인지 확인하세요."
        revised = "31분과 41분을 비교해 보세요. 10분보다 짧은 구간의 요금을 확인하세요."
        comment(original)
        student.bring_to_front()
        student.set_viewport_size(dict(width=375, height=812))
        student.emulate_media(color_scheme="dark")
        note = article.locator('[data-guidance="current"]')
        expect(note).to_be_visible(timeout=25000)
        note.locator("[data-guidance-open]").click()
        expect(note.locator("[data-guidance-message]")).to_have_text(original)
        assert not acknowledgements
        assert note.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        teacher.bring_to_front()
        comment(revised)
        assert teacher.goto(results).ok
        filters = teacher.get_by_test_id("status-select")
        filters.select_option("guidance_pending")
        expect(teacher.get_by_test_id("result-row")).to_have_count(1)
        expect(link).to_contain_text("피드백 확인 대기")
        assert revised not in teacher.locator("body").inner_text()
        teacher.locator("table").filter(has=link).screenshot(path=tmp_path / "waiting.png")
        link.click()
        expect(panel.locator(".guidance-message")).to_have_text(revised)
        panel.screenshot(path=tmp_path / "faculty-sent.png")
        student.bring_to_front()
        # Re-request the current version if the old one was invalidated while in the background.
        if not note.locator("[data-guidance-message]").is_visible():
            note.locator("[data-guidance-open]").click()
        if note.locator("[data-guidance-message]").text_content() == original:
            with student.expect_response("**/guidance/acknowledge") as conflict:
                note.locator("[data-guidance-ack]").click()
            assert conflict.value.status == 409
        expect(note.locator("[data-guidance-message]")).to_have_text(revised)
        note.screenshot(path=tmp_path / "student-note.png")
        with student.expect_response("**/guidance/acknowledge") as confirmed:
            note.locator("[data-guidance-ack]").click()
        assert confirmed.value.status == 200
        assert confirmed.value.json()["result"]["instructor_guidance"]["revision"] == 2
        expect(article.locator("dd").first).to_have_text("60 / 100점")
        teacher.bring_to_front()
        teacher.reload()
        expect(panel.get_by_role("status")).to_contain_text("학생 확인 ")
        panel.screenshot(path=tmp_path / "faculty-confirmation.png")
        assert teacher.goto(results).ok
        expect(link).to_contain_text("피드백 · 학생 확인")
        expect(link.locator("time")).to_be_visible()
        filters.select_option("guidance_pending")
        expect(teacher.get_by_test_id("result-row")).to_have_count(0)
        filters.select_option("published")
        expect(link).to_contain_text("피드백 · 학생 확인")
        link.click()
        expect(panel.get_by_role("status")).to_contain_text("학생 확인 ")
        student.bring_to_front()
        student.set_viewport_size(dict(width=1280, height=850))
        article.get_by_text("과제로 돌아가기", exact=True).click()
        second = attempt("solution.py", 3, 100)
        assert second != first
        expect(article.locator("dd").nth(1)).to_have_text("60 / 100점")
        expect(article.locator('[data-guidance="current"]')).to_have_count(0)
        article.screenshot(path=tmp_path / "student-100.png")
        teacher.bring_to_front()
        teacher.reload()
        expect(panel.locator("textarea")).to_have_count(0)
        expect(panel.locator(".guidance-message")).to_have_text(revised)
        assert teacher.goto(results).ok
        expect(row.get_by_test_id("current-score")).to_contain_text("100 / 100점")
        expect(row.get_by_test_id("previous-best")).to_contain_text("60 / 100점")
        expect(link).to_contain_text("피드백 작성")
        expect(link).to_have_attribute("href", f"{base}/submissions/{second}?assignment_id={assignment}#submission-guidance")
        filters.select_option("published")
        expect(teacher.get_by_test_id("result-row")).to_have_count(1)
        teacher.locator("table").filter(has=link).screenshot(path=tmp_path / "faculty-100.png")
        assert student.evaluate("localStorage.length===0 && sessionStorage.length===0")
        other = seat()
        assert other.goto(url).ok
        _seat_login(other, "990002", pins["990002"])
        response = other.request.get(f"{origin}/student/api/course/{course}/submissions/{first}")
        assert response.status == 404 and revised not in response.text()
        assert not errors, errors
        print("Python · real 60 → faculty comment → student confirms revision 2 → 100, previous 60; second student denied")

