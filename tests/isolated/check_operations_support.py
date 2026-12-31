"""Check the real admin support panel with synthetic data in offline Chrome.

Run with Python, this file and a new output directory. Only two cropped panel
images are saved. Clipboard, diagnostics, logins and external servers are never used.
"""
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_operations_workers as workers


URL = workers.URL
STATUS = URL + "/status"
WIDTHS = (1366, 375, 320)
THEMES = ("light", "dark")
SHOTS = {(1366, "light"): "support-1366.png", (375, "dark"): "support-375.png"}
FINGERPRINT = "4fa03db69c2584fc"
PRIVATE = ("private-support-sentinel", "시연 관리자", "synthetic", "portal.example", "api.example",
           "example/python", "report_token", "csrf", "cookie", "/Users/", "/home/")


def fixture():
    """Reuse the operator page and its matching GET /status response, without a listener."""
    request = workers.operations_web.request
    packet = {}

    def with_installation(web, method, path, form, session):
        assert path == workers.PATH and method == "GET"
        web.principal.username = "private-support-sentinel"
        report = web.operations.snapshot()
        report["installation"] = dict(state="matched", fingerprint=FINGERPRINT, release="ac34029ae9c2", edition="standard")
        page = request(web, method, path, form, session)
        status = request(web, method, path + "/status", form, session)
        packet.update(json.loads(status.body))
        return page

    with patch.object(workers.operations_web, "request", with_installation):
        document = workers.render(*workers.CASES["eight"])
    text = packet["overview"]["support_text"]
    assert text.startswith("Autograde") and FINGERPRINT in text
    assert all(value.lower() not in text.lower() for value in PRIVATE)
    packet["overview"]["support_text"] = text + "\n채점 대기 8건"
    packet["overview"]["observed"] = "2026.12.17 10:30:15"
    packet["inventory"]["observed_at"] = "2026-12-17T01:30:15+00:00"
    return document, text, packet


INIT = """() => {
    // Keep the context offline. Let the board contact only our mocked /status.
    Object.defineProperty(navigator, 'onLine', {value:true});
    window.writes = [];
    window.denyCopy = false;
    Object.defineProperty(navigator, 'clipboard', {value:{
        writeText: async value => {
            if (window.denyCopy) throw new DOMException('Test refusal', 'NotAllowedError');
            window.writes.push(value);
        }
    }});
    document.execCommand = () => false;
}"""


def layout(page, theme, width):
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == theme
    errors = page.evaluate("""() => {
        const elements = [document.documentElement, ...document.querySelectorAll(
            '.ops-links, .ops-links a, #operations-support, #operations-support *')];
        return elements.filter(node => {
            if (!node.clientWidth) return false;
            const box = node.getBoundingClientRect();
            return node.scrollWidth > node.clientWidth + 1 || box.left < -1 || box.right > innerWidth + 1;
        }).map(node => [node.tagName, node.className, node.scrollWidth, node.clientWidth]);
    }""")
    assert not errors, (width, theme, errors)


def exercise(page, document, original, packet, theme, width, shots):
    errors, requests = [], []

    def respond(route):
        req = route.request
        requests.append((req.method, req.url))
        if req.method == "GET" and req.url == URL:
            route.fulfill(content_type="text/html; charset=utf-8", body=document)
        elif req.method == "GET" and req.url == STATUS:
            route.fulfill(json=packet, headers={"Cache-Control": "no-store"})
        else:
            errors.append("unexpected request")
            route.abort()

    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("(" + INIT + ")()")
    page.route("**/*", respond)
    page.goto(URL)
    link = page.locator('.ops-links a[href="#operations-support"]')
    expect(link).to_have_text("설치·지원")
    link.click()
    expect(link).to_have_attribute("aria-current", "location")
    panel = page.locator("#operations-support")
    expect(panel).to_be_in_viewport()
    preview = panel.locator("details[data-support-preview]")
    summary = preview.locator("textarea#support-summary")
    if not preview.evaluate("node => node.open"):
        preview.locator("summary").press("Enter")
    expect(summary).to_be_visible()
    expect(summary).to_have_js_property("readOnly", True)
    expect(summary).to_have_value(original)
    feedback = panel.locator("[data-support-feedback]")
    expect(feedback).to_have_attribute("role", "status")
    layout(page, theme, width)
    if (width, theme) in SHOTS:
        panel.screenshot(path=shots / SHOTS[width, theme], animations="disabled")

    # A normal board update while the operator is reviewing text may not change the export.
    with page.expect_response(STATUS):
        page.locator("[data-ops-reload]").click()
    expect(page.locator("[data-ops-observed]")).to_have_text(packet["overview"]["observed"])
    expect(preview).to_have_js_property("open", True)
    expect(summary).to_have_value(original)
    copy = panel.locator("button[data-support-copy]")
    copy.click()
    expect(feedback).to_contain_text("복사")
    assert page.evaluate("window.writes") == [original]
    success = feedback.inner_text()
    page.evaluate("window.denyCopy = true")
    copy.click()
    expect(feedback).not_to_have_text(success)
    expect(feedback).to_contain_text(re.compile("직접|선택|차단|허용|거부|못했|불가|Ctrl", re.I))
    expect(summary).to_have_value(original)
    assert page.evaluate("window.writes") == [original]
    layout(page, theme, width)

    def save(expected):
        with page.expect_download() as event:
            panel.locator("button[data-support-save]").click()
        item = event.value
        try:
            assert item.suggested_filename == "autograde-support.txt"
            assert item.path().read_bytes() == expected.encode("utf-8")
        finally:
            item.delete()

    save(original)
    panel.locator("button[data-support-update]").click()
    latest = packet["overview"]["support_text"]
    expect(summary).to_have_value(latest)
    save(latest)
    page.evaluate("window.denyCopy = false")
    copy.click()
    page.wait_for_function("window.writes.length === 2")
    assert page.evaluate("window.writes") == [original, latest]
    layout(page, theme, width)
    panel.locator('a[href="#operations-menu"]').press("Enter")
    expect(page.locator("#operations-menu")).to_be_in_viewport()
    assert requests == [("GET", URL), ("GET", STATUS)], requests
    assert not errors, (theme, width, errors)


def run(shots):
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    document, original, packet = fixture()
    shots.mkdir(mode=0o700, parents=True, exist_ok=False)
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        for theme in THEMES:
            for width in WIDTHS:
                page = browser.new_page(offline=True, color_scheme=theme, locale="ko-KR",
                                        viewport={"width": width, "height": 1000},
                                        service_workers="block", accept_downloads=True)
                try:
                    page.set_default_timeout(5000)
                    exercise(page, document, original, packet, theme, width, shots)
                finally:
                    page.close()
        assert {p.name for p in shots.iterdir()} == set(SHOTS.values())
        return dict(passed=True, synthetic=True, offline=True, chrome=browser.version,
                    widths=WIDTHS, themes=THEMES, views=len(WIDTHS) * len(THEMES),
                    copy_verified=True, copy_refusal=True, preview_stable=True, explicit_update=True,
                    download_matches_utf8=True, additional_requests=0, images=sorted(SHOTS.values()))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: check_operations_support.py NEW_SCREENSHOT_DIRECTORY")
    print(json.dumps(run(Path(sys.argv[1]))))
