"""Resume the same receipt on a fresh seat, compare inputs locally and submit a correction."""
from io import BytesIO
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs
from zipfile import ZipFile

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import COURSE_SHELL, PAGE, _stock_lab, _unpack_page
from test_python_submission_guidance import CODE


def test_guided_comparison_after_changing_seats(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select a local Chrome with --python-editor-browser")
    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](instructor, base, course, admin)
    guided_browser(origin, instructor, base, course, assignment, pins["990003"], CODE, channel, tmp_path)


def _download_and_save(first, browser, partial, evidence, folder):
    """Use the portal download unchanged. A local copy must not submit anything."""
    from playwright.sync_api import expect
    from check_python_first_lab import offline

    first.bring_to_front()
    with first.expect_download() as received:
        first.get_by_test_id("practice-download").click()
    assert received.value.suggested_filename.endswith(".zip")
    with ZipFile(BytesIO(received.value.path().read_bytes())) as archive:
        assert archive.namelist() == [PAGE] and archive.getinfo(PAGE).file_size <= 24 << 20
        raw = archive.read(PAGE)
    shell, lessons = _unpack_page(raw)
    assert shell == COURSE_SHELL and len(lessons) == 1 and len(lessons[0]["cases"]) == 3
    src = folder / PAGE
    src.write_bytes(raw)
    saved = folder / "main.py"
    with offline(browser, src) as context:
        page = context.new_page()
        page.set_viewport_size(dict(width=1366, height=920))
        page.goto(src.as_uri())
        code = page.locator("#source")
        expect(code).to_have_value(lessons[0]["starter"])
        code.fill(partial)
        page.locator("#run").click()
        expect(page.locator("#count")).to_have_text("2 / 3 통과", timeout=45_000)
        code.press("Control+s")
        expect(page.locator("#body")).to_contain_text("공용 PC")
        with page.expect_download() as copy:
            page.locator("#modal .solid").click()
        assert copy.value.suggested_filename == saved.name
        copy.value.save_as(saved)
        assert saved.read_bytes() == partial.encode()
        expect(page.locator("#ackDownload")).to_be_visible()
        page.screenshot(path=evidence / "offline-save.png")
        page.locator("#ackDownload").click()
        page.locator("#clear").click()
        page.locator("#modal .solid").click()
        expect(code).to_have_value(lessons[0]["starter"])
    return saved


def guided_browser(origin, instructor, base, course, assignment, pin, samples, channel, tmp_path, *, offline_save=True):
    """Exercise only the HTTPS endpoints. An installed kit supplies its own examples and practice ZIP."""
    from playwright.sync_api import expect, sync_playwright
    from python_web_classroom import _grant_browser, _seat_login
    from test_mac_static_portal import _submit_preview

    assert re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}", origin)
    assert base == f"/courses/{course}/instructor"
    scope = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    partial = (samples / "partial.py").read_text(encoding="utf-8")
    comment = "40분과 41분을 입력 비교에서 실행해 보세요. 추가 시간이 10분을 넘어갈 때 요금이 달라지나요?"
    errors, actions, confirmations = [], [], []

    def track(req):
        if req.method == "POST" and req.url == scope + "/submissions":
            actions.append(parse_qs(req.post_data or "").get("action", ["submit"])[0])
        if req.url.endswith("/guidance/acknowledge"):
            confirmations.append(req.method)

    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def seat():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR",
                                      viewport={"width": 1366, "height": 900})
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
            ctx.on("request", track)
            ctx.set_default_timeout(15_000)
            return ctx.new_page()

        teacher = seat()
        name, value = instructor.cookie.split("=", 1)
        teacher.context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        assert teacher.goto(origin + base + "/assignments/" + assignment).ok
        _grant_browser(teacher, tmp_path)
        url = teacher.locator("[data-handoff-url]").input_value()

        def login():
            page = seat()
            assert page.goto(url).ok
            _seat_login(page, "990003", pin)
            return page

        first = login()
        with TemporaryDirectory(prefix="python-seat-") as tmp:
            answer = (_download_and_save(first, browser, partial, tmp_path, Path(tmp).resolve())
                      if offline_save else dict(name="main.py", mimeType="text/x-python", buffer=partial.encode()))
            first.bring_to_front()
            first.get_by_test_id("web-submission-open").click()
            first.get_by_test_id("web-submission-file").set_input_files(answer)
            assert not actions
            _, receipt = _submit_preview(first, scope, assignment, partial, 60, "—")
        assert not Path(tmp).exists()
        first.get_by_role("button", name="로그아웃", exact=True).click()
        expect(first.locator("form input[name=student_key]")).to_be_visible()
        first.context.close()

        assert teacher.goto(f"{origin}{base}/submissions/{receipt}#submission-guidance").ok
        panel = teacher.locator("#submission-guidance")
        panel.locator("details:has(textarea) summary").click()
        panel.locator("textarea").fill(comment)
        panel.locator('form:has(textarea) button[type=submit]').click()
        expect(panel.locator(".guidance-message")).to_have_text(comment)
        expect(panel.get_by_role("status")).to_contain_text("학생의 확인 응답 없음")

        student = login()
        get = student.get_by_test_id
        get("restore-server-submission").click()
        editor = get("practice-editor")
        code = get("practice-editor-code")
        expect(code).to_have_value(partial, timeout=20_000)
        note = get("practice-editor-guidance").locator('[data-guidance="practice"]')
        expect(note).to_contain_text("제출 버전 1")
        assert comment not in student.content()
        note.locator("[data-guidance-open]").click()
        expect(note.locator("[data-guidance-message]")).to_have_text(comment)
        draft = "# 추가 시간 경계 확인\n" + partial
        code.fill(draft)
        get("practice-editor-compare").click()
        for side, text in (("a", "40"), ("b", "41")):
            get("practice-compare-input-" + side).fill(text)
            expect(get("practice-compare-preset-" + side)).to_have_value("")
            expect(get("practice-compare-expected-" + side)).to_have_count(0)
        run, status = get("practice-editor-run"), get("practice-editor-results")
        run.click()
        expect(status).to_have_text("출력 같음 · 채점 안 함", timeout=30_000)
        for side in ("a", "b"):
            expect(get("practice-compare-output-" + side)).to_have_text("500")
        assert not confirmations and actions == ["submit", "restore"]
        editor.screenshot(path=tmp_path / "guided-comparison.png")
        with student.expect_response("**/guidance/acknowledge") as confirmed:
            note.locator("[data-guidance-ack]").click()
        assert confirmed.value.status == 200
        expect(note).to_contain_text("교수자에게 확인을 알렸습니다")
        expect(code).to_have_value(draft)
        expect(status).to_have_text("출력 같음 · 채점 안 함")
        student.set_viewport_size(dict(width=375, height=812))
        student.emulate_media(color_scheme="dark")
        for element in (editor, note, get("practice-compare")):
            assert element.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        get("practice-compare").screenshot(path=tmp_path / "compare-mobile.png")
        student.set_viewport_size(dict(width=1366, height=900))
        student.emulate_media(color_scheme="light")
        get("practice-compare-input-b").fill("abc")
        expect(get("practice-compare-output-a")).to_have_count(0)
        get("practice-compare-input-b").press("Control+Enter")
        expect(status).to_have_text("실행 오류 · 채점 안 함", timeout=30_000)
        expect(get("practice-compare-error-b")).to_contain_text("ValueError")
        expect(get("practice-compare-output-a")).to_have_text("500")
        get("practice-compare-input-b").fill("41")
        corrected = draft.replace("extra_minutes // 10", "(extra_minutes + 9) // 10")
        code.fill(corrected)
        expect(get("practice-compare-error-b")).to_have_count(0)
        run.click()
        expect(status).to_have_text("출력 다름 · 채점 안 함", timeout=30_000)
        expect(get("practice-compare-output-a")).to_have_text("500")
        expect(get("practice-compare-output-b")).to_have_text("1000")
        editor.screenshot(path=tmp_path / "guided-correction.png")
        assert confirmations == ["POST"] and actions == ["submit", "restore"]
        snapshot = student.request.get(scope)
        assert comment not in snapshot.text()
        previous, = snapshot.json()["result"]["overview"]["history"]
        assert previous["submission_id"] == receipt and previous["score"] == 60
        get("practice-editor-examples").click()
        run.click()
        expect(status).to_have_text("3 / 3 통과", timeout=30_000)
        get("practice-editor-use").click()
        article, second = _submit_preview(student, scope, assignment, corrected, 100, "60 / 100점")
        assert second != receipt and actions == ["submit", "restore", "submit"]
        article.screenshot(path=tmp_path / "guided-grade.png")
        article.get_by_text("복습하러 가기", exact=True).click()
        get("practice-open").click()
        expect(code).to_be_visible()
        expect(editor.locator("[data-guidance]")).to_have_count(0)
        assert comment not in editor.inner_text()
        teacher.bring_to_front()
        teacher.reload()
        expect(panel.get_by_role("status")).to_contain_text("학생 확인 ")
        assert not errors, errors
        print("Python · 60 → new seat → feedback + local pair → error recovery → 100, previous 60")
