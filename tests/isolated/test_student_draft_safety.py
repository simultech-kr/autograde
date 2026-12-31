"""Exercise an actual Next build with disposable TLS accounts and original receipts."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

import pytest

from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, PRESET, _stock_lab


def test_python_draft_navigation_and_receipt_recovery(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Provide a browser with --python-editor-browser")
    from playwright.sync_api import Error, expect, sync_playwright
    from python_web_classroom import _grant_browser

    demo, _, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](instructor, base, course, admin, preset=PRESET)
    with ZipFile(BytesIO(demo["build_workshop"](PRESET)["grading"])) as grading:
        answer = grading.read("solution/main.py").decode() + "\n# private edit in this tab\n"

    course_url = f"{origin}/student/api/course/{course}"
    endpoint = f"{course_url}/assignments/{assignment}/submissions"
    events, errors, receipts = [], [], []
    with sync_playwright() as pw, pw.chromium.launch(channel=channel) as browser:
        def profile():
            ctx = browser.new_context(ignore_https_errors=True, service_workers="block", locale="ko-KR")
            ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.set_default_timeout(20_000)
            return ctx

        staff = profile()
        name, value = instructor.cookie.split("=", 1)
        staff.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        teacher = staff.new_page()
        assert teacher.goto(f"{origin}{base}/assignments/{assignment}").ok
        _grant_browser(teacher, tmp_path)

        student = profile().new_page()
        student.clock.install()
        get = student.get_by_test_id
        login = origin + "/student/api/login"
        bootstrap = origin + "/student/api/bootstrap"
        student.on("request", lambda r: events.append(r.url) if r.method == "POST" else None)
        assert student.goto(f"{origin}/app/student?course_key={course}").ok
        student.locator("form input[name=student_key]").fill("990003")
        student.locator("form input[name=password]").fill(pins["990003"])
        student.locator("form:has(input[name=student_key]) button").first.click()
        student.get_by_role("button", name="나중에 선택하고 닫기").click()
        brand = student.locator("header a[href='/app/student']")
        card = student.locator(f'article[data-assignment="{assignment}"]')
        open_practice = card.get_by_test_id("practice-open")
        field = get("practice-editor-code")

        def guarded():
            return student.evaluate("!dispatchEvent(new Event('beforeunload', {cancelable:true}))")

        def no_storage():
            assert student.evaluate("localStorage.length===0 && sessionStorage.length===0")
            assert student.evaluate("!JSON.stringify(history.state).includes('private edit in this tab')")

        open_practice.click()
        expect(field).to_be_visible()
        assert not guarded()
        field.fill(answer)
        # Saving a draft must not save a browser page, disclose stdin, or
        # authorize a submission. Test the two shortcuts and real file bytes.
        editor = get("practice-editor")
        before_save = list(events)
        downloads = []
        student.on("download", lambda item: downloads.append(item.suggested_filename))
        get("practice-editor-custom").click()
        get("practice-editor-input").fill("private stdin")
        field.press("Control+s")
        cancel = editor.get_by_role("button", name="취소", exact=True)
        expect(cancel).to_be_focused()
        expect(editor).to_contain_text("공용 PC")
        capture = os.environ.get("AUTOGRADE_CASE_REVIEW_PREVIEW")
        if capture:
            cancel.locator("xpath=../..").screenshot(path=str(Path(capture) / "python-save.png"))
        student.keyboard.press("Escape")
        expect(field).to_be_focused()
        assert not downloads and events == before_save
        field.press("Meta+s")
        expect(cancel).to_be_focused()
        with student.expect_download() as saved:
            editor.get_by_role("button", name="파일 저장", exact=True).click()
        assert downloads == ["main.py"]
        source = saved.value.path().read_bytes()
        assert source == answer.encode()
        expect(get("practice-save-status")).to_contain_text("공식 제출은 별도")
        expect(field).to_be_focused()
        assert guarded() and events == before_save
        no_storage()
        get("practice-editor-close").click()
        assert guarded()
        # The real browser dialog must be dismissible without losing the page.
        dialogs = []

        def cancel_reload(dialog):
            dialogs.append(dialog.type)
            dialog.dismiss()

        student.on("dialog", cancel_reload)
        try:
            try:
                student.reload(timeout=5000)
            except Error as error:
                assert "ERR_ABORTED" in str(error) or dialogs == ["beforeunload"]
            assert dialogs == ["beforeunload"]
        finally:
            student.remove_listener("dialog", cancel_reload)
        # A deliberate reload drops all in-memory data. The saved file can
        # be reopened on this exercise without sending an official answer.
        student.once("dialog", lambda dialog: dialog.accept())
        assert student.reload().ok
        expect(open_practice).to_have_text("브라우저에서 실습")
        assert not guarded()
        card.get_by_test_id("web-submission-open").click()
        card.get_by_test_id("web-submission-file").set_input_files(
            dict(name="main.py", mimeType="text/x-python", buffer=source))
        card.get_by_test_id("practice-file-open").click()
        expect(field).to_have_value(answer)
        expect(get("practice-save-status")).to_have_count(0)
        get("practice-editor-close").click()
        assert guarded() and endpoint not in events
        no_storage()
        student.set_viewport_size({"width": 375, "height": 830})
        brand.click()
        shelf = get("practice-drafts")
        expect(shelf.get_by_role("link")).to_have_count(1)
        expect(shelf).not_to_contain_text("private edit")
        assert student.evaluate("document.documentElement.scrollWidth<=innerWidth")
        no_storage()
        shelf.screenshot(path=tmp_path / "home-draft.png")
        logout = student.get_by_role("button", name="로그아웃", exact=True)
        review = get("logout-review")
        keep = review.get_by_role("button", name="계속 작업하기")
        discard = review.get_by_role("button", name="이 탭의 작업을 지우고 로그아웃")
        before_cancel = list(events)
        assert before_cancel.count(login) == 1 and not any(url.endswith("/logout") for url in events)
        logout.click()
        expect(review).to_be_visible()
        expect(keep).to_be_focused()
        expect(review).to_contain_text("작성 중인 답안 1개")
        expect(review).not_to_contain_text("접수 확인이 필요한 제출")
        expect(review).not_to_contain_text("private edit")
        assert review.evaluate("el => el.scrollWidth <= el.clientWidth")
        review.screenshot(path=tmp_path / "logout-draft.png")
        student.keyboard.press("Escape")
        expect(review).to_have_count(0)
        expect(logout).to_be_focused()
        assert guarded() and events == before_cancel
        shelf.get_by_role("link").click()
        expect(open_practice).to_have_text("작성한 코드 이어서 실습")
        open_practice.click()
        expect(field).to_have_value(answer)

        # Let the real periodic refresh hit a short outage. Preserve the same
        # tab's edits without authorizing a write from the stale response.
        before_outage = list(events)
        poll = f"{course_url}/assignments/{assignment}"
        student.route(poll, lambda route: route.fulfill(
            status=503, headers={"Retry-After": "90"},
            json={"error": {"code": "temporarily_unavailable", "message": "수업 조회 실패"}},
        ))
        rescue = get("practice-recovery")
        expect(rescue).to_be_visible(timeout=23_000)
        # The disabled <dialog> stays mounted while this tab is authenticated.
        expect(field).to_be_hidden()
        expect(get("practice-editor")).to_have_js_property("open", False)
        expect(get("web-submission-preview")).to_have_count(0)
        retry_course = student.get_by_role("button", name="다시 조회", exact=True)
        expect(retry_course).to_be_disabled()
        rescue.locator("summary").click()
        expect(rescue.locator("textarea[readonly]")).to_have_value(answer)
        assert student.evaluate("document.documentElement.scrollWidth<=innerWidth")
        rescue.screenshot(path=tmp_path / "outage-draft.png")
        with student.expect_download() as download:
            get("practice-recovery-save").click()
        assert download.value.suggested_filename == "main.py"
        assert download.value.path().read_bytes() == answer.encode()
        assert guarded() and events == before_outage
        no_storage()
        student.unroute(poll)
        student.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(seconds=92))
        expect(retry_course).to_be_enabled()
        retry_course.click()
        expect(rescue).to_have_count(0)
        expect(field).to_be_visible()
        expect(field).to_have_value(answer)

        # Both the login POST and the read-only verification fail on the
        # network before reaching the server. The original session still exists.
        events.clear()
        student.clock.set_fixed_time(datetime.now(timezone.utc) + timedelta(seconds=510))
        student.route(login, lambda route: route.abort("connectionreset"))
        student.route(bootstrap, lambda route: route.abort("connectionreset"))
        get("practice-editor-renew").click()
        get("practice-editor-password").fill(pins["990003"])
        get("practice-editor-renew-submit").click()
        retry = student.get_by_role("button", name="다시 확인", exact=True)
        expect(retry).to_be_visible()
        expect(field).to_have_count(0)
        expect(get("web-submission-preview")).to_have_count(0)
        expect(get("practice-drafts")).to_have_count(0)
        assert guarded()
        student.unroute(bootstrap)
        student.unroute(login)
        retry.click()
        expect(open_practice).to_have_text("작성한 코드 이어서 실습")
        assert events == [login]
        open_practice.click()
        expect(field).to_have_value(answer)
        get("practice-editor-use").click()
        expect(get("web-submission-preview")).to_have_text(answer)
        get("web-submission-confirm").check()

        def lose_receipt(route):
            fields = parse_qs(route.request.post_data, strict_parsing=True)
            if not receipts:
                assert set(fields) == {"csrf", "request_id", "revision", "source"}
                accepted = route.fetch(max_redirects=0)
                assert accepted.status == 202
                receipts.append((fields["request_id"], accepted.json()["result"]["submission_id"]))
                accepted.dispose()
                route.abort("connectionreset")
            elif fields.get("action") == ["lookup"] and fields.get("request_id") == receipts[0][0] and "source" not in fields:
                route.continue_()
            else:
                route.abort()

        student.route(endpoint, lose_receipt)
        get("web-submission-send").click()
        lookup = get("web-receipt-lookup")
        expect(lookup).to_be_enabled()
        brand.click()
        expect(lookup).to_be_visible()
        expect(shelf).to_have_count(0)
        assert guarded()
        logout.click()
        expect(review).to_contain_text("접수 확인이 필요한 제출 1건")
        expect(review).not_to_contain_text(receipts[0][1])
        expect(review).not_to_contain_text("private edit")
        expect(discard).to_be_visible()
        keep.click()
        expect(review).to_have_count(0)
        expect(lookup).to_be_visible()
        assert events.count(endpoint) == 1 and not any(e.endswith("/logout") for e in events)
        lookup.click()
        expect(get("web-submission-receipt")).to_have_attribute("data-submission-id", receipts[0][1])
        expect(student.locator(f'[data-score-assignment="{assignment}"] dd').first).to_have_text(
            "100 / 100점", timeout=60_000)
        assert not guarded()
        assert events.count(endpoint) == 2 and events.count(login) == 1
        assert len(student.request.get(course_url).json()["result"]["overview"]["history"]) == 1
        brand.click()
        expect(shelf).to_have_count(0)
        no_storage()
        logout.click()
        expect(review).to_have_count(0)
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        assert not guarded() and not errors
        no_storage()
        print("Verified brand, cancelled reload, renewal interruption, original receipt, 100/100 and sign-out.")
