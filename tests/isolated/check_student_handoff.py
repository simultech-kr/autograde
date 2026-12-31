"""Two Chrome tabs over a disposable Next + SQLite portal (--scenario handoff)."""
import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def profile(browser, origin, *, channel=True):
    ctx = browser.new_context(service_workers="block", locale="ko-KR", viewport={"width": 1366, "height": 768})
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
    if not channel:
        ctx.add_init_script("Object.defineProperty(window, 'BroadcastChannel', {value:undefined})")
    ctx.set_default_timeout(7000)
    return ctx


def sign_in(page, number):
    form = page.locator("form:has(input[name=student_key])")
    form.locator("input[name=student_key]").fill(f"2026000{number}")
    form.locator("input[name=password]").fill(f"synthetic portal password {number}")
    form.locator("button").first.click()
    page.get_by_role("button", name="나중에 선택하고 닫기").click()
    expect(page.get_by_role("button", name="로그아웃", exact=True)).to_be_visible()


def switch(old, new):
    # In headless Chrome two pages can both report focus. Exercise the same
    # blur/focus handlers even on builds without native window activation.
    old.evaluate("window.dispatchEvent(new Event('blur'))")
    new.bring_to_front()
    new.evaluate("window.dispatchEvent(new Event('focus'))")


def tabs(ctx, origin):
    first = ctx.new_page()
    first.goto(origin + "/app/student")
    sign_in(first, 1)
    first.get_by_role("button", name="수업 열기").first.click()
    expect(first.get_by_test_id("report-open")).to_be_visible()
    peer = ctx.new_page()
    peer.goto(origin + "/app/student")
    signout = peer.get_by_role("button", name="로그아웃", exact=True)
    expect(signout).to_be_visible()
    switch(peer, first)
    first.get_by_test_id("report-open").click()
    expect(first.get_by_test_id("report-markdown").first).to_be_editable()
    return first, peer, signout


def review(browser, origin, out, baseline):
    ctx = profile(browser, origin)
    logouts, errors = [], []
    ctx.on("weberror", lambda e: errors.append(type(e.error).__name__))
    ctx.on("request", lambda r: logouts.append(r.method) if r.url.endswith("/api/logout") else None)
    first, peer, signout = tabs(ctx, origin)
    draft = "합성 관찰 기록 · 서버에 아직 저장하지 않은 내용"
    field = first.get_by_test_id("report-markdown").first
    field.fill(draft)
    switch(first, peer)
    signout.click()
    login = peer.locator("input[name=student_key]")
    warning = peer.get_by_test_id("logout-other-tab")
    expect(warning.or_(login)).to_be_visible()
    if baseline:
        assert logouts == ["POST"]
        expect(first.get_by_test_id("logout-other-session-ended")).to_be_attached()
        ctx.close()
        return {"warning": False, "discardedWithoutReview": True}
    expect(warning).to_contain_text("보고서")
    assert not logouts
    dialog = peer.get_by_test_id("logout-review")
    for width, height in [(1366, 768), (375, 667)]:
        peer.set_viewport_size({"width": width, "height": height})
        expect(dialog).to_be_visible()
        assert dialog.evaluate("""el => {
          const r=el.getBoundingClientRect(), b=[...el.querySelectorAll('button')].map(v=>v.getBoundingClientRect());
          return r.left>=0 && r.right<=innerWidth && el.scrollWidth<=el.clientWidth+1 &&
            b.length===2 && b.every(v=>v.left>=r.left && v.right<=r.right && v.bottom<=innerHeight) &&
            (b[0].right<=b[1].left || b[0].bottom<=b[1].top);
        }""")
        dialog.screenshot(path=out / f"confirm-{width}.png")
    dialog.get_by_role("button", name="계속 작업하기").click()
    switch(peer, first)
    expect(field).to_have_value(draft)
    first.get_by_test_id("report-save").click()
    first.wait_for_selector('[data-testid=report-saved][data-commit]:not([data-commit=""])')
    first.get_by_test_id("report-close").click()
    first.get_by_test_id("report-open").click()
    expect(field).to_have_value(draft)
    switch(first, peer)
    signout.click()
    expect(login).to_be_visible()
    expect(first.get_by_test_id("logout-other-session-ended")).to_be_attached()
    assert logouts == ["POST"] and not errors
    for page in (first, peer):
        assert page.evaluate("""text => ![document.body.textContent, ...Array.from(document.querySelectorAll('textarea,input'),e=>e.value),
        JSON.stringify(localStorage),JSON.stringify(sessionStorage),JSON.stringify(history.state)]
        .some(v=>v?.includes(text))""", draft)
    ctx.close()
    return {"warning": True, "logoutRequests": 1, "savedAndReopened": True, "checkedWidths": [1366, 375]}


def restricted(browser, origin, out, baseline):
    # A real student can still end the session on a restricted browser.
    if baseline:
        return {"tested": False}
    ctx = profile(browser, origin)
    ctx.add_init_script("Object.defineProperty(navigator, 'locks', {get(){throw new DOMException('denied','SecurityError')}})")
    page = ctx.new_page()
    page.goto(origin + "/app/student")
    sign_in(page, 1)
    signout = page.get_by_role("button", name="로그아웃", exact=True)
    logouts = []
    page.on("request", lambda r: logouts.append(r.method) if r.url.endswith("/api/logout") else None)
    signout.click()
    warning = page.get_by_test_id("logout-other-tab")
    expect(warning).to_contain_text("상태를 확인할 수 없습니다")
    assert not logouts
    page.get_by_test_id("logout-review").screenshot(path=out / "restricted.png")
    page.get_by_role("button", name="계속 작업하기").click()
    signout.click()
    expect(warning).to_be_visible()
    assert not logouts
    page.get_by_test_id("confirm-logout").click()
    expect(page.locator("input[name=student_key]")).to_be_visible()
    assert logouts == ["POST"]
    ctx.close()
    return {"reviewBeforeLogout": True, "logoutRequests": len(logouts)}


def changed(browser, origin, out, baseline):
    ctx = profile(browser, origin, channel=False)
    first, peer, signout = tabs(ctx, origin)
    switch(first, peer)
    signout.click()
    sign_in(peer, 2)
    course_requests = []
    first.on("request", lambda r: course_requests.append(r.method) if "/api/course/" in r.url else None)
    switch(peer, first)
    if baseline:
        expect(first.locator("body")).to_contain_text("20260002")
        ctx.close()
        return {"openedNextAccount": True}
    blocked = first.get_by_test_id("logout-session-changed")
    expect(blocked).to_be_visible()
    first.screenshot(path=out / "changed.png")
    for _ in range(2):
        with first.expect_response(origin + "/student/api/bootstrap"):
            first.get_by_role("button", name="다시 확인").click()
        expect(blocked).to_be_visible()
    assert not course_requests
    assert first.url == origin + "/app/student"
    assert all(k not in first.locator("body").text_content() for k in ["20260001", "20260002"])
    expect(first.get_by_test_id("report-editor")).to_have_count(0)
    switch(first, peer)
    expect(peer.get_by_role("button", name="로그아웃", exact=True)).to_be_visible()
    expect(peer.locator("body")).to_contain_text("20260002")
    peer.get_by_role("button", name="로그아웃", exact=True).click()
    expect(peer.locator("input[name=student_key]")).to_be_visible()
    ctx.close()
    return {"openedNextAccount": False, "retryChecks": 2, "previousTabCourseRequests": len(course_requests)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    assert 1024 <= args.port <= 65535
    origin = "http://127.0.0.1:" + str(args.port)
    args.output.mkdir(mode=0o700)
    with sync_playwright() as kit:
        with kit.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            report = {"chrome": browser.version, "synthetic": True, "baseline": args.baseline}
            for check in (review, changed, restricted):
                report[check.__name__] = check(browser, origin, args.output, args.baseline)
                print(check.__name__, report[check.__name__], flush=True)
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
