"""Two pending OAuth consents in one Chrome profile. Only the provider is synthetic."""
from datetime import datetime, timedelta
import secrets
import time
from urllib.parse import urlencode, urlsplit

import pytest

from autograde.google_auth_web import CALLBACK, GoogleAuth
from autograde.google_membership import GoogleMembership
from autograde.google_provider import GoogleIdentity
from scripts.faculty_live import certificate_flag
from test_python_https_classroom import classroom_tls, faculty  # noqa: F401


_BINDINGS = {"student": "autograde_google_flow", "teacher": "autograde_google_classroom_flow"}
_HUB = "/instructor/google"
_EMAIL = "synthetic-tabs@gmail.com"


class _LocalConsent:
    def __init__(self, origin):
        self.origin = origin
        self.pending = {}
        self.exchanged = []
        self.token = secrets.token_urlsafe(24)

    def authorization_url(self, *, role, state, nonce, verifier):
        if role not in _BINDINGS or role in self.pending:
            raise ValueError("Unexpected authorization request")
        self.pending[role] = state, secrets.token_urlsafe(24), nonce, verifier
        # Park each tab on a real local page until the test completes consent.
        return self.origin + "/readyz"

    def complete(self, page, role):
        state, code, *_ = self.pending[role]
        try:
            response = page.goto(self.origin + CALLBACK + "?" + urlencode(dict(state=state, code=code)))
        except Exception:
            # Never include a callback URL in the test report.
            raise AssertionError("Local callback navigation failed") from None
        assert response and response.ok

    def exchange(self, *, role, code, nonce, verifier):
        _, expected, bound_nonce, bound_verifier = self.pending.pop(role)
        if (code, nonce, verifier) != (expected, bound_nonce, bound_verifier):
            raise ValueError("Unexpected consent binding")
        self.exchanged.append(role)
        if role == "teacher":
            return GoogleIdentity("synthetic-faculty", "synthetic-faculty@gmail.com", self.token)
        return GoogleIdentity("synthetic-student", _EMAIL)

    def courses(self, token):
        if token != self.token:
            raise ValueError("Unexpected Classroom grant")
        return [{"id": "102", "name": "모의 수업", "section": "02"}]


def _check_scope(context, origin, roles):
    names = set(_BINDINGS.values())
    expected = {_BINDINGS[role] for role in roles}
    items = [c for c in context.cookies(origin + CALLBACK) if c["name"] in names]
    actual = {c["name"] for c in items}
    assert actual == expected
    assert len(items) == len(expected)
    assert all(c["path"] == CALLBACK and c["secure"] and c["httpOnly"] and c["sameSite"] == "Lax"
               for c in items)
    for path in ("/student/api/session", _HUB):
        visible = {c["name"] for c in context.cookies(origin + path)}
        assert not names.intersection(visible)


@pytest.mark.parametrize("first", ["teacher", "student"])
def test_two_google_tabs(classroom_tls, request, first, tmp_path):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Select local Chrome with --python-editor-browser")
    from playwright.sync_api import expect, sync_playwright

    _, proxy, session, instructor, _ = classroom_tls
    web, _, course, *_ = session
    origin = web.public_base_url
    assert urlsplit(origin).hostname == "127.0.0.1" and urlsplit(origin).scheme == "https"
    consent = _LocalConsent(origin)
    portal = web.facade
    portal.google = portal.instructor.google = GoogleAuth(portal, consent)
    roster = GoogleMembership(portal.members.store.state)
    csv = f"student_key,email\n990004,{_EMAIL}\n".encode()
    change = roster.preview_csv(course, csv, actor="faculty")
    roster.apply_csv(course, change["change_id"], actor="faculty")

    with sync_playwright() as pw, pw.chromium.launch(
            channel=channel, headless=True, chromium_sandbox=True,
            args=[certificate_flag(proxy), "--no-proxy-server"]) as browser:
        context = browser.new_context(service_workers="block", locale="ko-KR")
        context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        context.set_default_timeout(15_000)
        errors = []
        context.on("weberror", lambda _: errors.append("script"))
        context.on("response", lambda r: errors.append(r.status) if r.status >= 500 else None)
        name, value = instructor.cookie.split("=", 1)
        context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
        student, teacher = context.new_page(), context.new_page()
        tabs = {"teacher": teacher, "student": student}
        assert student.goto(origin + "/app/student").ok
        student.get_by_role("link", name="Google 계정으로 계속").click()
        student.wait_for_url(origin + "/readyz")
        _check_scope(context, origin, ["student"])
        assert teacher.goto(origin + _HUB).ok
        teacher.locator('form[action="/instructor/google/connect"] button').click()
        teacher.wait_for_url(origin + "/readyz")
        _check_scope(context, origin, tabs)

        second = "student" if first == "teacher" else "teacher"
        before = time.time()
        consent.complete(tabs[first], first)
        _check_scope(context, origin, [second])
        consent.complete(tabs[second], second)
        _check_scope(context, origin, [])
        assert consent.exchanged == [first, second] and not consent.pending
        assert teacher.goto(origin + _HUB).ok
        expect(teacher.locator('select[name="classroom_id"] option[value="102"]')).to_contain_text("모의 수업")
        # The ephemeral CA is pinned to Chrome, not Playwright's separate
        # Node HTTP client. Keep the requests in the authenticated page.
        def enrolled():
            return student.evaluate("""async course => {
                const boot = await fetch('/student/api/bootstrap', {cache: 'no-store'});
                if (!boot.ok) return false;
                const member = (await boot.json()).result.student;
                if (member?.login_provider !== 'google' || member.student_key !== '990004') return false;
                const data = await fetch('/student/api/course/' + encodeURIComponent(course), {cache: 'no-store'});
                return data.ok && (await data.json()).ok;
            }""", course)

        assert enrolled()
        panel = teacher.locator("[data-classroom-connection]")
        button = panel.get_by_role("button", name="Classroom 조회 종료")
        expect(panel).to_contain_text("한국 시간")
        clock = panel.locator("time")
        until = datetime.fromisoformat(clock.get_attribute("datetime"))
        assert until.utcoffset() == timedelta(hours=9)
        assert before + 599 <= until.timestamp() <= time.time() + 600
        assert clock.inner_text().endswith(until.strftime("%H:%M:%S"))
        for width, theme in ((320, "light"), (390, "dark"), (1280, "light")):
            teacher.set_viewport_size({"width": width, "height": 840})
            teacher.emulate_media(color_scheme=theme)
            expect(button).to_be_visible()
            assert panel.evaluate("""p => p.scrollWidth <= p.clientWidth + 1 &&
                document.documentElement.scrollWidth <= innerWidth + 1 &&
                p.querySelector('button').getBoundingClientRect().height >= 44""")
            if first == "student" and width == 390:
                panel.screenshot(path=tmp_path / "classroom-control.png", animations="disabled")
        if first == "student":
            with teacher.expect_response(origin + _HUB + "/disconnect") as ended:
                button.click()
            assert ended.value.status == 200
            expect(teacher.locator("body")).to_contain_text("Classroom 조회를 종료했습니다")
            assert teacher.goto(origin + _HUB).ok
            expect(panel).to_have_count(0)
            expect(teacher.locator('form[action="/instructor/google/connect"] button')).to_be_visible()
            assert enrolled()
        # Signing out in the teacher tab retires the Classroom grant and
        # leaves the independent student login available.
        assert teacher.goto(origin + "/instructor/account").ok
        with teacher.expect_response(origin + "/instructor/logout") as sent:
            teacher.locator('form[action="/instructor/logout"]:not(.ag-logout) button').click()
        assert sent.value.status == 303
        assert enrolled()
        assert teacher.goto(origin + _HUB).ok
        assert urlsplit(teacher.url).path == "/instructor/login"
        assert not errors
        context.close()
