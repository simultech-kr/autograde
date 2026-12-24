"""Exercise the presentation safeguards without ever accessing the host clipboard."""
from pathlib import Path
import subprocess
import sys

import pytest

from test_python_demo_console import guided_console  # noqa: F401


def check_offline_board(browser, handout):
    from playwright.sync_api import expect

    url = handout.resolve(strict=True).as_uri()
    resources = []
    with browser.new_context(offline=True, java_script_enabled=False, service_workers="block",
                             locale="ko-KR") as context:
        context.on("request", lambda req: resources.append(req.url))
        page = context.new_page()
        page.goto(url)
        board = page.get_by_test_id("python-precheck")
        expect(board).to_be_visible()
        # Firefox may omit the initial file: navigation from network events.
        # No other resource, including another file:, may be requested.
        assert page.url == url and set(resources) <= {url}
        for width, theme in ((1366, "light"), (320, "dark")):
            page.set_viewport_size({"width": width, "height": 768})
            page.emulate_media(color_scheme=theme)
            for title, expected in (("콜론", "if n > 5:"), ("들여쓰기", "    print(n)"),
                                    ("괄호", "print(sum(nums))"), ("제출 파일", "  main.py")):
                board.get_by_text(title, exact=True).click()
                expect(board.get_by_role("radio", name=title)).to_be_checked()
                lesson = board.locator("article:visible")
                expect(lesson).to_have_count(1)
                example = lesson.locator("details code")
                expect(example).not_to_be_visible()
                lesson.get_by_text("힌트 보기", exact=True).click()
                lesson.get_by_text("수정 예시 보기", exact=True).click()
                expect(example).to_be_visible()
                assert expected in example.text_content().splitlines()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                lesson.get_by_text("수정 예시 보기", exact=True).click()
                lesson.get_by_text("힌트 보기", exact=True).click()
        assert page.url == url and set(resources) <= {url}


def test_offline_board_needs_neither_js_nor_network(tmp_path, request):
    engine = request.config.getoption("--python-editor-browser")
    if not engine:
        pytest.skip("Use --python-editor-browser chrome with Playwright and local Chrome")
    from playwright.sync_api import sync_playwright

    handout = tmp_path / "문법 점검.html"
    script = Path(__file__).resolve().parents[2] / "scripts/build_python_lesson.py"
    subprocess.run([sys.executable, "-IB", script, "--precheck", "--output", handout], check=True, timeout=20)
    with sync_playwright() as pw, pw.chromium.launch(channel=engine) as browser:
        check_offline_board(browser, handout)


def test_password_copy_fallback_and_projector_changes(guided_console):
    from playwright.sync_api import expect

    page, _ = guided_console
    page.bring_to_front()
    page.set_viewport_size({"width": 320, "height": 640})
    page.emulate_media(color_scheme="dark")
    ui = page.locator
    password = ui("#panel0 [data-copy=teacher]")
    dialog = ui("#fallback")
    reveal = ui("#revealSecret")
    expect(password).to_be_visible()
    page.evaluate("""() => {
      const secret = document.querySelector('#secret');
      window.probe = {attempts: 0, allow: false, rendered: false};
      new MutationObserver(entries => {
        if (entries.some(entry => [...entry.addedNodes].some(node => node.textContent))) {
          probe.rendered = true;
        }
      }).observe(secret, {childList: true});
      Object.defineProperty(navigator, 'clipboard', {value: {async writeText(value) {
        if (typeof value !== 'string' || !value) throw new Error('empty');
        probe.attempts++;
        if (!probe.allow) throw new DOMException('denied', 'NotAllowedError');
      }}});
    }""")

    def masked():
        # Return only a boolean so an assertion failure never logs a credential.
        assert ui("#secret").evaluate("el => el.hidden && !el.textContent")

    def open_dialog():
        password.click()
        expect(dialog).to_be_visible()
        expect(reveal).to_contain_text("공유를 중지")
        masked()
        assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth + 1")

    open_dialog()
    expect(ui("#copyNow")).to_be_focused()
    page.keyboard.press("Enter")
    expect(ui("#hint")).to_contain_text("허용하지 않았습니다")
    masked()
    page.evaluate("probe.allow = true")
    ui("#copyNow").click()
    expect(dialog).to_be_hidden()
    masked()
    # No transient plaintext render is allowed between denial, retry and success.
    assert page.evaluate("probe.attempts === 3 && !probe.rendered")

    # A response arriving after focus loss must neither display nor copy a password.
    held = []
    page.route("**/teacher", lambda route: held.append(route), times=1)
    with page.expect_request("**/teacher"):
        password.click()
    expect(password).to_be_disabled()
    page.evaluate("window.dispatchEvent(new Event('blur'))")
    held.pop().continue_()
    expect(password).to_be_enabled()
    expect(dialog).to_be_hidden()
    masked()
    assert page.evaluate("probe.attempts === 3 && !probe.rendered")

    page.evaluate("probe.allow = false")
    for event in ("blur", "beforeprint", "pagehide", "visibilitychange", "Escape"):
        open_dialog()
        reveal.click()
        assert ui("#secret").evaluate("el => !el.hidden && !!el.textContent")
        if event == "visibilitychange":
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', {value:true, configurable:true});
                document.dispatchEvent(new Event('visibilitychange'));
                delete document.hidden;
            }""")
        elif event == "Escape":
            page.keyboard.press("Escape")
        else:
            page.evaluate("event => window.dispatchEvent(new Event(event))", event)
        expect(dialog).to_be_hidden()
        masked()

    page.clock.install()
    open_dialog()
    reveal.click()
    page.clock.fast_forward(31_000)
    expect(dialog).to_be_hidden()
    masked()

    # The next status poll learns that the disposable class was ended elsewhere.
    open_dialog()
    expect(password).to_be_enabled()
    reveal.click()
    page.route("**/status", lambda route: route.fulfill(status=410, json={}), times=1)
    page.clock.fast_forward(5_000)
    expect(ui("#title")).to_have_text("시연이 끝났습니다")
    expect(dialog).to_be_hidden()
    masked()
    assert page.evaluate("sessionStorage.length === 0")
