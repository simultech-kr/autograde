"""Check custom cases, interruptions and seat handoff in the standalone Chrome lab."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from playwright.sync_api import expect, sync_playwright


def check_import(page, initial_code):
    """Preserve the current draft, history and lesson through local file selection."""
    get = page.locator
    source, message = get("#source"), get("#importMessage")
    apply, preview = get("#applyImport"), get("#importPreview")
    edited = initial_code + "# 작성 중\n"
    corrected = initial_code.replace("current += 1", "current += 1\n        else:\n            current = 0")
    code = corrected + '# <i id="student-tag">학생 코드</i>\n'
    source.fill(edited)

    def choose(name, data):
        with page.expect_file_chooser() as event:
            if get("#modal").is_visible():
                page.get_by_role("button", name="다시 선택", exact=True).click()
            else:
                get("#replace").click()
                get("#importCode").click()
        event.value.set_files({"name": name, "mimeType": "text/plain", "buffer": data})
        expect(get("#source")).to_have_value(edited)
        expect(get("iframe")).to_have_count(0)

    for filename, data, feedback in [
        ("main.py.txt", b"print(1)", ".py"),
        ("main.py", b"\xff\xfe", "UTF-8"),
        ("main.py", b"\xef\xbb\xbf \r\n\t", "비어"),
        ("main.py", b"print(0)\0", "제어 문자"),
        ("main.py", b"# " + "\u202e".encode(), "제어 문자"),
        ("main.py", b"#"*24001, "24,000"),
        ("main.py", b"#"*80000, "24,000"),
    ]:
        choose(filename, data)
        expect(message).to_contain_text(feedback)
        expect(preview).to_be_hidden()
        expect(apply).to_be_disabled()

    choose("main.py", b"def booking(seats, people, minutes):\n    return 'OK'\n")
    expect(message).to_contain_text("녹음실 예약 판정")
    expect(get("#body")).to_contain_text("가장 긴 연속 수신 기록")
    expect(get("#draftWarning")).to_be_visible()
    page.keyboard.press("Escape")
    expect(source).to_have_value(edited)
    expect(get("#importPreview")).to_have_count(0)

    # A second selection supersedes a slow read, even if the first resolves last.
    page.evaluate("""() => {
      const read = File.prototype.arrayBuffer;
      File.prototype.arrayBuffer = function() {
        File.prototype.arrayBuffer = read;
        return new Promise(resolve => window.completeRead = () => resolve(read.call(this)));
      };
    }""")
    choose("main.py", b"# outdated")
    expect(apply).to_be_disabled()
    choose("main (1).py", b"\xef\xbb\xbf" + code.replace("\n", "\r\n").encode())
    expect(apply).to_be_enabled()
    page.evaluate("completeRead()")
    assert preview.text_content() == code
    expect(get("#student-tag")).to_have_count(0)
    expect(get("#draftWarning")).to_be_visible()
    expect(message).to_contain_text("main (1).py")
    apply.click()
    expect(source).to_have_value(code)
    expect(get("#count")).to_have_text("")
    expect(get("iframe")).to_have_count(0)
    get("#history").click()
    expect(get("#body button")).to_have_count(1)
    page.keyboard.press("Escape")
    get("#run").click()
    expect(get("#count")).to_have_text("3 / 3 통과", timeout=16_000)
    expect(get("#status")).to_contain_text("이전 최고 2 / 3")
    get("#replace").click()
    page.get_by_role("button", name="파일 열기 전 코드로 되돌리기").click()
    get("#modal .solid").click()
    expect(source).to_have_value(edited)
    expect(get("#count")).to_have_text("")

    # Even the unapplied preview must be discarded on seat handoff.
    choose("main.py", code.encode())
    expect(preview).to_be_visible()
    page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
    expect(get("#importPreview")).to_have_count(0)
    expect(get("#codeFile")).to_have_count(0)
    expect(get("#history")).to_be_disabled()
    expect(source).to_have_value(initial_code)


def exercise(page):
    get = page.locator
    source, dialog, run = get("#source"), get("#modal"), get("#run")
    custom, field = get("#custom"), get("#modal textarea")
    action, result = get("#modal .solid"), get("#modal .output")
    initial_code = source.input_value()
    marker = "이전 학생의 예시"
    loop = "while True:\n    pass\n"
    literal = '<b id="student-output">학습자 출력</b>'

    def idle():
        expect(get("iframe")).to_have_count(0)
        expect(run).to_be_enabled()
        expect(source).to_be_editable()
        expect(get("#stop")).to_be_hidden()

    def clean():
        idle()
        expect(dialog).to_be_hidden()
        expect(source).to_have_value(initial_code)
        expect(get("#history")).to_be_disabled()
        expect(get("#count")).to_have_text("")
        assert marker not in get("body").text_content()
        custom.click()
        expect(field).to_have_value("4\n75 80 20 99\n")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()

    def manual(expected):
        action.click()
        expect(result).to_have_text(expected, timeout=16_000)
        expect(field).to_be_editable()
        expect(action).to_have_text("입력 실행")
        expect(get("iframe")).to_have_count(0)

    # Extra runs can be repeated without advancing the scored exercise counter.
    run.click()
    expect(get("#count")).to_have_text("2 / 3 통과", timeout=16_000)
    before = get("#status").text_content()
    custom.click()
    field.fill("3\n90 80 70\n")
    manual("3")
    field.fill("2\n69 39\n")
    expect(result).to_contain_text("입력이 바뀌었습니다")
    manual("0")
    get("#close").click()
    expect(get("#status")).to_have_text(before)
    expect(get("#count")).to_have_text("2 / 3 통과")
    get("#history").click()
    expect(get("#body button")).to_have_count(1)
    page.keyboard.press("Escape")

    source.fill(loop)
    custom.click()
    expect(field).to_have_value("2\n69 39\n")
    action.click()
    expect(field).not_to_be_editable()
    expect(action).to_have_text("실행 중지")
    action.click()
    expect(result).to_contain_text("중지했습니다")
    expect(field).to_be_editable()
    expect(get("iframe")).to_have_count(0)
    action.click()
    expect(get("iframe")).to_have_count(1)
    page.keyboard.press("Escape")
    idle()

    check_import(page, initial_code)
    clean()

    # Switch lessons without waiting for the interrupted result to arrive.
    source.fill(f"print({marker!r})")
    run.click()
    expect(get("iframe")).to_have_attribute("sandbox", "allow-scripts")
    get("#lessons button").nth(1).click()
    idle()
    expect(get("#count")).to_have_text("")
    expect(get("#history")).to_be_disabled()
    source.fill(loop)
    started = monotonic()
    run.click()
    expect(get("#rules")).to_be_disabled()
    expect(get("#status")).to_contain_text("12초가 지나", timeout=17_000)
    elapsed = monotonic() - started
    assert elapsed >= 11.5, elapsed
    idle()
    expect(get("#history")).to_be_disabled()
    expect(get("#count")).to_have_text("")

    source.fill(f"print({literal!r})")
    run.click()
    expect(get("#actual")).to_have_text(literal, timeout=16_000)
    expect(get("#student-output")).to_have_count(0)
    expect(get("#status")).to_contain_text("실행 1회")
    custom.click()
    manual(literal)
    expect(get("#student-output")).to_have_count(0)
    get("#close").click()
    idle()

    # Include native keyboard edits so undo/redo is genuinely exercised.
    get("#lessons button").first.click()
    source.fill(f"print({marker!r})")
    source.press_sequentially(" # previous user")
    get("#clear").click()
    action.click()
    clean()
    for shortcut in ("Meta+z", "Control+z", "Meta+Shift+z", "Control+Shift+z"):
        source.press(shortcut)
        expect(source).to_have_value(initial_code)

    # Explicit lifecycle events also exercise cleanup if Chrome disables BFCache.
    source.fill(loop)
    custom.click()
    field.fill(marker)
    action.click()
    expect(get("iframe")).to_have_count(1)
    page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}))")
    clean()
    source.fill(f"print({marker!r})")
    page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted:true}))")
    clean()
    run.click()
    expect(get("#count")).to_have_text("2 / 3 통과", timeout=16_000)
    expect(get("#status")).to_contain_text("실행 1회")
    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                            !(await indexedDB.databases()).length && !(await caches.keys()).length""")
    page.reload()
    clean()
    return round(elapsed, 2)


def run(path: Path):
    if not __debug__:
        raise ValueError("Run with assertions enabled")
    data = path.read_bytes()
    errors = []
    with TemporaryDirectory() as scratch, sync_playwright() as pw:
        target = Path(scratch).resolve() / "좌석 교대.html"
        target.write_bytes(data)
        url = target.as_uri()
        with pw.chromium.launch(channel="chrome", headless=True) as browser, browser.new_context(
                locale="ko-KR", offline=True, service_workers="block") as context:
            context.set_default_timeout(8_000)
            context.on("request", lambda req: errors.append(req.url[:120])
                       if req.url != url and not req.url.startswith(("blob:", "data:")) else None)
            context.on("weberror", lambda error: errors.append(str(error.error)[:300]))
            context.on("console", lambda msg: errors.append(msg.text[:300]) if msg.type == "error" else None)
            page = context.new_page()
            page.on("websocket", lambda _: errors.append("websocket"))
            page.goto(url)
            assert page.evaluate("location.protocol==='file:' && !navigator.onLine")
            elapsed = exercise(page)
            assert not context.cookies() and len(context.pages) == 1 and page.url == url
            assert not errors, errors
            return dict(ok=True, sha256=hashlib.sha256(data).hexdigest(), chrome=browser.version,
                        offline=True, custom=True, file_import=True, timeout_seconds=elapsed, recovered=True,
                        undo_after_clear=True, seat_reset=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", type=Path, required=True)
    print(json.dumps(run(parser.parse_args().page)))
