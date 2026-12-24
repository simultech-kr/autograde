"""Exercise an actual Next build with disposable TLS accounts and original receipts."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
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
        student.set_viewport_size({"width": 375, "height": 830})
        brand.click()
        shelf = get("practice-drafts")
        expect(shelf.get_by_role("link")).to_have_count(1)
        expect(shelf).not_to_contain_text("private edit")
        assert student.evaluate("document.documentElement.scrollWidth<=innerWidth")
        no_storage()
        shelf.screenshot(path=tmp_path / "home-draft.png")
        shelf.get_by_role("link").click()
        expect(open_practice).to_have_text("작성한 코드 이어서 실습")
        open_practice.click()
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
        student.get_by_role("button", name="로그아웃", exact=True).click()
        expect(student.locator("form input[name=student_key]")).to_be_visible()
        assert not guarded() and not errors
        no_storage()
        print("Verified brand, cancelled reload, renewal interruption, original receipt, 100/100 and sign-out.")
