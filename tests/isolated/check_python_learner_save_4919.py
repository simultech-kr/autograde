"""Offline Chrome check for the separately issued student bicycle exercise.

Pass the reviewed student --source ZIP, --candidate ZIP and a new --evidence folder.
All code, files and browser profiles used during this check are synthetic and temporary.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
try:
    from scripts import build_python_learner_save_4919 as student
    from check_python_first_lab import offline
finally:
    del sys.path[:2]


def handout(source, candidate):
    raw = student._read(candidate.absolute(), student.LIMIT)
    assert raw == student.build(source)
    with ZipFile(BytesIO(raw)) as archive:
        assert archive.namelist() == [student.PAGE] and not archive.comment
        html = archive.read(student.PAGE)
    with ZipFile(source) as original:
        before = original.read(student.PAGE)
    # All public lesson data, notices, WASM, worker and bridge must remain byte-identical.
    assert html.partition(b'<script type="application/json"')[2].partition(b"<script>")[0] == (
        before.partition(b'<script type="application/json"')[2].partition(b"<script>")[0])

    def shell(page):
        head, _, script = page.partition(b"<script>")
        pin = b"sha256-" + b64encode(sha256(script.partition(b"</script>")[0]).digest())
        assert head.count(pin) == 1
        return head.replace(pin, b"PIN")

    assert shell(before) == shell(html)
    return html, sha256(raw).hexdigest()


def warn(page):
    return page.evaluate("!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))")


def layout(page, evidence, mode):
    for width, theme in [(320, "dark"), (375, "light"), (768, "dark"), (1366, "light")]:
        page.set_viewport_size({"width":width, "height":820})
        page.emulate_media(color_scheme=theme)
        assert page.evaluate("""document.documentElement.scrollWidth <= innerWidth &&
          [...document.querySelectorAll('button:not([hidden]),#saveNote')].every(el=>{
            const r=el.getBoundingClientRect();return r.left>=-1 && r.right<=innerWidth+1
          })""")
        if width in (320, 1366):
            page.screenshot(path=evidence / f"{mode}-{width}.png", full_page=True)


def exercise(page, folder, evidence):
    find = page.locator
    source = find("#source")
    note = find("#saveNote")
    ack = find("#ackDownload")
    submit = find("#modal .solid")
    starter = source.input_value()
    assert starter and not warn(page)
    def clean():
        return page.evaluate("localStorage.length === 0 && sessionStorage.length === 0")

    assert clean()
    code = "# 연습 파일 ①\n" + starter
    source.click()
    source.fill(code)
    assert warn(page)
    source.fill(starter)
    assert not warn(page)
    source.fill(code)
    prompts = []

    def dismiss(dialog):
        prompts.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", dismiss)
    with page.expect_event("dialog"):
        page.evaluate("() => { location.reload(); }")
    assert prompts == ["beforeunload"]
    expect(source).to_have_value(code)
    source.select_text()
    page.keyboard.insert_text("A" * 24001)
    expect(source).to_have_value(code)
    expect(find("#status")).to_contain_text("24,000자")
    source.press("Control+s")
    expect(find("#dialog-title")).to_have_text("main.py 저장")
    expect(find("#body")).to_contain_text("공용 PC")
    expect(find("#body")).to_contain_text("과제가 제출되지는 않습니다")
    layout(page, evidence, "notice")
    page.keyboard.press("Escape")
    assert warn(page)
    expect(ack).to_be_hidden()
    page.evaluate("""() => {
        const original=URL.createObjectURL;
        URL.createObjectURL=()=>{URL.createObjectURL=original;throw new Error('unavailable')};
    }""")
    source.press("Control+s")
    submit.click()
    expect(note).to_contain_text("다운로드 설정")
    expect(ack).to_be_hidden()
    assert warn(page)
    # No callback from the browser on cancellation. A click alone cannot clear the guard.
    page.evaluate("""() => {
        const original=HTMLAnchorElement.prototype.click;
        HTMLAnchorElement.prototype.click=function(){HTMLAnchorElement.prototype.click=original};
    }""")
    source.press("Control+s")
    submit.click()
    assert warn(page)
    expect(note).to_contain_text("취소했다면")
    source.fill(code + "# 추가\n")
    expect(ack).to_be_hidden()
    source.fill(code)
    source.press("Meta+s")
    expect(find("#modal")).to_be_visible()
    with page.expect_download() as transfer:
        submit.click()
    download = transfer.value
    assert download.suggested_filename == "main.py"
    assert download.path().read_bytes() == code.encode("utf-8")
    copy = folder / "main.py"
    download.save_as(copy)
    assert warn(page)
    expect(note).to_contain_text("취소했다면")
    expect(ack).to_be_visible()
    layout(page, evidence, "requested")
    ack.click()
    assert not warn(page)
    source.fill(code + "# 새 변경\n")
    assert warn(page)
    expect(ack).to_be_hidden()
    find("#clear").click()
    page.get_by_role("button", name="취소").click()
    assert warn(page)
    find("#clear").click()
    submit.click()
    assert not warn(page) and clean()
    expect(source).to_have_value(starter)
    page.reload()
    assert prompts == ["beforeunload"]
    find("#replace").click()
    find("#codeFile").set_input_files(copy)
    expect(find("#importPreview")).to_have_text(code)
    find("#applyImport").click()
    expect(source).to_have_value(code)
    assert not warn(page)
    expect(note).to_contain_text("불러왔습니다")

    source.fill("while True:\n    pass\n")
    source.press("Control+Enter")
    expect(find("#stop")).to_be_visible()
    source.press("Meta+s")
    expect(find("#modal")).to_be_hidden()
    expect(note).to_contain_text("실행을 중지한 뒤")
    expect(find("#export")).to_be_disabled()
    find("#stop").click()
    expect(note).to_contain_text("변경사항")
    expect(find("#export")).to_be_enabled()
    expect(find("iframe")).to_have_count(0)
    solution = (ROOT / "src/autograde/workshops/python_bicycle/instructor/solution.py").read_text(encoding="utf-8")
    source.fill(solution)
    find("#run").click()
    expect(find("#count")).to_have_text("3 / 3 통과", timeout=40_000)
    expect(find("#feedback")).to_contain_text("아직 제출되지 않았습니다")
    assert warn(page)
    find("#export").click()
    with page.expect_download() as transfer:
        submit.click()
    assert transfer.value.path().read_bytes() == solution.encode()
    assert warn(page)
    source.fill(code)
    expect(ack).to_be_hidden()
    assert not warn(page)
    source.fill("print('my draft')")
    find("#history").click()
    page.get_by_role("button", name="실행 1회").click()
    page.get_by_role("button", name="코드 가져오기").click()
    expect(find("#dialog-title")).to_have_text("실행 기록을 가져올까요?")
    page.get_by_role("button", name="취소").click()
    expect(source).to_have_value("print('my draft')")
    with page.expect_event("dialog"):
        page.close(run_before_unload=True)
    assert prompts == ["beforeunload", "beforeunload"]
    expect(source).to_have_value("print('my draft')")
    source.fill(code)
    assert not warn(page)
    find("#custom").click()
    find("#body textarea").fill("7890")
    page.keyboard.press("Escape")
    assert warn(page)
    find("#clear").click()
    submit.click()
    expect(find("#history")).to_be_disabled()
    expect(find("#count")).to_be_empty()
    expect(source).to_have_value(starter)
    expect(ack).to_be_hidden()
    find("#custom").click()
    assert "7890" not in find("#body textarea").input_value()
    page.keyboard.press("Escape")
    page.reload()
    assert prompts == ["beforeunload", "beforeunload"] and not warn(page) and clean()


def run(source, candidate, evidence):
    html, digest = handout(source, candidate)
    evidence.mkdir(mode=0o700, parents=True, exist_ok=False)
    with TemporaryDirectory() as folder, sync_playwright() as pw, pw.chromium.launch(channel="chrome") as browser:
        dest = Path(folder).resolve() / student.PAGE
        dest.write_bytes(html)
        with offline(browser, dest) as context:
            page = context.new_page()
            failures = []
            page.on("console", lambda msg: failures.append(msg.text[:150]) if msg.type == "error" else None)
            page.goto(dest.as_uri())
            exercise(page, dest.parent, evidence)
            assert not failures, failures
        result = dict(passed=True, synthetic=True, production_approved=False, browser=browser.version,
                      sha256=digest, source_sha256=student.SOURCE_PIN, network_requests=0,
                      widths=[320,375,768,1366], shortcuts=["Control+S","Meta+S"], public_tests_passed=3,
                      download_bytes_verified=True, reopened_copy=True, blocked_during_execution=True,
                      simulated_blocked_download=True, history_overwrite_guard=True, oversized_paste_guard=True,
                      cancelled_reload=True, cancelled_close=True, confirmed_by_student=True, end_clears=True)
        (evidence / "verified.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not disable assertions for the browser check")
    parser = ArgumentParser(allow_abbrev=False)
    for arg in ("source", "candidate", "evidence"):
        parser.add_argument("--" + arg, type=Path, required=True)
    run(**vars(parser.parse_args()))
