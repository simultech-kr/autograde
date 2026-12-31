"""Presenter-only bridge between an isolated Mac desk and normal HTTPS course pages."""
from __future__ import annotations

from pathlib import Path
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlsplit

LIMIT = 30 * 60


def _controller():
    nonce = secrets.token_urlsafe(24)
    html = Path(__file__).with_name("quiz-desk.html").read_text(encoding="utf-8")
    return dict(content_type="text/html; charset=utf-8", headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                                   "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    }, body=html.replace("DESK_NONCE", nonce))


def _status(state, row):
    if not row or not row.submission_count:
        return "미제출"
    if row.latest_state in ("rejected", "infra_failed", "assessment_failed"):
        return "접수·채점 확인 필요"
    if row.latest_published_at is None or row.latest_score is None:
        return f"{row.submission_count}차 접수 · 결과 대기"
    prior = state.get_bundle_previous_best(row.latest_submission_id)
    text = f"{row.submission_count}차 {row.latest_score:g}점"
    return text if prior is None else text + f" · 이전 최고 {prior['score']:g}점"


def snapshot(admin, course, seats, keys):
    """Only current releases are navigable. Use the portal's actual permission rules."""
    from autograde.python_lab_sharing import shared_release_ids
    from autograde.python_web_policy import release_revisions

    drafts = admin.list_drafts(course)
    private = sum(not d["published_assignment_id"] for d in drafts)
    current = [dict(assignment_id=d["published_assignment_id"], title=d["title"],
                    environment_package="python-3.12", due_at=d.get("release_due_at"))
               for d in drafts if d["published_assignment_id"] and d["visibility"] == "open"]
    if not current:
        keys.clear()
        return dict(drafts=private, lessons=[]), {}
    shared = shared_release_ids(admin, course, current)
    web = release_revisions(admin, course, current)
    rows = {(r.assignment_id, r.student_key): r for r in admin.state.list_bundle_dashboard_rows(course_key=course)}
    choices, visible, lessons = {}, {}, []
    for task in current:
        aid = task["assignment_id"]
        key = keys.get(aid) or secrets.token_hex(12)
        visible[aid] = key
        if aid in web:
            choices[key] = aid
        scores = {name: _status(admin.state, rows.get((aid, number))) for name, number in seats.items()}
        lessons.append(dict(key=key, title=task["title"], web=aid in web, practice=aid in shared, **scores))
    keys.clear()
    keys.update(visible)
    return dict(drafts=private, lessons=lessons), choices


class QuizDesk:
    def __init__(self, browser, session, seats, *, checking=False):
        self.origin, _, self.course, self.admin, self.login = session
        if not re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", self.origin):
            raise ValueError("로컬 임시 수업만 열 수 있습니다.")
        self.browser, self.seats, self.checking = browser, seats, checking
        self.roles, self.views, self.keys = {}, {}, {}
        self.errors = []
        self.closed = False
        self.deadline, self.wall = time.monotonic() + LIMIT, time.time() + LIMIT
        self.address = self.origin + "/__quiz_desk"
        self.controller = self.context()
        self.controller.route("**/*", lambda r: r.fulfill(**_controller())
                              if r.request.method == "GET" and r.request.url == self.address else r.abort())
        self.control = self.controller.new_page()
        self.control.on("close", self.finish)
        self.control.expose_binding("facultyAction", self.action)
        self.control.goto(self.address)
        self.control.locator("#teacher").wait_for()

    def context(self):
        ctx = self.browser.new_context(locale="ko-KR", timezone_id="Asia/Seoul",
                                       service_workers="block", no_viewport=not self.checking)
        ctx.set_default_timeout(15_000)
        ctx.route_web_socket("**/*", lambda ws: ws.close())
        ctx.on("weberror", lambda _: self.errors.append("browser"))
        return ctx

    def remaining(self):
        return max(0, int(min(self.deadline - time.monotonic(), self.wall - time.time()) + .999))

    def finish(self, *_):
        self.closed = True

    def finished(self):
        return self.closed or not self.remaining() or self.control.is_closed()

    def action(self, source, command):
        # This is not a URL bridge. Reject callbacks from any role, nested frame or other document.
        if (self.finished() or source.get("page") is not self.control or source.get("frame") is not self.control.main_frame
                or self.control.url != self.address or not isinstance(command, str) or len(command) > 40):
            return {"ok": False}
        try:
            if command == "end":
                self.finish()
            elif command in ("teacher", "results"):
                self.open_role(command)
            elif command == "progress" or re.fullmatch("[ab]:[0-9a-f]{24}", command):
                info, choices = snapshot(self.admin, self.course, self.seats, self.keys)
                if command == "progress":
                    return dict(ok=True, remaining=self.remaining(), **info)
                role, key = command.split(":")
                if key not in choices:
                    return dict(ok=False, message="학생 공개 상태와 브라우저 제출 허용을 다시 확인하세요.")
                self.open_role(role, choices[key])
            else:
                return {"ok": False}
            return {"ok": True}
        except Exception:
            if self.checking:
                raise
            return dict(ok=False, message="임시 수업을 확인하지 못했습니다. 잠시 후 다시 시도하세요.")

    def open_role(self, command, aid=None):
        role = "teacher" if command == "results" else command
        base = f"/courses/{self.course}/instructor"
        if role in self.seats:
            path = "/app/student?" + urlencode(dict(course_key=self.course, assignment=aid))
        elif command == "results":
            path = base + "/semester-results"
        else:
            path = base + "/assignments/import-term#examples"
        target = self.origin + path
        ctx = self.roles.get(role)
        if not ctx or not ctx.pages:
            if ctx:
                ctx.close()
            ctx = self.context()
            self.roles[role] = ctx
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(self.origin + "/") else r.abort())
            ctx.on("response", lambda r: self.errors.append((role, r.status)) if r.status >= 500 else None)
            ctx.add_cookies([self.login(role)])
        slot = (command, aid)
        page = self.views.get(slot)
        if page and not page.is_closed() and page.url.startswith(self.origin + "/"):
            where = urlsplit(page.url)
            if (where.path == "/instructor/login" or
                    (role in self.seats and page.locator("form input[name=student_key]").is_visible())):
                ctx.add_cookies([self.login(role)])
            elif command == "results" and page.url == target:
                page.reload()
                page.bring_to_front()
                return
            elif command == "teacher" or (aid and parse_qs(where.query).get("assignment") == [aid]):
                page.bring_to_front()
                return
        # Changing exercises or opening results must not navigate away from a draft.
        page = ctx.new_page()
        try:
            response = page.goto(target)
            if not response or not response.ok or page.url != target:
                raise ValueError("포털 주소를 확인하세요.")
            page.bring_to_front()
            self.views[slot] = page
        except Exception:
            page.close()
            raise


def present(live, temp, commands, checkpoint, progress, wait, *, checking):
    from live_supervisor import _command
    from playwright.sync_api import sync_playwright

    if _command(commands) == "finish":
        return
    with live.class_server(temp) as session:
        if _command(commands) == "finish":
            return
        checkpoint("BROWSER")
        with sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=checking, chromium_sandbox=True, timeout=15_000,
            args=[live.certificate_flag(session[1]), "--no-proxy-server"],
            handle_sigint=False, handle_sighup=False, handle_sigterm=False,
        ) as browser:
            checkpoint("PREVIEW")
            desk = QuizDesk(browser, session, live.SEATS, checking=checking)
            wait(browser, desk.controller, desk.origin, commands, progress, checking=checking, finished=desk.finished)
