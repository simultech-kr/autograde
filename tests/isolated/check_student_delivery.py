"""Check actual handout bytes, disclosure and stale approval in offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from test_faculty_studio import _run, _save, _student, _verify_download
finally:
    sys.path.pop(0)

# Verify a known build before opening its embedded scripts. No caller-selected pin.
EDITORS = {
    "66b73c96258b0a0094057198cb92e9e432cd14ea5976ae855c34a7b04b8e6eb1": 18_477_456,
    "a4b3fe4975073534e35c6e9508e5ef9fbe522b6c0ac3d35b684b8f2ba92ede3e": 18_477_469,
    "1120a4c6e3bfd3e61323b71f41cedbe59a3a57fd1de13ee79be54ede2bbf4521": 18_477_600,
}
INSTRUCTOR = "Autograde-Instructor-Python.zip"


def _read(home):
    path = home / "MAKE-LESSON.html"
    if (not path.is_file() or path.is_symlink() or path.stat().st_size not in EDITORS.values()):
        raise ValueError("검토한 교수자용 MAKE-LESSON.html 파일을 지정하세요.")
    raw = path.read_bytes()
    if EDITORS.get(sha256(raw).hexdigest()) != len(raw):
        raise ValueError("교수자용 편집기 지문이 다릅니다.")
    return raw


def _inactive(page):
    expect(page.locator("#student-verify")).to_be_disabled()
    assert not page.locator("#student-proof").get_attribute("data-status")


def _disclosure(page):
    get = page.locator
    get("#preset").select_option("addition")
    code = "print(sum(map(int, input().split())))"
    get("button[data-step=keys]").click()
    get("#solution").fill(code)
    get("button[data-step=problem]").click()
    original = get("#task").input_value()
    get("#task").fill(original + "\n~~~python\n" + code + "\n~~~")
    expect(get("#bad")).to_contain_text("문제 설명에 정답 코드")
    expect(get("#bad")).not_to_contain_text(code)
    for selector in ("#approve", "#download", "#student-export", "#studio-check"):
        expect(get(selector)).to_be_disabled()
    _inactive(page)
    get("#fix").click()
    expect(get("#task")).to_be_focused()
    get("#task").fill(original)
    get("button[data-step=grading]").click()
    first = get("#cases details").first
    if not first.evaluate("box=>box.open"):
        first.locator("summary").click()
    hint = first.locator("textarea[name=hint]")
    previous = hint.input_value()
    hint.fill("테스트 -10 1 연습")
    expect(get("#bad")).to_contain_text("항목 1 · 힌트에 비공개 입력")
    expect(get("#bad")).not_to_contain_text("-10 1")
    _inactive(page)
    get("#fix").click()
    expect(hint).to_be_focused()
    hint.fill(previous)
    expect(get("#bad")).to_be_hidden()


def _approve(page):
    get = page.locator
    _inactive(page)
    _run(page, "모의 채점 통과")
    get("#studio-preview").click()
    expect(get("#sample")).to_be_visible()
    get("#close").click()
    _inactive(page)
    get("#approve").check()
    expect(get("#student-verify")).to_be_enabled()
    expect(get("#student-export")).to_be_enabled()


def _select(page, file, status):
    with page.expect_file_chooser(timeout=5000) as select:
        page.locator("#student-verify").click()
    assert select.value.element.get_attribute("id") == "student-proof-file"
    select.value.set_files(file)
    expect(page.locator("#student-proof")).to_have_attribute("data-status", status, timeout=20000)
    expect(page.locator("#student-proof")).to_be_visible()
    expect(page.locator("#student-verify")).to_be_enabled()
    assert not page.locator("#student-proof-file").input_value()


def _layout(page):
    for width, mode in ((320, "dark"), (1366, "light")):
        page.emulate_media(color_scheme=mode)
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, mode)
        for target in ("#student-area", "#student-proof", "#student-verify"):
            assert page.locator(target).evaluate("n=>n.scrollWidth<=n.clientWidth"), (target, width, mode)


def _delivery(page, folder, earlier, lesson):
    get = page.locator
    get("#preset").select_option("bicycle")
    expect(get("#title")).to_have_value(lesson["title"])
    _approve(page)
    private = _save(page, "#download", INSTRUCTOR)
    with ZipFile(BytesIO(private)) as bundle:
        assert json.loads(bundle.read("document.json"))["title"] == lesson["title"]
        assert {"solution.zip", "grading.zip"} <= set(bundle.namelist())
    student = _save(page, "#student-export", "student")
    assert not get("#student-proof").get_attribute("data-status")
    renamed = folder / "수업에 올릴 연습 파일.zip"
    renamed.write_bytes(student)
    _select(page, renamed, "verified")
    _layout(page)
    # Confirming a student ZIP cannot prove that the private draft was saved.
    expect(get("#draft-state")).to_have_attribute("data-status", "pending")
    _verify_download(page, private)
    # Try the right filename with the wrong payload. Re-selecting an identical
    # filename should still run a fresh check after any earlier success.
    name = get("#student-saved").text_content()
    token = sha256(student).hexdigest()[:10]
    assert token in name
    fake = folder / f"Autograde-Student-캠퍼스-자전거-대여료-계산하기-{token}.zip"
    assert fake.name in name
    fake.write_bytes(private)
    _select(page, fake, "private")
    _layout(page)
    corrupt = bytearray(student)
    corrupt[len(corrupt) // 2] ^= 1
    for wrong in (earlier, corrupt, b"", None):
        _select(page, renamed, "verified")
        if wrong is None:
            with fake.open("wb") as oversized:
                oversized.truncate(26 << 20)
        else:
            fake.write_bytes(wrong)
        _select(page, fake, "mismatch")
    _layout(page)
    expect(get("#draft-state")).to_have_attribute("data-status", "verified")
    _select(page, renamed, "verified")
    get("#approve").uncheck()
    _inactive(page)
    get("#approve").check()
    assert not get("#student-proof").get_attribute("data-status")
    _select(page, renamed, "verified")
    get("#title").fill(lesson["title"] + " 수정")
    expect(get("#approve")).not_to_be_checked()
    expect(get("#student-export")).to_be_disabled()
    _inactive(page)
    return student


def check(home):
    raw = _read(home)
    examples = json.loads(raw.split(b"const lessons=")[1].split(b";\nconst el=")[0])
    bike = next(d for d in examples if d["key"] == "bicycle")
    runtime = json.loads(raw.split(b'<script type="application/json" id="runtime">')[1].split(b"</script>")[0])
    del runtime["studentShell"]
    errors = []
    with TemporaryDirectory(prefix="delivery-test-") as ws, sync_playwright() as pw, pw.chromium.launch(
            channel="chrome", headless=True, chromium_sandbox=True) as browser, browser.new_context(
            offline=True, accept_downloads=True, service_workers="block", locale="ko-KR",
            viewport={"width": 1366, "height": 900}) as context:
        folder = Path(ws).resolve()
        editor = folder / "MAKE-LESSON.html"
        editor.write_bytes(raw)
        context.on("weberror", lambda err: errors.append(str(err.error)[:120]))
        context.on("console", lambda item: errors.append(item.text[:120]) if item.type == "error" else None)
        context.on("request", lambda r: errors.append(r.url[:100]) if not r.url.startswith(
            (folder.as_uri() + "/", "blob:null/")) else None)
        page = context.new_page()
        page.goto(editor.as_uri())
        _disclosure(page)
        _approve(page)
        earlier = _save(page, "#student-export", "student")
        page.close()
        page = context.new_page()
        page.goto(editor.as_uri())
        student = _delivery(page, folder, earlier, bike)
        count = _student(student, bike, runtime, context.new_page(), folder / "student.html")
        assert count == 3 and not context.cookies() and not errors, errors[:2]
        print(json.dumps(dict(passed=True, chrome=browser.version, offline=True, disclosure=True,
                              public_examples=count, widths=[320, 1366], checks=["renamed", "private",
                              "old", "corrupt", "empty", "oversized", "approval", "edit"])))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions must be enabled.")
    os.umask(0o077)
    check(args.home.resolve(strict=True))
