"""Exercise sign-out safety across real student portal tabs on disposable TLS."""
import re
import shutil
from urllib.parse import urlsplit

import pytest

from seat_browser import certificate_flag

from python_web_classroom import _grant_browser, _seat_login
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401
from test_python_lesson_export import PAGE, _stock_lab


def _replace_login(page, student, pin):
    # Use the second tab's real browser cookie jar. Keep focus on the first
    # tab so this tests the retry button, not automatic revalidation on focus.
    # No cookie or CSRF value leaves Chrome, even on an assertion failure.
    replaced = page.evaluate("""async ([student, password]) => {
        const before = (await (await fetch('/student/api/bootstrap')).json()).result;
        if (!before.authenticated || before.student.student_key !== '990003') return false;
        const response = await fetch('/student/api/login', {
            method: 'POST',
            body: new URLSearchParams({student_key: student, password, csrf: before.csrf})
        });
        if (!response.ok) return false;
        const after = (await response.json()).result;
        return after.authenticated && after.student.student_key === student &&
            Boolean(after.csrf) && after.csrf !== before.csrf;
    }""", [student, pin])
    assert replaced


def test_failed_logout_retry_preserves_replacement_session(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Provide a browser with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    _, proxy, session, _, _ = classroom_tls
    web, _, course, _, pins, _, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    portal = f"{origin}/app/student?course_key={course}"
    logout = origin + "/student/api/logout"
    bootstrap = origin + "/student/api/bootstrap"
    with sync_playwright() as pw, pw.chromium.launch(channel=channel, args=[certificate_flag(proxy, origin)]) as browser:
        # Matching the student number alone would still end a second login
        # by the same person. Repeat with a different student at the same PC.
        for replacement in ("990003", "990002"):
            with browser.new_context(locale="ko-KR", service_workers="block") as ctx:
                ctx.set_default_timeout(20_000)
                ctx.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda r: r.abort())
                errors, posts = [], []
                ctx.on("weberror", lambda _: errors.append("script error"))
                other = ctx.new_page()
                assert other.goto(portal).ok
                expect(other.locator("form input[name=student_key]")).to_be_visible()
                first = ctx.new_page()
                assert first.goto(portal).ok
                _seat_login(first, "990003", pins["990003"])
                first.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)
                first.route(logout, lambda r: r.abort("connectionreset"), times=1)
                first.get_by_role("button", name="로그아웃", exact=True).click()
                retry = first.get_by_role("button", name="로그아웃 다시 시도", exact=True)
                expect(retry).to_be_enabled()
                assert posts == [logout]

                _replace_login(other, replacement, pins[replacement])
                with first.expect_response(bootstrap) as check:
                    retry.click()
                assert check.value.ok and check.value.request.method == "GET"
                changed = first.get_by_test_id("logout-session-changed")
                expect(changed).to_be_visible()
                expect(retry).to_have_count(0)
                expect(first.get_by_test_id("student-shared-seat")).to_have_count(0)
                if replacement == "990002":
                    first.get_by_role("status").first.screenshot(path=tmp_path / "changed.png")
                for key in ("990003", "990002"):
                    expect(first.locator("body")).not_to_contain_text(key)

                other.bring_to_front()
                assert other.reload().ok
                expect(other.locator("header")).to_contain_text(replacement)
                assert other.evaluate("""async ([url, student]) => {
                    const response = await fetch(url);
                    return response.ok && (await response.json()).result.student_key === student;
                }""", [f"{origin}/student/api/course/{course}", replacement])
                assert posts == [logout] and not errors


def test_logout_warns_about_another_tabs_python_draft(classroom_tls, request, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Provide a browser with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    demo, proxy, session, instructor, base = classroom_tls
    web, _, course, _, pins, admin, _ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1"
    installed = admin.paths.root / "python-lab" / PAGE
    installed.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_stock_lab(tmp_path), installed)
    assignment = demo["publish"](instructor, base, course, admin)
    api = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    logout = origin + "/student/api/logout"
    draft = "print('private code in the first tab')"
    outside = re.compile("^(?!" + re.escape(origin + "/") + ")")
    errors, actions = [], []

    def observe(event):
        if event.method == "POST" and (event.url == logout or urlsplit(event.url).path.endswith("/submissions")):
            actions.append(urlsplit(event.url).path)

    with sync_playwright() as pw, pw.chromium.launch(channel=channel, args=[certificate_flag(proxy, origin)]) as browser:
        with browser.new_context(service_workers="block", locale="ko-KR") as staff:
            staff.route(outside, lambda r: r.abort())
            name, value = instructor.cookie.split("=", 1)
            staff.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            teacher = staff.new_page()
            assert teacher.goto(origin + base + "/assignments/" + assignment).ok
            _grant_browser(teacher, tmp_path)
            link = teacher.locator("[data-handoff-url]").input_value()
            assert link == f"{origin}/app/student?course_key={course}&assignment={assignment}"

        with browser.new_context(service_workers="block", locale="ko-KR") as ctx:
            ctx.set_default_timeout(20_000)
            ctx.route(outside, lambda r: r.abort())
            ctx.on("weberror", lambda _: errors.append("script error"))
            ctx.on("request", observe)
            first = ctx.new_page()
            assert first.goto(link).ok
            with first.expect_response(origin + "/student/api/privacy/dismiss") as dismissal:
                _seat_login(first, "990003", pins["990003"])
            assert dismissal.value.ok
            practice = first.get_by_test_id("practice-open")
            editor = first.get_by_test_id("practice-editor-code")
            practice.click()
            expect(editor).to_be_visible(timeout=45_000)
            editor.fill(draft)
            # Close only the dialog. The draft lives in the first tab even
            # when the editor is closed, before the peer tab has been opened.
            first.get_by_test_id("practice-editor-close").click()
            expect(practice).to_have_text("작성한 코드 이어서 실습")

            other = ctx.new_page()
            assert other.goto(link).ok
            expect(other.get_by_test_id("practice-open")).to_be_visible()
            sign_out = other.get_by_role("button", name="로그아웃", exact=True)
            review = other.get_by_test_id("logout-review")
            warning = review.get_by_test_id("logout-other-tab")
            sign_out.click()
            expect(review).to_be_visible()
            expect(warning).to_be_visible()
            expect(warning).to_contain_text("다른 탭")
            expect(review).not_to_contain_text(draft)
            review.screenshot(path=tmp_path / "review.png")
            review.get_by_role("button", name="계속 작업하기", exact=True).click()
            expect(review).to_have_count(0)
            assert not actions

            first.bring_to_front()
            practice.click()
            expect(editor).to_have_value(draft, timeout=45_000)
            # This time leave the editor open. The peer's confirmed logout
            # must remove the private editor as well as its background page.
            other.bring_to_front()
            sign_out.click()
            expect(warning).to_be_visible()
            with other.expect_response(logout) as result:
                review.get_by_test_id("confirm-logout").click()
            assert result.value.ok and result.value.json()["result"]["authenticated"] is False
            expect(other.locator("form input[name=student_key]")).to_be_visible()
            first.bring_to_front()
            expect(first.get_by_test_id("logout-other-session-ended")).to_be_visible()
            first.get_by_test_id("logout-other-session-ended").screenshot(path=tmp_path / "ended.png")
            expect(editor).to_have_count(0)
            expect(first.get_by_test_id("student-shared-seat")).to_have_count(0)
            for page in (first, other):
                for marker in (draft, "990003"):
                    expect(page.locator("body")).not_to_contain_text(marker)
                    assert page.evaluate("""marker => ![...document.querySelectorAll("input,textarea")]
                        .some(node => node.value.includes(marker))""", marker)
            assert first.evaluate("async url => (await fetch(url)).status", api) == 401
            assert actions == ["/student/api/logout"] and not errors
