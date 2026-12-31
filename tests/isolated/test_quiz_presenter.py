"""The instructor guide runs from disk. Never use the host clipboard or network."""
from pathlib import Path
import re

import pytest


GUIDE = Path(__file__).resolve().parents[2] / "scripts/bicycle_mac/quiz-presenter.html"
MOCK = """
(() => {
  const mock = window.fixture = {mode: 'ok', copied: [], reads: 0, accessed: 0};
  const clipboard = {
    writeText: async value => {
      if (mock.mode === 'denied') throw new Error('No permission');
      if (mock.mode === 'pending') await new Promise(resolve => mock.finish = resolve);
      mock.copied.push(value);
    },
    readText: () => { mock.reads++; throw new Error('Unexpected clipboard read'); }
  };
  Object.defineProperty(navigator, 'clipboard', {get() {
    mock.accessed++;
    return mock.mode === 'missing' ? undefined : clipboard;
  }});
  document.execCommand = () => {throw new Error('No native clipboard commands');};
  mock.protected = true;
})();
"""


@pytest.fixture
def page(request):
    channel = request.config.getoption("--python-editor-browser")
    if not channel:
        pytest.skip("Pass --python-editor-browser chrome to run the offline presenter checks")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as engine, engine.chromium.launch(channel=channel, headless=True) as browser:
        context = browser.new_context(offline=True, service_workers="block", locale="ko-KR")
        context.add_init_script(MOCK)
        urls, errors = [], []
        context.on("request", lambda req: urls.append(req.url))
        context.route("**/*", lambda r: r.continue_() if r.request.url == GUIDE.as_uri() else r.abort())
        tab = context.new_page()
        tab.on("pageerror", lambda exc: errors.append(str(exc)))
        tab.set_default_timeout(3000)
        tab.goto(GUIDE.as_uri())
        assert tab.evaluate("fixture.protected && !navigator.onLine && !fixture.accessed")
        yield tab
        assert tab.evaluate("fixture.reads === 0 && localStorage.length === 0 && sessionStorage.length === 0")
        assert not errors and set(urls) == {GUIDE.as_uri()}


def test_steps_navigation_and_responsive_layout(page):
    from playwright.sync_api import expect

    expect(page.get_by_role("heading", level=1)).to_have_text("퀴즈 점수 분석 · 5분 시연")
    expect(page.locator("nav a")).to_have_count(4)
    for step in ("publish", "first", "revise", "review"):
        page.locator(f'nav a[href="#{step}"]').press("Enter")
        expect(page).to_have_url(GUIDE.as_uri() + "#" + step)
        expect(page.locator("#" + step)).to_be_in_viewport()
    page.get_by_role("button", name="수정 코드 보기").press("Enter")
    for theme in ("light", "dark"):
        page.emulate_media(color_scheme=theme)
        for width in (320, 375, 768, 1280):
            page.set_viewport_size({"width": width, "height": 720})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.locator("textarea").evaluate_all(
                "nodes => nodes.length === 2 && nodes.every(n => n.scrollWidth <= n.clientWidth)")
    assert page.evaluate("fixture.accessed === 0")


def test_teaching_code_matches_student_submissions_and_readme(page):
    from playwright.sync_api import expect
    from quiz_student_journey import CORRECTED, HEADER, MAIN, PARTIAL

    readme = GUIDE.with_name("README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)\n```", readme, flags=re.S)[:2]
    assert [HEADER + snippet + "\n" + MAIN for snippet in blocks] == [PARTIAL, CORRECTED]
    toggle = page.locator("#toggle")
    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(page.locator("#answer")).to_be_hidden()
    expect(page.locator("#revision")).to_have_count(0)
    expect(page.locator("#attempt")).to_have_value(blocks[0])
    page.get_by_role("button", name="첫 코드 복사").press("Space")
    expect(page.get_by_role("status").first).to_contain_text("복사했습니다")
    assert page.evaluate("fixture.copied") == blocks[:1]
    toggle.press("Enter")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#revision")).to_have_value(blocks[1])
    page.get_by_role("button", name="수정 코드 복사").press("Enter")
    expect(page.locator("#answer").get_by_role("status")).to_contain_text("복사했습니다")
    assert page.evaluate("fixture.copied") == blocks
    page.keyboard.press("Escape")
    expect(toggle).to_be_focused()
    expect(page.locator("#revision")).to_have_count(0)
    toggle.press("Space")
    expect(page.locator("#answer").get_by_role("status")).to_be_empty()
    page.get_by_role("button", name="수정 코드 가리기").click()
    expect(page.locator("#answer")).to_be_hidden()
    assert page.evaluate("fixture.accessed") == 2


@pytest.mark.parametrize("mode", ["denied", "missing"])
def test_copy_failure_selects_indented_code_for_manual_copy(page, mode):
    from playwright.sync_api import expect

    page.evaluate("mode => fixture.mode = mode", mode)
    page.locator("#toggle").click()
    for name in ("attempt", "revision"):
        page.locator(f'button[data-copy="{name}"]').click()
        field = page.locator("#" + name)
        expect(field).to_be_focused()
        assert field.evaluate("t => t.selectionStart === 0 && t.selectionEnd === t.value.length")
        assert field.input_value().startswith("    ")
        expect(page.locator(".snippet").filter(has=field).get_by_role("status")).to_contain_text("⌘C")
    assert page.evaluate("fixture.copied") == []


def test_repeated_click_during_permission_prompt_and_hide(page):
    from playwright.sync_api import expect

    page.evaluate("fixture.mode = 'pending'")
    page.locator("#toggle").click()
    copy = page.get_by_role("button", name="수정 코드 복사")
    copy.click()
    expect(copy).to_be_disabled()
    copy.evaluate("button => button.click()")
    page.locator("#toggle").click()
    page.evaluate("fixture.finish()")
    assert page.evaluate("fixture.copied.length === 1 && fixture.accessed === 1")
    expect(page.locator("#revision")).to_have_count(0)
    page.locator("#toggle").click()
    expect(page.locator("#answer").get_by_role("status")).to_be_empty()
