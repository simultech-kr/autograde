"""Opt-in checks on the real student portal, limited to the synthetic practice fixtures."""
from playwright.sync_api import expect


def _visible_marks(case):
    marks = case.locator("mark")
    expect(marks).to_have_count(2)
    for mark in marks.all():
        expect(mark).to_be_in_viewport(ratio=0.9)
        assert mark.evaluate("""el => {
            const rect = el.getClientRects()[0], frame = el.closest('pre').getBoundingClientRect();
            return rect.top >= frame.top - 1 && rect.bottom <= frame.bottom + 1 &&
                   rect.left >= frame.left - 1 && rect.right <= frame.right + 1;
        }"""), "The differing character must be in view in both scrolled outputs"


def review_feedback(page, path, passed, count):
    get = page.get_by_test_id
    editor = get("practice-editor")
    failed = get("practice-editor-case").locator('xpath=self::*[@data-state="fail"]')
    expect(failed).to_have_count(count - passed)
    expect(get("practice-difference")).to_have_count(count - passed)
    expect(editor.locator("mark")).to_have_count(2 * (count - passed))
    if passed == count:
        return
    case = failed.first
    _visible_marks(case)
    expect(case.get_by_test_id("practice-difference")).to_contain_text("첫 차이")
    if count == 1:
        expect(get("practice-difference")).to_contain_text("첫 차이 1행 410열")
        assert case.locator("mark").all_text_contents() == ["가", "!"]
    original = page.viewport_size
    try:
        page.set_viewport_size({"width": 1440, "height": 900})
        expect(editor).to_be_visible()
        editor.screenshot(path=path / "public-review.png")
        _visible_marks(case)
        page.set_viewport_size({"width": 375, "height": 812})
        first = get("practice-editor-first-failure")
        expect(first).to_be_visible()
        first.click()
        expect(case).to_be_focused()
        expect(get("practice-difference").first).to_be_in_viewport()
        assert editor.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        page.screenshot(path=path / "public-review-mobile.png")
        _visible_marks(case)
    finally:
        page.set_viewport_size(original)
    print("PASS · public markers visible after wrapping, mobile focus, no horizontal page overflow", flush=True)


def review_newline(page, path):
    """A mismatch that is invisible without the two end-of-output labels."""
    get = page.get_by_test_id
    code = get("practice-editor-code")
    code.fill("print(input(), end='')")
    expect(page.locator("mark")).to_have_count(0)
    code.press("Control+Enter")
    expect(get("practice-difference")).to_contain_text("첫 차이 1행 421열", timeout=30_000)
    expect(code).to_be_focused()
    case = get("practice-editor-case")
    expect(case.locator("mark").first).to_have_attribute("data-note", "줄바꿈")
    expect(case.locator("mark").last).to_have_attribute("data-note", "출력 끝")
    _visible_marks(case)
    assert case.locator('pre[aria-label="내 출력"]').text_content() == "가"*420
    get("practice-editor").screenshot(path=path / "newline.png")
    get("practice-editor-compare").click()
    get("practice-compare-input-b").fill("직접 입력\n")
    get("practice-editor-run").click()
    expect(get("practice-difference")).to_contain_text("마지막 줄바꿈", timeout=30_000)
    expect(get("practice-compare-expected-b")).to_have_count(0)
    expect(get("practice-compare-output-b")).to_have_text("직접 입력")
    expect(get("practice-editor").locator("mark")).to_have_count(2)
    get("practice-editor-examples").click()
    expect(get("practice-difference")).to_have_count(0)
    print("PASS · missing newline at 421, focus preserved, custom input has no invented answer", flush=True)


def review_confirmation(page, source):
    get = page.get_by_test_id
    get("web-submission-confirm").check()
    expect(get("web-submission-send")).to_be_enabled()
    get("web-submission-open").click()
    expect(get("web-submission-resume")).to_be_visible()
    expect(get("web-submission-send")).to_be_disabled()
    get("web-submission-open").click()
    expect(get("web-submission-confirm")).not_to_be_checked()
    expect(get("web-submission-send")).to_be_disabled()
    assert get("web-submission-preview").text_content() == source.decode()
    print("PASS · reopening requires a fresh confirmation for the same source", flush=True)

