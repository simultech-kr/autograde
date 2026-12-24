"""Opt-in seat handoff on an installed, synthetic loopback classroom.

Keep this separate from the versioned acceptance payload. A tab close and a
successful server logout have different outcomes in one Chrome cookie jar.
"""
import os

import pytest

import python_web_classroom as classroom
import test_python_institution_install as installation
from test_institution_table_browser import _teacher_page


def _exercise(ctx, origin, course, assignment, pin_a, pin_b, warning):
    from playwright.sync_api import expect

    url = f"{origin}/app/student?course_key={course}&assignment={assignment}"
    api = f"{origin}/student/api/course/{course}/assignments/{assignment}"
    login = "form input[name=student_key]"
    draft = "print('seat A unsent code 990002')"
    stdin = "seat A private input"
    errors, restores = [], []
    ctx.set_default_timeout(20_000)
    ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
    ctx.on("weberror", lambda _: errors.append("script error"))
    ctx.on("response", lambda response: errors.append(response.status) if response.status >= 500 else None)
    ctx.on("request", lambda request: errors.append("unexpected submission")
           if request.method == "POST" and request.url.endswith("/submissions") else None)
    ctx.add_init_script("addEventListener('pageshow', event => { window.seatRestore = event.persisted; });")

    def clean(page):
        for marker in (draft, stdin):
            # React textarea values are not necessarily serialized in page.content().
            assert marker not in page.content()
            assert not page.evaluate("""marker => [...document.querySelectorAll("textarea,input")].some(
                node => node.value.includes(marker))""", marker)
        assert page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")

    def active(page, key):
        expect(page.get_by_test_id("practice-open")).to_be_visible()
        if warning:
            notice = page.get_by_test_id("student-shared-seat")
            expect(notice).to_be_visible()
            expect(notice).to_contain_text("탭을 닫아도")
            expect(notice).to_contain_text("로그아웃")
        # Use Chrome's pinned temporary TLS certificate, including the live
        # cookie jar. Node's separate API client does not inherit the SPKI.
        assert page.evaluate("async url => (await (await fetch(url)).json()).result.student_key", api) == key

    def anonymous(page):
        expect(page.locator(login)).to_be_visible()
        expect(page.get_by_role("button", name="로그아웃", exact=True)).to_have_count(0)
        expect(page.get_by_test_id("practice-editor-code")).to_have_count(0)
        expect(page.get_by_test_id("student-shared-seat")).to_have_count(0)
        # An extra anonymous bootstrap would rotate the CSRF token under
        # the login form. Probe the course resource without changing cookies.
        assert page.evaluate("async url => (await fetch(url)).status", api) == 401
        assert all(key not in page.locator("body").inner_text() for key in ("990002", "990003"))
        clean(page)

    def logout(page):
        with page.expect_response(origin + "/student/api/logout") as event:
            page.get_by_role("button", name="로그아웃", exact=True).click()
        assert event.value.request.method == "POST" and event.value.ok
        assert event.value.json()["result"]["authenticated"] is False
        anonymous(page)

    def edit(page, *, mark):
        page.get_by_test_id("practice-open").click()
        editor = page.get_by_test_id("practice-editor-code")
        expect(editor).to_be_visible(timeout=45_000)
        starter = editor.input_value()
        assert starter and draft not in starter
        if mark:
            editor.fill(draft)
            page.get_by_test_id("practice-editor-custom").click()
            page.get_by_test_id("practice-editor-input").fill(stdin)
        else:
            clean(page)
        return starter

    first = ctx.new_page()
    assert first.goto(url).ok
    classroom._seat_login(first, "990002", pin_a)
    active(first, "990002")
    starter = edit(first, mark=True)
    first.close()
    # No clear_cookies(), new context, logout or clock adjustment. The new tab
    # must be treated as an occupied seat until explicit logout or real expiry.
    page = ctx.new_page()
    assert page.goto(url).ok
    active(page, "990002")
    clean(page)
    assert edit(page, mark=True) == starter
    print("Seat A · tab close cleared local edits but retained authenticated access; logout required", flush=True)
    print("Shared PC warning · " + ("visible" if warning else "older installer without notice"), flush=True)

    # Cross-document navigation creates real history entries while the editor
    # is open. Do not manufacture pageshow or assume Chrome used its BFCache.
    assert page.goto(origin + "/app/student").ok
    logout(page)
    for navigate in (page.go_back, page.go_forward, page.go_back):
        navigate()
        anonymous(page)
        restores.append(page.evaluate("window.seatRestore === true"))
    assert page.url == url
    print(f"Logout · Back/Forward/Back anonymous, course 401, persisted pages {sum(restores)}/3", flush=True)

    classroom._seat_login(page, "990003", pin_b)
    active(page, "990003")
    assert "990002" not in page.locator("body").inner_text()
    assert edit(page, mark=False) == starter
    page.get_by_test_id("practice-editor-close").click()
    logout(page)
    assert not errors
    print("Seat B · same browser profile, fresh starter, no prior draft or stdin, explicit logout 401", flush=True)


def test_portal_seat_turnover(request, isolated_image, monkeypatch, tmp_path):
    option = request.config.getoption
    if os.getenv("AUTOGRADE_SEAT_TURNOVER") != "1" or not option("--rehearse-institution-install"):
        pytest.skip("Set AUTOGRADE_SEAT_TURNOVER=1 for a disposable seat handoff")
    if option("--python-editor-browser") != "chrome" or not option("--candidate-archive") or not option("--candidate-sha256"):
        pytest.skip("Supply Chrome, the verified institution kit and its independent SHA-256")
    if any(option(key) for key in ("--upgrade-from-archive", "--upgrade-from-sha256",
                                   "--institution-class-size", "--institution-web-class-size")):
        pytest.skip("Run separately from upgrade and load tests")

    original = classroom.rehearse
    completed = []

    def with_turnover(config, root, teacher, portal, course, assignment, code, pin, check_zip, check_files,
                      enroll_inline, *, renew):
        assert enroll_inline is not None
        seats = []

        def enroll():
            seats.append(enroll_inline())
            return seats[-1]

        original(config, root, teacher, portal, course, assignment, code, pin, check_zip, check_files,
                 enroll, renew=renew)
        pin_b, = seats
        base = f"/courses/{course}/instructor"
        origin = portal.server.public_base_url
        marker = root / "source/web/src/features/student/StudentPortal.tsx"
        warning = b'student-shared-seat' in marker.read_bytes()
        # The normal rehearsal finishes with both student permissions off.
        with _teacher_page(teacher, root, portal.server, base) as owner:
            assert owner.goto(origin + base + "/assignments/" + assignment).ok
            classroom._grant_browser(owner, tmp_path)
            with owner.context.browser.new_context(locale="ko-KR", service_workers="block") as ctx:
                _exercise(ctx, origin, course, assignment, pin, pin_b, warning)
            for control in ("web-submission", "practice-sharing"):
                owner.bring_to_front()
                form = owner.get_by_test_id(control)
                form.get_by_role("button").click()
                assert form.locator('[name="state"]').input_value() == "on"
        completed.append(True)

    monkeypatch.setattr(classroom, "rehearse", with_turnover)
    installation.test_python_institution_from_clean_archive(request, isolated_image, tmp_path)
    assert completed == [True]
