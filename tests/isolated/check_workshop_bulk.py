"""Exercise deliberate discard and uncommitted batch recovery in offline Chrome.

Use --editor with the original approved .28.1 MAKE-LESSON.html. The test adapts
only a temporary copy. Use --sha256 for an independently reviewed final build
that already includes workshop_bulk.js.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from check_studio_bulk_edges import approved, dismissed, generate, open_dialog, original
finally:
    sys.path.pop(0)

GUARD = HERE.parents[1] / "scripts/faculty_tryout/workshop_bulk.js"
BASE = "705e8b818d8541c2a4399636d81049d145a91584a41c62839cece5e60eb5691d"


def checked_editor(path, pin=None):
    raw = approved(path, pin or BASE)
    guard = GUARD.read_bytes().strip()
    if pin:
        assert raw.count(guard) == 1, "The distributed page must include the reviewed bulk change"
        return raw
    # Keep the same CSP restrictions, updating only the adapted script's pin.
    old = raw.split(b"<script>")[1].split(b"</script>")[0]
    end = b"\nreplace(lessons[0]);\n"
    assert old.count(end) == raw.count(old) == 1
    new = old.replace(end, b"\n" + guard + b"\n" + end)

    def policy(script):
        return b"sha256-" + b64encode(sha256(script).digest())

    assert raw.count(policy(old)) == 1
    return raw.replace(old, new).replace(policy(old), policy(new))


def warning(page):
    get = page.locator
    expect(get("#bulk-discard-dialog")).to_be_visible()
    expect(get("#bulk-dialog")).to_be_visible()
    expect(get("#bulk-keep")).to_be_focused()
    assert get("#bulk-discard-dialog").evaluate("d=>d.scrollWidth<=d.clientWidth+1")
    assert get("#bulk-discard-dialog").get_attribute("aria-labelledby")
    assert get("#bulk-discard-dialog").get_attribute("aria-describedby")


def left(page):
    dismissed(page)
    get = page.locator
    expect(get("#bulk-discard-dialog")).to_be_hidden()
    expect(get("#bulk-weight")).to_have_value("10")
    expect(get("#bulk-lf")).to_be_checked()
    expect(get("#bulk-format")).to_have_value("lines")
    expect(get("#bulk-outdated p")).to_be_empty()
    expect(get("#bulk-capacity")).to_be_empty()


def leave_warning(page):
    # Check cancellation without navigating away or using a browser-level prompt.
    return page.evaluate("() => !dispatchEvent(new Event('beforeunload',{cancelable:true}))")


def guard_fields(page):
    get = page.locator
    before = original(page)
    open_dialog(page)
    assert not leave_warning(page)
    page.keyboard.press("Escape")
    left(page)
    open_dialog(page)
    get("#bulk-weight").fill("5")
    get("#bulk-close").click()
    warning(page)
    page.keyboard.press("Escape")
    expect(get("#bulk-discard-dialog")).to_be_hidden()
    expect(get("#bulk-weight")).to_have_value("5")
    get("#bulk-format").select_option("blocks")
    get("#bulk-lf").uncheck()
    value = "13 4\n---\n17 2"
    get("#bulk-input").fill(value)
    page.keyboard.press("Escape")
    warning(page)
    assert leave_warning(page)
    get("#bulk-keep").press("Enter")
    expect(get("#bulk-input")).to_be_focused()
    expect(get("#bulk-input")).to_have_value(value)
    expect(get("#bulk-format")).to_have_value("blocks")
    expect(get("#bulk-lf")).not_to_be_checked()
    get("#bulk-close").click()
    warning(page)
    get("#bulk-discard").click()
    left(page)
    assert not leave_warning(page) and original(page) == before
    open_dialog(page)
    get("#bulk-close").click()
    left(page)


def generated_cases(page):
    get = page.locator
    before = original(page)
    open_dialog(page)
    generate(page, "40 2")
    get("#bulk-rows details summary").click()
    get("#bulk-rows [name=hint]").fill("두 수의 부호를 대조합니다.")
    get("#bulk-rows [name=evaluation]").fill("기준 A")
    get("#bulk-rows [name=title]").fill("새 입력")
    get("#bulk-review").check()
    get("#bulk-close").click()
    warning(page)
    get("#bulk-keep").click()
    expect(get("#bulk-rows [name=hint]")).to_have_value("두 수의 부호를 대조합니다.")
    expect(get("#bulk-rows [name=evaluation]")).to_have_value("기준 A")
    expect(get("#bulk-rows [name=title]")).to_have_value("새 입력")
    expect(get("#bulk-rows [name=output]")).to_have_value("42\n")
    expect(get("#bulk-review")).to_be_checked()
    # The editor can recover notes after an input correction, even while the rows are hidden.
    get("#bulk-input").fill("")
    page.keyboard.press("Escape")
    warning(page)
    get("#bulk-discard").click()
    left(page)
    assert original(page) == before
    open_dialog(page)
    generate(page, "40 2")
    expect(get("#bulk-rows [name=hint]")).to_have_value("")
    expect(get("#bulk-rows [name=evaluation]")).to_have_value("")
    expect(get("#bulk-rows [name=title]")).not_to_have_value("새 입력")
    get("#bulk-review").check()
    get("#bulk-apply").click()
    left(page)
    expect(get("#cases details")).to_have_count(3)
    expect(get("#cases details [name=scope]").last).to_have_value("private")
    expect(get("#total")).to_have_text("110점")
    assert leave_warning(page), "A successful batch still needs saving in the main editor"


def cancelled_run(page):
    before = original(page)
    open_dialog(page)
    generate(page, "23 34\n5 5\n8 8", state="working")
    page.keyboard.press("Escape")
    warning(page)
    page.locator("#bulk-discard").click()
    left(page)
    assert original(page) == before


def check(path):
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.on("download", lambda _: errors.append("unexpected download"))
        page.goto(path.as_uri())
        page.locator("[data-step=grading]").click()
        for width, theme in ((1366, "light"), (320, "dark")):
            page.set_viewport_size(dict(width=width, height=780))
            page.emulate_media(color_scheme=theme)
            guard_fields(page)
        cancelled_run(page)
        generated_cases(page)
        open_dialog(page)
        page.locator("#bulk-input").fill("9 44")
        page.keyboard.press("Escape")
        warning(page)
        page.evaluate("() => dispatchEvent(new Event('pagehide'))")
        left(page)
        assert not errors, errors
        print("PASS · offline Chrome", browser.version, "· 1366/320 · keep, discard, apply, abort and pagehide")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--editor", type=Path, required=True)
    parser.add_argument("--sha256", help="Independent SHA-256 of a finished workshop editor")
    if not __debug__:
        parser.error("Run without -O.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="autograde-bulk-guard-") as tmp:
        path = Path(tmp).resolve() / "MAKE-LESSON.html"
        path.write_bytes(checked_editor(args.editor, args.sha256))
        check(path)
