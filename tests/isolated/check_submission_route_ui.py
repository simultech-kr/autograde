"""Render the actual admin screen with isolated, synthetic readiness responses."""
from datetime import datetime, timezone
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_portal_readiness_ui import URL, STATUS, document, snapshot, sync_playwright, expect
from autograde.operations_public import public_targets, submission_targets, summarize_public


def report(failure):
    data = snapshot("ready")
    targets = public_targets("", "") + submission_targets("")
    observations = {k: dict(state="ok", code="ok", http_status=200) for k, *_ in targets}
    if failure:
        observations["submission_guard"] = dict(state="error", code="http_error", http_status=400)
        data["state"] = "attention"
    external = next(item for item in data["checks"] if item["id"] == "external")
    external.update(summarize_public(observations, datetime.now(timezone.utc), include_submission=True))
    return data


def check(browser, width, scheme, dest):
    errors, requests = [], []
    context = browser.new_context(locale="ko-KR", color_scheme=scheme, offline=True,
                                  service_workers="block", viewport=dict(width=width, height=960))
    try:
        context.add_init_script("Object.defineProperty(navigator,'onLine',{value:true});")
        page = context.new_page()
        page.set_default_timeout(5500)
        page.on("pageerror", lambda _: errors.append("script"))

        def serve(route):
            url = route.request.url
            if route.request.method == "GET":
                if url == URL:
                    return route.fulfill(content_type="text/html; charset=utf-8", body=document(report(True)))
                if url == STATUS:
                    requests.append("refresh")
                    return route.fulfill(json=report(False))
                if url == URL + "/status":
                    return route.fulfill(json=document(report(bool(not requests)), board=True))
                if url == URL + "/seats/status":
                    return route.fulfill(json=dict(schema="autograde-seats-status-v1", available=True, seats=[]))
            errors.append("unexpected")
            route.abort()

        context.route("**/*", serve)
        page.goto(URL)
        panel = page.locator("[data-readiness-panel]")
        jump = page.locator('[data-readiness-jump="external"]')
        card = panel.locator('[data-readiness-card="external"]')
        expect(card.locator("[data-readiness-summary]")).to_contain_text("IDE 재제출")
        jump.press("Enter")
        expect(card.locator("summary")).to_be_focused()
        details = card.locator("[data-readiness-details]")
        expect(details).to_be_visible()
        expect(details).to_contain_text("IDE 최초 제출 헤더")
        expect(details).to_contain_text("HTTP 400")
        expect(card.locator("[data-readiness-actions]")).to_contain_text("Autograde-Expected-Latest")
        assert not requests
        assert panel.evaluate("""e => e.scrollWidth <= e.clientWidth+1 &&
          [...e.querySelectorAll('summary,p,button,li,section,a')].every(x =>
          !x.clientWidth || x.scrollWidth<=x.clientWidth+1)"""), (width, scheme)
        if width >= 1280:
            next_card = panel.locator('[data-readiness-card="next"]')
            assert abs(next_card.locator("summary").bounding_box()["y"]
                       - card.locator("summary").bounding_box()["y"]) < 1
        if (width, scheme) in {(390, "dark"), (1366, "light")}:
            page.set_viewport_size(dict(width=width, height=2400))
            page.evaluate("window.scrollTo(0, 0)")
            card.screenshot(path=dest / f"{scheme}-{width}.png", animations="disabled")
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(panel).to_have_attribute("data-readiness-state", "ready")
        expect(card.locator("summary")).to_be_focused()
        expect(details).to_be_visible()
        expect(details).not_to_contain_text("HTTP 400")
        expect(card.locator("[data-readiness-summary]")).to_contain_text("최초 제출과 재제출")
        expect(jump).to_have_count(0)
        assert requests == ["refresh"] and not errors
    finally:
        context.close()


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated or len(sys.argv) != 2:
        raise SystemExit("Run with python -IB and a new private output directory")
    dest = Path(sys.argv[1]).absolute()
    dest.mkdir(mode=0o700)
    widths = [320, 390, 768, 1024, 1366, 1600]
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        for w, scheme in product(widths, ("light", "dark")):
            check(browser, w, scheme, dest)
        print(json.dumps(dict(chrome=browser.version, synthetic=True, layouts=2 * len(widths),
                              refresh_kept_focus=True, probe_posts=0, passed=True)))
