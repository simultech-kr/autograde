"""Try the reviewed faculty studio's bulk dialog in offline Chrome.

The temporary page contains instructor material. Only run a trusted studio.
Use --studio-sha256 solely with an independently verified development build.
"""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def approved(path, dev_pin):
    if not dev_pin:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
        try:
            from autograde.python_faculty_studio import BULK_STUDIO_SHA256
        finally:
            sys.path.pop(0)
        dev_pin = BULK_STUDIO_SHA256
    path = Path(os.path.abspath(path))
    if (not re.fullmatch("[a-f0-9]{64}", dev_pin) or path.resolve(strict=True) != path
            or not path.is_file() or path.name != "MAKE-LESSON.html"):
        raise ValueError("Use the reviewed MAKE-LESSON.html and its independent SHA-256.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= 32 << 20:
            raise ValueError("Use a regular studio file.")
        data = source.read(info.st_size + 1)
    if sha256(data).hexdigest() != dev_pin:
        raise ValueError("Studio digest mismatch.")
    return data


def original(page):
    # Capture the raw checkboxes and LF flags too. Re-serializing via current()
    # would hide a change in the uncommitted form.
    return page.evaluate("""() => Array.from(document.querySelectorAll(
        '#edit input,#edit textarea,#edit select,#preset,#approve,#student-export,#download,#draft-state'),
        e => [e.name || e.id, e.value, e.checked, e.disabled, e.id==='draft-state' && e.textContent])""")


def edit_source(page, text):
    page.locator("[data-step=keys]").click()
    page.locator("#solution").fill(text)
    page.locator("[data-step=grading]").click()


def check_fit(page):
    assert page.evaluate("""() => ['html','#bulk-dialog','#bulk-rows'].every(selector => {
        const el = document.querySelector(selector);
        return el.scrollWidth <= el.clientWidth + 1;
    })"""), "Horizontal overflow in the grading dialog"


def open_dialog(page):
    get = page.locator
    get("#bulk-open").click()
    expect(get("#bulk-dialog")).to_be_visible()
    expect(get("#bulk-input")).to_have_value("")
    expect(get("#bulk-format")).to_have_value("lines")
    expect(get("#bulk-weight")).to_have_value("10")
    expect(get("#bulk-lf")).to_be_checked()
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    expect(get("#bulk-review")).not_to_be_checked()
    expect(get("#bulk-apply")).to_be_disabled()
    check_fit(page)


def dismissed(page):
    get = page.locator
    expect(get("#bulk-dialog")).to_be_hidden()
    expect(get("iframe")).to_have_count(0)
    expect(get("#bulk-input")).to_have_value("")
    expect(get("#bulk-task")).to_have_value("")
    expect(get("#bulk-context")).to_have_text("")
    expect(get("#bulk-status")).to_have_text("")
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    expect(get("#bulk-review")).not_to_be_checked()


def generate(page, text, *, state="ready"):
    get = page.locator
    get("#bulk-input").fill(text)
    get("#bulk-run").click()
    expect(get("#bulk-status")).to_have_attribute("data-state", state, timeout=45000)
    expect(get("#bulk-status")).not_to_have_text("")
    expect(get("#bulk-apply")).to_be_disabled()
    if state != "working":
        expect(get("iframe")).to_have_count(0)


def invalid_cases(page):
    get = page.locator
    get("#preset").select_option("addition")
    get("[data-step=grading]").click()
    expect(get("#cases details")).to_have_count(2)
    get("#approve").check()
    before = original(page)
    open_dialog(page)
    page.evaluate("""() => {
      window.firing = 0;
      window.observeFrames = new MutationObserver(records => {
        for (const record of records) {
          for (const n of record.addedNodes) if (n.nodeName === "IFRAME") window.firing++;
        }
      });
      window.observeFrames.observe(document.body, {childList:true, subtree:true});
    }""")
    # Existing public and private cases must both be rejected. Test count is
    # limited across saved + new rows; non-ASCII data also has a byte limit.
    for group, bad, reason in (
        ("lines", "2 3", "기존 테스트 1번"),
        ("lines", "8 9\n-10 1\n", "기존 테스트 2번"),
        ("lines", "7 8\n7 8\n", "2번과 1번"),
        ("lines", "", "비어"),
        ("lines", "8 9\n\n5 6", "비어"),
        ("lines", "8 9\n  \t\n5 6", "비어"),
        ("lines", "8 9\n\n", "비어"),
        ("lines", "\n".join(f"{n} 11" for n in range(49)), "50개"),
        ("lines", "8" * 65536, "65,536"),
        ("lines", "\n".join(str(i) + "가" * 60000 for i in range(6)), "1 MiB"),
        ("blocks", "---\n12 34", "비어"),
        ("blocks", "12 34\n---\n---\n56 78", "비어"),
        ("blocks", "12 34\n---\n", "비어"),
    ):
        get("#bulk-format").select_option(group)
        generate(page, bad, state="error")
        expect(get("#bulk-status")).to_contain_text(reason)
        expect(get("#bulk-rows fieldset")).to_have_count(0)
        assert original(page) == before
    assert page.evaluate("() => { window.observeFrames.disconnect(); return window.firing; }") == 0
    check_fit(page)
    get("#bulk-close").click()
    dismissed(page)
    assert original(page) == before
    print("PASS · invalid lines, duplicate public/private inputs, blocks, counts and UTF-8 before Python startup")


def cancel_and_stale(page):
    get = page.locator
    before = original(page)
    for action in ("stop", "close", "escape"):
        open_dialog(page)
        generate(page, "101 7\n102 7\n103 7", state="working")
        expect(get("iframe").first).to_be_attached()
        if action == "stop":
            get("#bulk-stop").click()
            expect(get("iframe")).to_have_count(0)
            expect(get("#bulk-input")).to_have_value("101 7\n102 7\n103 7")
            expect(get("#bulk-apply")).to_be_disabled()
            expect(get("#bulk-rows fieldset")).to_have_count(0)
        if action == "escape":
            page.keyboard.press("Escape")
        else:
            get("#bulk-close").click()
        dismissed(page)
        assert original(page) == before

    # An in-flight ZIP or draft load can replace underlying fields while
    # a modal is open. Emulate such an edit without dismissing the dialog.
    open_dialog(page)
    generate(page, "11 7\n12 7", state="working")
    get("#solution").evaluate("""box => {
        box.value += '\\n# revised by author';
        box.dispatchEvent(new Event('input', {bubbles:true}));
    }""")
    expect(get("iframe")).to_have_count(0, timeout=30000)
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    expect(get("#bulk-apply")).to_be_disabled()
    expect(get("#cases details")).to_have_count(2)
    expect(get("#solution")).to_have_value(re.compile("revised by author"))
    if get("#bulk-dialog").is_visible():
        get("#bulk-close").click()
    dismissed(page)

    # Even a silent edit that does not emit input must not allow a stale
    # preview to commit. The author's newer draft must survive.
    open_dialog(page)
    generate(page, "14 22")
    get("#bulk-review").check()
    expect(get("#bulk-apply")).to_be_enabled()
    get("#task").evaluate("box => { box.value += '\\n새로운 문제 설명'; }")
    after = original(page)
    get("#bulk-apply").click()
    if get("#bulk-dialog").is_visible():
        expect(get("#bulk-apply")).to_be_disabled()
        get("#bulk-close").click()
    dismissed(page)
    assert original(page) == after
    print("PASS · stop, cancel and Escape remove workers, async edits and silent replacements invalidate stale results")


def review_and_privacy(page):
    get = page.locator
    before = original(page)
    open_dialog(page)
    generate(page, "13 7\nBAD", state="error")
    expect(get("#bulk-status")).to_contain_text("입력 2번")
    assert original(page) == before
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    generate(page, "40 2\n41 2\n")
    expect(get("#bulk-rows fieldset")).to_have_count(2)
    outputs = get("#bulk-rows textarea[name=output]")
    expect(outputs.first).to_have_value("42\n")
    expect(outputs.last).to_have_value("43\n")
    check_fit(page)
    get("#bulk-review").check()
    expect(get("#bulk-apply")).to_be_enabled()
    get("#bulk-weight").fill("11")
    expect(outputs.last).to_have_value("43\n")
    expect(get("#bulk-review")).not_to_be_checked()
    for weight in ("0", "-1", "10001", "1.000000001"):
        get("#bulk-weight").fill(weight)
        expect(get("#bulk-status")).to_have_attribute("data-state", "error")
        expect(get("#bulk-status")).to_contain_text("배점")
        expect(get("#bulk-apply")).to_be_disabled()
        assert original(page) == before
    get("#bulk-weight").fill("1.25")
    get("#bulk-review").check()
    outputs.last.fill("43\n\n")
    expect(get("#bulk-review")).not_to_be_checked()
    expect(get("#bulk-apply")).to_be_disabled()
    get("#bulk-rows details summary").last.click()
    hint = get("#bulk-rows textarea[name=hint]").last
    hint.fill("비밀 테스트 값 40 2")
    expect(get("#bulk-status")).to_have_attribute("data-state", "error")
    expect(get("#bulk-status")).to_contain_text("비공개 입력")
    hint.fill("두 수의 합을 확인하세요.")
    expect(get("#bulk-status")).to_have_attribute("data-state", "ready")
    # Simulate a failed second insertion. A completed first insertion must be
    # rolled back without touching the current task or saved grading rows.
    get("#bulk-review").check()
    get("#cases").evaluate("""el => {
        const append = el.append.bind(el);
        let count = 0;
        el.append = (...args) => {
            if (++count === 2) throw new Error("test: second row could not be inserted");
            append(...args);
        };
    }""")
    try:
        get("#bulk-apply").click()
        expect(get("#bulk-status")).to_have_attribute("data-state", "error")
        expect(get("#bulk-status")).to_contain_text("기존 과제")
        assert original(page) == before
    finally:
        get("#cases").evaluate("el => { delete el.append; }")
    if not get("#bulk-task").is_visible():
        get("#bulk-problem summary").click()
    get("#bulk-task").fill("비공개 입력과 동일한 내용 41 2")
    expect(get("#bulk-status")).to_have_attribute("data-state", "error")
    expect(get("#bulk-status")).to_contain_text("비공개 입력")
    expect(get("#bulk-apply")).to_be_disabled()
    assert original(page) == before
    get("#bulk-input").fill("40 21")
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    expect(get("#bulk-apply")).to_be_disabled()
    expect(get("#bulk-preview")).to_be_hidden()
    get("#bulk-close").click()
    dismissed(page)
    assert original(page) == before
    print("PASS · failed Python row, retries, weights, edited expectations, insertion rollback and private data")


def multiline(page):
    get = page.locator
    edit_source(page, "import sys\nprint(repr(sys.stdin.read()))\n")
    before = original(page)
    open_dialog(page)
    get("#bulk-format").select_option("blocks")
    generate(page, "alpha\n beta\n---\ngamma\n\ndelta\n")
    expect(get("#bulk-rows fieldset")).to_have_count(2)
    outputs = get("#bulk-rows textarea[name=output]")
    expect(outputs.first).to_have_value("'alpha\\n beta\\n'\n")
    expect(outputs.last).to_have_value("'gamma\\n\\ndelta\\n'\n")
    get("#bulk-format").select_option("lines")
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    get("#bulk-lf").uncheck()
    generate(page, "left---right")
    expect(outputs.first).to_have_value("'left---right'\n")
    get("#bulk-lf").check()
    expect(get("#bulk-rows fieldset")).to_have_count(0)
    get("#bulk-close").click()
    dismissed(page)
    assert original(page) == before
    print("PASS · multiline grouping, preserved whitespace, exact LF behavior and invalidation")


def check(path):
    errors = []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser, \
            browser.new_context(offline=True, service_workers="block", locale="ko-KR") as ctx:
        ctx.on("weberror", lambda _: errors.append("script"))
        ctx.on("request", lambda r: errors.append("network") if r.url.startswith(("http:", "https:")) else None)
        page = ctx.new_page()
        page.on("download", lambda _: errors.append("unexpected download"))
        page.goto(path.as_uri())
        invalid_cases(page)
        cancel_and_stale(page)
        page.set_viewport_size({"width": 320, "height": 720})
        page.emulate_media(color_scheme="dark")
        review_and_privacy(page)
        page.set_viewport_size({"width": 1366, "height": 810})
        page.emulate_media(color_scheme="light")
        multiline(page)
        expect(page.locator("iframe")).to_have_count(0)
        assert not errors, errors
    print("PASS · offline desktop and 320 px dark mobile without downloads or network")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O.")
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--studio", type=Path, required=True)
    parser.add_argument("--studio-sha256", help="Independently checked development digest only")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="autograde-bulk-") as directory:
        path = Path(directory).resolve() / "MAKE-LESSON.html"
        path.write_bytes(approved(args.studio, args.studio_sha256))
        check(path)
