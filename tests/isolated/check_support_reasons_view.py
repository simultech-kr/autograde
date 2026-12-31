"""Check an administrator's diagnostic handoff in offline Chrome. No screenshots or external requests."""
from datetime import timedelta
import json
from pathlib import Path
import sys
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_operations_support as support
from autograde.operations_portal import CHECKS


URL, STATUS = support.URL, support.STATUS
POLL = URL + "/readiness/status"
WIDTHS = (320, 1366)
FIRST = "[next.timeout]"
LAST = "[portal.javascript.stale_bundle]"


def fixture(stage):
    """Generate both HTML and the authenticated board from the real projector."""
    workers = support.workers
    service = workers.operations_readiness.ClassroomReadiness
    run, request = service._run, workers.operations_web.request
    packet = {}

    def simulate(check):
        original, now = check._probe, check._now()
        check._now = lambda: now + timedelta(seconds=stage * 40)

        def probe(url, expected, *, timeout):
            if stage == 0 and expected == "next" and url.startswith("http://127.0.0.1:"):
                return dict(state="error", code="timeout", body="private-support-sentinel", url=url)
            return original(url, expected, timeout=timeout)

        check._probe = probe
        check._portal_probe = lambda *args: dict(dict.fromkeys(CHECKS, "ok"),
                                                  javascript="stale_bundle" if stage == 2 else "ok")
        if stage == 1:
            check._checking = True
        else:
            run(check)

    def capture(web, method, path, form, session):
        assert method == "GET" and path == workers.PATH
        report = web.operations.snapshot()
        report["observed_at"] = f"2026-12-17T01:3{stage}:00+00:00"
        page = request(web, method, path, form, session)
        packet.update(json.loads(request(web, method, path + "/status", form, session).body))
        return page

    with patch.object(service, "_run", simulate), patch.object(workers.operations_web, "request", capture):
        document = workers.render(*workers.CASES["eight"])
    text = packet["overview"]["support_text"]
    assert (FIRST in text) == (stage == 0) and (LAST in text) == (stage == 2)
    assert packet["readiness"]["checking"] == (stage == 1)
    assert all(value.lower() not in text.lower() for value in (*support.PRIVATE, "127.0.0.1"))
    return document, packet


# Delay the second board response *after* its body was read. The timeout or
# cancellation of a fetch cannot retract bytes already waiting to be applied.
GATE = """(() => {
  const send = window.fetch.bind(window);
  let full = 0;
  window.fetch = async (...args) => {
    const delay = new URL(args[0], location.href).href === location.href.split('#')[0] + '/status' && ++full === 2;
    const response = await send(...args);
    if (delay) {
      const read = response.text.bind(response);
      response.text = async () => {
        const text = await read();
        await new Promise(resolve => { window.releaseOld = resolve; });
        window.oldReleased = true;
        return text;
      };
    }
    return response;
  };
})();"""


def exercise(page, fixtures, theme, width):
    (document, first), (_, pending), (_, last) = fixtures
    old, latest = (packet["overview"]["support_text"] for packet in (first, last))
    requests, errors = [], []

    def respond(route):
        req = route.request
        requests.append(req.url)
        if req.method == "GET":
            if req.url == URL:
                return route.fulfill(content_type="text/html; charset=utf-8", body=document)
            if req.url == STATUS:
                packet = pending if requests.count(STATUS) < 3 else last
                return route.fulfill(json=packet, headers={"Cache-Control": "no-store"})
            if req.url == POLL:
                return route.fulfill(json=last["readiness"], headers={"Cache-Control": "no-store"})
        errors.append("unexpected request")
        route.abort()

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("(" + support.INIT + ")();" + GATE)
    page.route("**/*", respond)
    page.goto(URL)
    readiness = page.locator("[data-readiness-panel]")
    jump = readiness.locator('[data-support-jump][href="#operations-support"]')
    preview = page.locator("details[data-support-preview]")
    text = preview.locator("#support-summary")
    update = preview.locator("[data-support-update]")
    expect(jump).to_be_visible()
    assert jump.evaluate("el => el.getBoundingClientRect().right <= innerWidth + 1")
    jump.click()
    expect(preview).to_have_js_property("open", True)
    expect(preview).to_be_in_viewport()
    expect(text).to_have_value(old)
    support.layout(page, theme, width)

    def export(expected, copies):
        preview.locator("[data-support-copy]").click()
        expect(preview.locator("[data-support-feedback]")).to_contain_text("복사")
        assert page.evaluate("window.writes") == copies
        with page.expect_download() as event:
            preview.locator("[data-support-save]").click()
        item = event.value
        try:
            assert item.suggested_filename == "autograde-support.txt"
            assert item.path().read_bytes() == expected.encode("utf-8")
        finally:
            item.delete()

    export(old, [old])
    # Another administrator has started a fresh check. A new board reading
    # sees it still in progress. Its delayed successor must never undo final data.
    refresh = page.locator("[data-ops-reload]")
    refresh.click()
    expect(readiness).to_have_attribute("data-readiness-state", "checking")
    refresh.click()
    page.wait_for_function("typeof window.releaseOld === 'function'")
    expect(readiness.locator('[data-readiness-card="portal"]')).to_have_attribute("data-readiness-state", "error")
    expect(page.locator("[data-ops-observed]")).to_have_text(last["overview"]["observed"])
    page.evaluate("window.releaseOld()")
    page.wait_for_function("window.oldReleased")
    expect(preview).to_have_js_property("open", True)
    expect(text).to_have_value(old)
    update.click()
    expect(text).to_have_value(latest)
    expect(update).to_be_hidden()
    export(latest, [old, latest])
    expect(readiness).to_have_attribute("data-readiness-state", "attention")
    expect(readiness.locator('[data-readiness-card="next"]')).to_have_attribute("data-readiness-state", "ok")
    expect(page.locator("[data-ops-observed]")).to_have_text(last["overview"]["observed"])
    support.layout(page, theme, width)
    assert requests == [URL, STATUS, STATUS, POLL, STATUS], requests
    assert not errors, errors


def run():
    if not __debug__:
        raise RuntimeError("Use Python without optimization")
    fixtures = [fixture(i) for i in range(3)]
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for theme in support.THEMES:
            for width in WIDTHS:
                page = browser.new_page(offline=True, color_scheme=theme, locale="ko-KR",
                                        viewport={"width": width, "height": 1000},
                                        service_workers="block", accept_downloads=True)
                try:
                    page.set_default_timeout(5500)
                    exercise(page, fixtures, theme, width)
                finally:
                    page.close()
        views = len(WIDTHS) * len(support.THEMES)
        return dict(passed=True, offline=True, synthetic=True, chrome=browser.version, views=views,
                    widths=WIDTHS, themes=support.THEMES, support_jump=True, readiness_refresh=True,
                    delayed_response_ignored=True, explicit_update=True, clipboard_stub=True,
                    copies=views * 2, downloads=views * 2, production_approved=False)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
