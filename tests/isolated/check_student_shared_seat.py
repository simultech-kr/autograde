"""Run the two student portals together on loopback with synthetic students only."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

from check_portal_maintenance import ROOT, port, run
from check_student_handoff import profile, sign_in, switch

COURSE = "/courses/come2201/"
SEAT = "main[data-seat]"
LOGOUT = 'form[action$="/logout"] button'


def old_page(ctx, base, path):
    tab = ctx.new_page()
    assert tab.goto(base + path).ok
    expect(tab.locator(SEAT)).to_be_visible()
    return tab


def password(tab, base, number=1):
    login(tab, base, f"2026000{number}", f"synthetic portal password {number}")


def login(tab, base, student, secret):
    tab.goto(base + "/student/login")
    tab.locator("[name=student_key]").fill(student)
    tab.locator("[name=password]").fill(secret)
    tab.locator("form button").first.click()
    # The HTML arrives before the session probe. Do not advance the browser
    # clock while it is still waiting for an actual HTTP response.
    expect(tab.locator(SEAT)).to_be_visible()
    expect(tab.locator(SEAT)).to_contain_text(student)


def hidden(tab):
    expect(tab.locator(SEAT)).to_be_hidden()
    expect(tab.locator("[data-seat-panel]")).to_be_visible()
    expect(tab.locator("dialog[open]")).to_have_count(0)


def ended(tab):
    expect(tab.locator("#seat-title")).to_contain_text("종료")
    hidden(tab)
    expect(tab.locator("main > *")).to_have_count(0)
    assert not tab.locator("input, textarea, #claim-code").count()
    assert all(value not in tab.locator("body").inner_text() for value in (
        "20260001", "20260002", "중간고사", "OTHER_STUDENT", "Observer 패턴"))


def test_return(ctx, base, output):
    account = ctx.new_page()
    password(account, base)
    score = old_page(ctx, base, COURSE + "results")
    expect(score.locator("main")).to_contain_text("중간고사")
    expect(score.locator("[data-privacy-prompt]")).to_be_visible()
    score.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
    hidden(score)
    score.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
    expect(score.locator("[data-privacy-prompt]")).to_be_visible()
    with score.expect_response("**/privacy/dismiss") as reply:
        score.locator("[data-privacy-later]").click()
    assert reply.value.ok
    materials = old_page(ctx, base, COURSE + "materials")
    expect(materials.locator("main")).to_contain_text("Observer 패턴")
    code = old_page(ctx, base, COURSE + "assignments")
    code.locator("label.assignment-choice input").first.check()
    code.locator(".claim-action button").click()
    receipt = code.locator("#claim-code")
    expect(receipt).to_be_visible()
    before = receipt.inner_text()
    switch(code, materials)
    hidden(code)
    switch(materials, code)
    expect(receipt).to_be_visible()
    assert before and before == receipt.inner_text()
    account.evaluate("dispatchEvent(new Event('blur'))")
    hidden(account)
    account.route("**/student/api/session", lambda r: r.abort())
    account.evaluate("dispatchEvent(new Event('focus'))")
    expect(account.locator("[data-seat-retry]")).to_be_visible()
    hidden(account)
    account.set_viewport_size({"width": 320, "height": 640})
    account.emulate_media(color_scheme="dark")
    assert account.evaluate("document.documentElement.scrollWidth <= innerWidth")
    account.screenshot(path=output / "offline.png")
    account.unroute("**/student/api/session")
    account.locator("[data-seat-retry]").click()
    expect(account.locator(SEAT)).to_be_visible()
    with account.expect_response("**/student/api/session") as check:
        account.evaluate("""() => {for(const type of ['blur','focus','blur','focus']) dispatchEvent(new Event(type))}""")
    assert check.value.ok
    expect(account.locator(SEAT)).to_be_visible()
    peer = ctx.new_page()
    peer.goto(base + "/app/student")
    peer.get_by_role("button", name="로그아웃", exact=True).click()
    expect(peer.locator("[name=password]")).to_be_visible()
    for tab in (account, code, score, materials):
        ended(tab)
    score.screenshot(path=output / "ended.png")
    assert before not in code.content()
    sign_in(peer, 2)
    switch(peer, score)
    ended(score)
    return ["private-dialog-restore", "receipt-after-switch", "offline-retry", "rapid-switch",
            "next-logout-clears-four-tabs", "next-user-stays-out"]


def test_changed(ctx, base, output):
    guest = ctx.new_page()
    guest.goto(base + "/app/student")
    guest.locator("[name=student_key]").fill("20260002")
    first = ctx.new_page()
    switch(guest, first)
    password(first, base)
    switch(first, guest)
    expect(guest.get_by_test_id("logout-session-changed")).to_be_visible()
    expect(guest.locator("body")).not_to_contain_text("20260001")
    switch(guest, first)
    expect(first.locator(SEAT)).to_be_visible()
    sensitive = old_page(ctx, base, COURSE + "results")
    peer = ctx.new_page()
    switch(sensitive, peer)
    password(peer, base, 2)
    switch(peer, sensitive)
    ended(sensitive)
    switch(sensitive, peer)
    expect(peer.locator("main")).to_contain_text("20260002")
    switch(peer, first)
    ended(first)
    # Even reauthentication with the same number must not reveal an old document.
    other = ctx.new_page()
    password(other, base, 2)
    switch(other, peer)
    ended(peer)
    other.goto(base + "/student/account")
    expect(other.locator("main")).to_contain_text("20260002")
    return ["stale-guest-form", "no-channel-account-replaced", "same-account-new-login"]


def test_logout_retry(ctx, base, output):
    first = ctx.new_page()
    password(first, base)
    first.route("**/student/logout", lambda r: r.abort(), times=1)
    first.locator(LOGOUT).click()
    retry = first.locator("[data-seat-end]")
    expect(retry).to_be_visible()
    hidden(first)
    peer = ctx.new_page()
    password(peer, base, 2)
    switch(peer, first)
    posts = []
    first.on("request", lambda r: posts.append(r.method) if r.url.endswith("/student/logout") else None)
    with first.expect_response("**/student/api/session") as reply:
        retry.click()
    assert reply.value.status == 200
    ended(first)
    assert not posts
    peer.goto(base + "/student/account")
    expect(peer.locator("main")).to_contain_text("20260002")
    return ["logout-connection-failure", "stale-retry-no-post"]


def test_logout_failures(ctx, base, output, authenticate=password):
    page = ctx.new_page()
    authenticate(page, base)
    peer = old_page(ctx, base, "/student/account")
    switch(peer, page)
    expect(page.locator(SEAT)).to_be_visible()
    posts = []
    page.on("request", lambda r: posts.append(r.method) if r.url.endswith("/student/logout") else None)
    status = "**/student/api/session"
    logout = "**/student/logout"

    def proxy(route):
        route.fulfill(status=403, content_type="text/html", body="<p>Campus filter</p>")

    page.route(logout, proxy, times=1)
    page.route(status, proxy, times=1)
    page.locator(LOGOUT).click()
    retry = page.locator("[data-seat-end]")
    expect(retry).to_be_visible()
    hidden(page)
    expect(page.locator("[data-seat-note]")).to_contain_text("완료를 확인하지 못했습니다")
    page.route(status, lambda r: r.fulfill(status=200, json={"ok": True, "result": {}}), times=1)
    with page.expect_response(status):
        retry.click()
    expect(retry).to_be_visible()
    assert posts == ["POST"]
    switch(page, peer)
    expect(peer.locator(SEAT)).to_be_visible()
    switch(peer, page)

    # The request must use the same Chrome trust settings as the actual
    # page. Drop just the reply to the JS handler after the server acts.
    page.evaluate("""() => {
        const original = window.fetch.bind(window);
        window.fetch = async (path, options) => {
            const response = await original(path, options);
            if (path === '/student/logout' && options?.method === 'POST') {
                window.fetch = original;
                throw new TypeError('Simulated lost reply');
            }
            return response;
        };
    }""")
    with page.expect_response(lambda r: r.url == base + "/student/api/session" and r.status == 401) as probe:
        with page.expect_response(logout) as delivered:
            retry.click()
    # The portal has immediately navigated away. Chrome can release the
    # old response body before Playwright has a chance to fetch it.
    assert probe.value.headers["content-type"].startswith("application/json")
    expect(page.locator("[name=password]")).to_be_visible()
    ended(peer)
    assert delivered.value.status == 200 and posts == ["POST", "POST"]
    return ["proxy-denial-retry", "malformed-probe-no-post", "lost-reply-one-delivery"]


def test_expiry(ctx, base, output):
    # Fast-forward only this browser. Server-side expiration is tested with
    # a separate controlled clock in test_student_membership_api.py.
    page = ctx.new_page()
    page.clock.install()
    password(page, base)
    page.clock.fast_forward(601_000)
    ended(page)
    page.evaluate("dispatchEvent(new Event('focus'))")
    ended(page)
    return ["active-tab-expiry"]


def test_draft(ctx, base, output, authenticate=None):
    first = ctx.new_page()
    first.goto(base + "/app/student")
    if authenticate:
        authenticate(first)
    else:
        sign_in(first, 1)
    first.get_by_role("button", name="수업 열기").first.click()
    first.get_by_test_id("report-open").click()
    field = first.get_by_test_id("report-markdown").first
    draft = "합성 기록 · 다른 탭에 열려 있는 보고서"
    field.fill(draft)
    first.wait_for_function("""async () => (await navigator.locks.query()).held.some(
        lock => lock.name.startsWith('autograde:student:'))""")
    peer = old_page(ctx, base, "/student/account")
    switch(first, peer)
    logouts = []
    peer.on("request", lambda r: logouts.append(r.method) if r.url.endswith("/logout") else None)

    peer.locator(LOGOUT).click()
    expect(peer.locator("[data-seat-note]")).to_contain_text("저장하지 않은")
    cancel = peer.get_by_role("button", name="계속 작업하기")
    expect(cancel).to_be_focused()
    peer.set_viewport_size({"width": 375, "height": 667})
    assert not logouts and peer.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if output is not None:
        peer.screenshot(path=output / "draft.png")
    cancel.click()
    expect(peer.locator(SEAT)).to_be_visible()
    switch(peer, first)
    expect(field).to_have_value(draft)
    switch(first, peer)
    peer.locator(LOGOUT).click()
    peer.get_by_role("button", name="저장하지 않은 작업을 지우고 로그아웃").click()
    expect(peer.locator("[name=password]")).to_be_visible()
    expect(first.get_by_test_id("logout-other-session-ended")).to_be_visible()
    assert logouts == ["POST"] and draft not in first.content()
    return ["draft-warn-cancel", "draft-preserved", "confirmed-logout-once", "python-logout-clears-next"]


def test_history(ctx, base, output):
    tab = ctx.new_page()
    tab.goto(base + "/app/student")
    sign_in(tab, 1)
    tab.get_by_role("button", name="수업 열기").first.click()
    expect(tab.get_by_test_id("report-open")).to_be_visible()
    tab.locator('nav[aria-label="수업 메뉴"]').get_by_text("내 점수", exact=True).click()
    tab.get_by_role("button", name="로그아웃", exact=True).click()
    sign_in(tab, 2)
    opened = []
    tab.on("request", lambda req: opened.append(True) if "/api/course/" in req.url else None)
    tab.go_back()
    expect(tab.locator("body")).to_contain_text("이전 로그인")
    expect(tab).to_have_url(base + "/app/student")
    expect(tab.locator("body")).to_contain_text("20260002")
    assert not opened
    tab.go_forward()
    expect(tab).to_have_url(base + "/app/student")
    expect(tab.locator("body")).to_contain_text("20260002")
    assert not opened
    return ["history-back", "history-forward"]


@contextmanager
def fixture(root, next_port, scenario):
    proxy = port()
    assert proxy != next_port
    base = f"http://127.0.0.1:{proxy}"
    env = dict(os.environ, PYTHONPATH=str(root / "src"))
    cmd = [sys.executable, "-B", str(ROOT / "scripts/check_student_portal_fixture.py"),
           "--scenario", scenario, "--port", str(proxy), "--next-port", str(next_port)]
    with run(cmd, ROOT, base + "/student/login", env):
        yield base


def exercise(root, browser, next_port, output):
    checks, errors = [], []
    for scenario, cases in (("roles", (test_return, test_changed, test_logout_retry, test_logout_failures, test_expiry)),
                            ("handoff", (test_draft, test_history))):
        with fixture(root, next_port, scenario) as base:
            for test in cases:
                print(test.__name__, flush=True)
                with profile(browser, base, channel=test != test_changed) as context:
                    context.on("weberror", lambda e: errors.append(type(e.error).__name__))
                    checks.extend(test(context, base, output))
                    assert not errors, errors
            if scenario == "roles":
                with browser.new_context(java_script_enabled=False, service_workers="block") as context:
                    context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
                    tab = context.new_page()
                    password(tab, base)
                    tab.locator(LOGOUT).click()
                    expect(tab.locator("[name=password]")).to_be_visible()
                    checks.append("native-logout-no-script")
    return checks


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dest = args.output.absolute()
    if (not __debug__ or dest.resolve() != dest or not dest.is_relative_to(ROOT / "build")
            or not (ROOT / "web/node_modules").is_dir()):
        parser.error("저장소 build 아래 새 경로와 설치된 웹 의존성이 필요합니다.")
    sys.path.insert(0, str(ROOT))
    from scripts import portal_source_bundle
    from scripts.maintenance import stable_run
    info, sources = portal_source_bundle.inspect(ROOT)
    dest.mkdir(mode=0o700, exist_ok=True)
    if dest.stat().st_uid != os.getuid() or dest.stat().st_mode & 0o077:
        parser.error("개인 시험 경로만 다시 사용할 수 있습니다.")
    retry_key = sha256(b"student-shared-seat/v1\0" + info["inputs_sha256"].encode()).hexdigest()
    with stable_run.attempt(dest / "trial", ROOT.parent / "output", retry_key=retry_key) as (stage, proof):
        if stage is None:
            print("이전 통과 기록을 확인하고 보류된 임시 사본을 정리했습니다. 교대 시험은 다시 실행하지 않았습니다.")
            return
        # Keep diagnostic images separate. A retry must not overwrite any
        # screenshot or follow an old output link.
        images = Path(tempfile.mkdtemp(dir=dest, prefix="screens-"))
        for name, content in sources.items():
            if name.startswith(("src/autograde/", "web/")):
                path = stage / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(content)
        web = stage / "web"
        modules = ROOT / "web/node_modules"
        (web / "node_modules").symlink_to(modules, target_is_directory=True)
        env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", CI="1")
        for cmd in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                    ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *cmd], cwd=web, env=env, check=True, timeout=300)
        next_port = port()
        with run(["node", "node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", str(next_port)],
                 web, f"http://127.0.0.1:{next_port}/app/healthz", env), sync_playwright() as kit:
            with kit.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
                checks = exercise(stage, browser, next_port, images)
                proof.update(chrome=browser.version, checks=checks)
        assert (web / "node_modules").readlink() == modules
        for name, content in sources.items():
            if name.startswith(("src/autograde/", "web/src/")):
                assert content == (ROOT / name).read_bytes() == (stage / name).read_bytes(), name
        proof.update(source=info["inputs_sha256"], passed=True, production_approved=False, synthetic=True,
                     installation_files=info["installation_files"],
                     scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*") if not p.is_symlink() and p.is_file()),
                     images={str(p.relative_to(dest)): sha256(p.read_bytes()).hexdigest() for p in images.glob("*.png")})
    print((dest / "trial/summary.json").read_text())


if __name__ == "__main__":
    main()
