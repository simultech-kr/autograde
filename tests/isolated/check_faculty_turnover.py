"""Verify teacher tab privacy against an isolated, real Next + ASGI + Nginx class.

Create one synthetic class on loopback only. Run with the real pinned local Docker
grader. No account, student, URL, form field, clipboard, or auth material is
written to the evidence folder. The only screenshots are of privacy curtains.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / d) for d in ("src", "scripts", "tests/isolated")]
from check_first_course import NUMBER, create_class, publish
from demo_python_class import seed_members
from faculty_live import IMAGE, certificate_flag
from first_course_server import first_course_server


def isolated(browser, server, failures):
    ctx = browser.new_context(base_url=server.origin, locale="ko-KR", service_workers="block",
                              viewport={"width": 1366, "height": 880})
    ctx.set_default_timeout(10_000)
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(server.origin + "/") else r.abort())
    ctx.on("weberror", lambda _: failures.append("script"))
    ctx.on("response", lambda r: failures.append("server") if r.status >= 500 else None)
    return ctx


def tab(ctx):
    # Playwright normally fakes focus on every page simultaneously. Use the
    # browser's actual focus changes. Do not dispatch synthetic blur events.
    page = ctx.new_page()
    page.bring_to_front()
    assert page.evaluate("document.hasFocus()")
    return page


def prepare(owner, student, server):
    base, codes = create_class(owner, server)
    course = base.split("/")[2]
    assert owner.goto(base + "/settings").ok
    status = owner.locator("#course-status")
    status.locator("[name=confirm]").check()
    status.get_by_role("button", name="수업 운영 시작").click()
    expect(owner.get_by_test_id("course-start")).to_be_visible()
    pin = secrets.token_urlsafe(24)
    seed_members(server.state, course, {NUMBER: pin})
    assert owner.goto(base).ok
    with TemporaryDirectory() as temp:
        assignment = publish(owner, base, Path(temp))
    assert owner.goto(base + "/settings").ok
    panel = owner.locator("#results-screen")
    panel.locator("[name=confirm]").check()
    panel.get_by_role("button", name="이 분반 연결").click()
    expect(panel).to_contain_text("새 결과 화면에 연결됨")
    print("Ready: local HTTPS, personal MFA, active class and published assignment", flush=True)

    student.bring_to_front()
    assert student.goto(f"/app/student?course_key={course}&assignment={assignment}").ok
    form = student.locator("form:has([name=student_key])")
    form.locator("[name=student_key]").fill(NUMBER)
    form.locator("[name=password]").fill(pin)
    form.locator("button").click()
    student.get_by_role("button", name="나중에 선택", exact=True).click()
    task = student.locator(f'article[data-assignment="{assignment}"]').get_by_test_id
    task("practice-open").click()
    task("practice-editor-code").fill("x, y = map(int, input().split())\nprint(x + y)\n")
    task("practice-editor-use").click()
    task("web-submission-confirm").check()
    with student.expect_response("**/assignments/" + assignment + "/submissions") as response:
        task("web-submission-send").click()
    assert response.value.status == 202
    score = student.locator(f'article[data-score-assignment="{assignment}"] dd').first
    expect(score).to_have_text("100 / 100점", timeout=60_000)
    student.close()
    owner.bring_to_front()
    print("Ready: real graded student submission", flush=True)
    return base, f"?course_key={course}&assignment_id={assignment}", codes


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    os.umask(0o077)
    parser = ArgumentParser()
    parser.add_argument("--web", type=Path, required=True)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(mode=0o700)
    node_version = subprocess.check_output(["node", "--version"], text=True, timeout=10).strip()
    failures = []
    with first_course_server(args.web, IMAGE, lab=args.lab) as server, sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome", chromium_sandbox=True,
                args=[certificate_flag(server.proxy), "--no-proxy-server"]) as browser:
            with isolated(browser, server, failures) as teachers, isolated(browser, server, failures) as learners:
                student = learners.new_page()
                owner = tab(teachers)
                base, query, codes = prepare(owner, student, server)
                report = run(owner, base, query, server, codes, args.out)
                report.update(chrome=browser.version)
                assert not failures
    assert not server.paths.root.exists()
    report.update(node=node_version, python=sys.version.split()[0],
                  synthetic=True, local_nginx_https=True, physical_seats=False, asgi=True,
                  private_state_removed=True, mfa=True, official_grade=True,
                  browser_errors=0, server_errors=0, temporary_server_removed=True)
    (args.out / "checks.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (args.out / "SHA256SUMS").write_text("".join(
        f"{sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in sorted(args.out.iterdir())))
    print("PASS: multi-page instructor session, reconnect and change of login")


STATUS = "**/instructor/session/status"
CURTAIN = "body > dialog[data-faculty-curtain]"
LOGOUT = "details.ag-utility button[data-faculty-logout]"


def guard(page):
    expect(page.locator(CURTAIN)).to_have_count(1)
    expect(page.locator(LOGOUT)).to_have_count(1)
    page.context.new_cdp_session(page).send("Emulation.setFocusEmulationEnabled", {"enabled": False})


def clear(page):
    expect(page.locator("html[data-faculty-guard]")).to_have_count(0)
    expect(page.locator(CURTAIN)).not_to_be_visible()


def covered(page, mode):
    expect(page.locator("html")).to_have_attribute("data-faculty-guard", mode)
    expect(page.locator(CURTAIN)).to_be_visible()
    # In Chromium a repeated Escape can produce a non-cancellable dialog
    # event. A dismissible second modal here would hide the only recovery action.
    expect(page).to_have_title("로그인 확인 · Autograde")
    for _ in range(3):
        page.keyboard.press("Escape")
    obstructions = page.evaluate("""() => {
        const pane = document.querySelector('body > dialog[data-faculty-curtain]');
        if (!pane.matches(':modal')) return ['no modal'];
        return [...document.body.querySelectorAll(
          'header,main,nav,dialog,input,textarea,button,td,a,select')].filter(
          el => !pane.contains(el) && el.checkVisibility({visibilityProperty:true}))
          .map(el=>[el.tagName,el.className,el.matches(':modal')]);
    }""")
    assert not obstructions, (mode, obstructions[:5])


def ended(page):
    covered(page, "ended")
    expect(page.locator("[data-faculty-entry]")).to_have_attribute("href", "/instructor/login")
    expect(page.locator("main,header,form,input,textarea,[data-faculty-scope]")).to_have_count(0)
    assert NUMBER not in page.content()
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def capture(page, mode, out):
    for width, scheme in ((375, "dark"), (1366, "light")):
        page.set_viewport_size({"width": width, "height": 810})
        page.emulate_media(color_scheme=scheme)
        covered(page, mode)
        assert page.locator(CURTAIN).evaluate("""dlg => {
            const r = dlg.getBoundingClientRect();
            return document.documentElement.scrollWidth <= innerWidth &&
                r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight &&
                dlg.scrollWidth <= dlg.clientWidth + 1;
        }""")
        page.screenshot(path=out / f"{mode}-{width}.png", animations="disabled")
    page.set_viewport_size({"width": 1366, "height": 880})


def delay_check(page):
    assert not page.evaluate("document.hasFocus()")
    held = []

    def hold(r):
        if r.request.method == "GET":
            held.append(r)
        else:
            r.continue_()

    page.route(STATUS, hold)
    with page.expect_request(lambda r: r.url.endswith(STATUS[2:]) and r.method == "GET"):
        page.bring_to_front()
    covered(page, "checking")
    assert held
    for route in held:
        route.continue_()
    clear(page)
    page.unroute(STATUS, hold)


def logout(page):
    summary = page.locator("details.ag-utility > summary")
    expect(summary).to_have_text("계정·포털")
    summary.click()
    expect(page.locator("details.ag-utility a[href='/instructor/account']")).to_have_text("내 계정")
    expect(page.locator(LOGOUT)).to_have_text("로그아웃")
    assert page.locator(LOGOUT).evaluate("""button => {
        const box = button.getBoundingClientRect();
        const account = button.closest('details').querySelector('a[href="/instructor/account"]');
        return box.height >= 44 && box.top >= account.getBoundingClientRect().bottom - 1 &&
          box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight;
    }""")
    with page.expect_response(lambda r: r.url.endswith("/instructor/logout")
                              and r.request.method == "POST") as event:
        page.locator(LOGOUT).click()
    assert event.value.status == 303
    expect(page.locator('form[action="/instructor/login"]')).to_be_visible()


def login(page, server, codes):
    form = page.locator('form[action="/instructor/login"]')
    form.locator("[name=username]").fill(server.admin_user)
    form.locator("[name=password]").fill(server.admin_password)
    form.locator("[name=factor]").fill(next(codes))
    form.locator("button").click()
    expect(page).to_have_url(server.origin + "/instructor")


def run(owner, base, query, server, codes, out):
    ctx = owner.context
    results = owner
    assert results.goto("/app" + query).ok
    row = results.get_by_test_id("result-row").first
    expect(row).to_contain_text(NUMBER)
    guard(results)
    toggle = results.get_by_test_id("poll-toggle")
    toggle.uncheck()
    search = results.get_by_test_id("student-search")
    search.fill(NUMBER)

    room = tab(ctx)
    assert room.goto("/app/classroom" + query).ok
    guard(room)
    room.locator(f'button[data-student="{NUMBER}"]').click()
    detail = room.locator('dialog[open]:not([data-faculty-curtain])')
    expect(detail).to_contain_text(NUMBER)

    roster = tab(ctx)
    assert roster.goto(base + "/students").ok
    guard(roster)
    roster_filter = roster.locator('input[name="q"]').first
    roster_filter.fill(NUMBER)
    expect(roster.locator(".student-roster-product")).to_contain_text(NUMBER)
    account = tab(ctx)
    assert account.goto("/instructor/account").ok
    guard(account)
    expect(account.locator("main form[action='/instructor/logout']")).to_have_count(1)
    account_input = account.locator("form[action$='/password'] input[name=current_password]")
    account_input.fill("not-a-credential")
    print("Ready: results paused, classroom modal, roster filter, account", flush=True)

    delay_check(results)
    expect(toggle).not_to_be_checked()
    expect(search).to_have_value(NUMBER)
    expect(row).to_contain_text(NUMBER)
    delay_check(room)
    expect(detail).to_be_visible()
    expect(detail).to_contain_text(NUMBER)
    delay_check(roster)
    expect(roster_filter).to_have_value(NUMBER)
    delay_check(account)
    expect(account_input).to_have_value("not-a-credential")
    print("PASS: delayed status responses mask and restore all four views", flush=True)

    # Chrome's offline switch affects all pages sharing this seat. An open
    # native modal must not remain above the curtain, not even during retry.
    ctx.set_offline(True)
    try:
        room.bring_to_front()
        covered(room, "offline")
        capture(room, "offline", out)
        with room.expect_request(STATUS):
            room.locator("[data-faculty-retry]").click()
        covered(room, "offline")
    finally:
        ctx.set_offline(False)
    clear(room)
    expect(detail).to_be_visible()
    expect(detail).to_contain_text(NUMBER)
    print("PASS: classroom modal during offline return and reconnect", flush=True)

    # Keep one old tab unable to reach status until the *same account* has
    # signed in again. A 200 reply alone cannot authorize its previous DOM.
    roster.route(STATUS, lambda route: route.abort("internetdisconnected"))
    roster.bring_to_front()
    covered(roster, "offline")
    account.bring_to_front()
    clear(account)
    logout(account)
    ended(results)
    ended(room)
    covered(roster, "offline")
    capture(results, "ended", out)
    print("PASS: logout from HTML cleared both Next views", flush=True)

    login(account, server, codes)
    roster.unroute(STATUS)
    with roster.expect_response(STATUS) as state:
        roster.locator("[data-faculty-retry]").click()
    assert state.value.status == 200
    ended(roster)
    ended(results)
    ended(room)
    print("PASS: same account, different login rejected", flush=True)

    account.bring_to_front()
    assert account.goto("/instructor/account").ok
    guard(account)
    fresh = tab(ctx)
    assert fresh.goto("/app" + query).ok
    expect(fresh.get_by_test_id("result-row").first).to_contain_text(NUMBER)
    guard(fresh)
    fresh.set_viewport_size({"width": 375, "height": 810})
    logout(fresh)
    ended(account)
    fresh.go_back()
    expect(fresh.locator("html[data-faculty-guard=ended], [data-testid=auth-entry]").first).to_be_visible()
    expect(fresh.get_by_test_id("result-row")).to_have_count(0)
    return dict(pages=["results", "classroom", "students", "account"],
                focus="Chrome foreground transitions with focus emulation disabled",
                delayed_status_returns=4, hidden_under_curtain=True,
                paused_results=True, classroom_dialog=True, roster_filter=True,
                login_control_desktop_and_phone=True, repeated_escape_covered=True,
                shielded_page_titles=True,
                offline_retry=True, online_recovery=True, logout_from_html=True,
                logout_from_next=True, same_account_new_scope_refused=True,
                history_after_logout=True, widths=[375, 1366], themes=["dark", "light"])


if __name__ == "__main__":
    main()
