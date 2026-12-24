"""Exercise encrypted recovery and actual download verification in both faculty editors."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


PASSWORD = "Mock-강의-Draft-Only-947"
PRIVATE = "PRIVATE_CASE_73_YELLOW"
WORK = "INCOMPLETE_TASK_91_GREEN"
WIDTHS = (1366, 320)


def _state(page, status):
    expect(page.locator("#draft-state")).to_have_attribute("data-status", status, timeout=15_000)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # Replacing the draft or closing the tab must still warn after an unconfirmed download.
    assert page.evaluate("""() => !window.dispatchEvent(new Event('beforeunload', {cancelable:true}))""") == (
        status in ("dirty", "pending")
    )


def _empty_secrets(page):
    expect(page.locator("#draft-dialog")).not_to_be_visible()
    for name in ("draft-password", "draft-repeat"):
        expect(page.locator("#" + name)).to_have_value("")
    assert page.evaluate("!localStorage.length && !sessionStorage.length")


def _snapshot(page):
    # Read the form controls, not the grade model. A typed LF and the extra-LF
    # checkbox must survive independently, as must blank numeric inputs.
    return page.locator("#edit").evaluate("""root =>
      Array.from(root.querySelectorAll('input,textarea,select'), field =>
        [field.name || field.id, field.type === 'checkbox' ? field.checked : field.value])""")


def _confirm(page, selector, accept=False):
    events = []

    def decide(dialog):
        events.append(dialog.type)
        dialog.accept() if accept else dialog.dismiss()

    page.on("dialog", decide)
    try:
        page.locator(selector).click()
    finally:
        page.remove_listener("dialog", decide)
    assert events == ["confirm"], events


def _choose(page, button, field, files):
    with page.expect_file_chooser() as chooser:
        page.locator("#" + button).click()
    assert chooser.value.element.get_attribute("id") == field
    chooser.value.set_files(files)


def _file(name, body):
    return dict(name=name, mimeType="application/octet-stream", buffer=body)


def _select(page, saved):
    _choose(page, "draft-open", "draft-file", saved)
    expect(page.locator("#draft-dialog")).to_be_visible()
    expect(page.locator("#draft-password")).to_have_value("")
    expect(page.locator("#draft-repeat")).not_to_be_visible()


def _unlock(page, password=PASSWORD, fail=False):
    page.locator("#draft-password").fill(password)
    page.locator("#draft-submit").click()
    if fail:
        expect(page.locator("#draft-error")).to_have_text(re.compile(r"\S"), timeout=15_000)
        expect(page.locator("#draft-dialog")).to_be_visible()
    else:
        _state(page, "clean")
        _empty_secrets(page)
        expect(page.locator("#problem")).to_be_visible()
        expect(page.locator("#approve")).not_to_be_checked()
        if page.locator("#student-export").count():
            expect(page.locator("#student-export")).to_be_disabled()


def _save(page):
    page.locator("#draft-save").click()
    expect(page.locator("#draft-password")).to_have_attribute("type", "password")
    expect(page.locator("#draft-repeat")).to_have_attribute("type", "password")
    for key in ("#draft-password", "#draft-repeat"):
        page.locator(key).fill(PASSWORD)
    with page.expect_download(timeout=20_000) as event:
        page.locator("#draft-submit").click()
    name = event.value.suggested_filename
    raw = event.value.path().read_bytes()
    assert name.startswith("Autograde-Instructor-") and name.endswith(".agdraft")
    assert len(raw) > 64
    for marker in (PRIVATE, WORK, PASSWORD):
        assert marker not in name and marker.encode() not in raw
    _state(page, "pending")
    _empty_secrets(page)
    return _file(name, raw)


def _changed(saved):
    body = saved["buffer"]
    return _file(saved["name"], body[:-1] + bytes([body[-1] ^ 1]))


def _verify(page, saved):
    _choose(page, "draft-verify", "draft-proof-file", _changed(saved))
    expect(page.locator("#draft-state")).to_contain_text(re.compile("다른 파일|일치하지"))
    _state(page, "pending")
    _choose(page, "draft-verify", "draft-proof-file", saved)
    _state(page, "verified")


def _incomplete(page):
    q = page.locator
    q("#blank").click()
    q("#task").fill(WORK + "\n나중에 작성\n")
    q("[data-step=keys]").click()
    q("#solution").fill("print('" + PRIVATE + "')\n")
    q("[data-step=grading]").click()
    q("#expected").fill("")
    for idx, scope in enumerate(("exercise", "private", "public")):
        if idx:
            q("#add").click()
        row = q("#cases details").nth(idx)
        if not row.evaluate("e => e.open"):
            row.locator("summary").click()
        row.locator("[name=title]").fill("" if not idx else PRIVATE + str(idx))
        row.locator("[name=scope]").select_option(scope)
        row.locator("[name=weight]").fill("" if idx == 1 else "20.75")
        row.locator("[name=input]").fill(f"{idx}\n\n")
        row.locator("[name=inputLF]").set_checked(idx != 1)
        row.locator("[name=output]").fill("결과\n")
        row.locator("[name=outputLF]").set_checked(idx == 1)
        row.locator("[name=evaluation]").fill(f"조건 {idx}")
        row.locator("[name=hint]").fill("둘째 줄\n끝")
    _state(page, "dirty")
    expect(q("#download")).to_be_disabled()
    assert q("#title").input_value() == q("#expected").input_value() == ""
    return _snapshot(page)


def _draft(page, pictures, width):
    expected = _incomplete(page)
    q = page.locator
    q("#draft-save").click()
    expect(q("#draft-dialog")).to_be_visible()
    assert q("#draft-dialog").evaluate("e => e.scrollWidth <= e.clientWidth")
    page.screenshot(path=pictures / f"save-{width}.png")
    q("#draft-password").fill(PASSWORD)
    q("#draft-repeat").fill(PASSWORD + "x")
    q("#draft-submit").click()
    expect(q("#draft-error")).to_have_text(re.compile(r"\S"))
    q("#draft-cancel").click()
    _empty_secrets(page)
    _state(page, "dirty")
    first = _save(page)
    _confirm(page, "#blank")
    assert _snapshot(page) == expected
    q("#expected").fill("1")
    _state(page, "dirty")
    assert not q("#draft-verify").is_visible() or q("#draft-verify").is_disabled()
    q("#expected").fill("")
    assert _snapshot(page) == expected
    saved = _save(page)
    assert first["buffer"] != saved["buffer"]
    _verify(page, saved)
    assert _snapshot(page) == expected
    return saved, expected


def _recover(page, saved, expected, pictures, width):
    q = page.locator
    _state(page, "clean")
    assert _snapshot(page) != expected
    _select(page, saved)
    _unlock(page, PASSWORD + "-wrong", fail=True)
    _unlock(page)
    assert _snapshot(page) == expected
    expect(q("#download")).to_be_disabled()
    page.evaluate("scrollTo(0,0)")
    page.screenshot(path=pictures / f"restored-{width}.png")

    q("#title").fill("보존할 작업")
    preserved = _snapshot(page)
    _choose(page, "draft-open", "draft-file", [])
    assert _snapshot(page) == preserved
    _choose(page, "draft-open", "draft-file", _file(saved["name"], b""))
    expect(q("#fileIssue")).to_have_text(re.compile(r"\S"))
    _state(page, "dirty")
    assert _snapshot(page) == preserved
    _select(page, _changed(saved))
    _unlock(page, fail=True)
    assert _snapshot(page) == preserved
    q("#draft-cancel").click()
    _empty_secrets(page)
    _state(page, "dirty")
    _confirm(page, "#blank")
    assert _snapshot(page) == preserved
    _confirm(page, "#blank", accept=True)


def _empty_tests(page):
    page.locator("[data-step=grading]").click()
    _confirm(page, "#cases .remove", accept=True)
    expect(page.locator("#cases details")).to_have_count(0)
    fields = _snapshot(page)
    saved = _save(page)
    _verify(page, saved)
    page.locator("#preset").select_option("addition")
    _select(page, saved)
    _unlock(page)
    assert _snapshot(page) == fields
    expect(page.locator("#cases details")).to_have_count(0)


def _zip(page):
    q = page.locator
    q("#preset").select_option("addition")
    q("#title").fill("합계 확인 147")
    q("#approve").check()
    # A complete, approved assignment can also be saved as an encrypted draft.
    # Restoring it must never transfer the instructor's release decision.
    accepted = _snapshot(page)
    saved = _save(page)
    _verify(page, saved)
    q("#blank").click()
    _select(page, saved)
    _unlock(page)
    assert _snapshot(page) == accepted
    expect(q("#download")).to_be_disabled()
    q("#title").fill("합계 확인 147 · 재검토")
    q("#approve").check()
    with page.expect_download(timeout=20_000) as download:
        q("#download").click()
    raw = download.value.path().read_bytes()
    with ZipFile(BytesIO(raw)) as archive:
        assert json.loads(archive.read("document.json"))["title"] == "합계 확인 147 · 재검토"
    _state(page, "pending")
    _verify(page, _file(download.value.suggested_filename, raw))
    q("#title").fill("합계 확인 수정")
    _state(page, "dirty")
    expect(q("#approve")).not_to_be_checked()
    _empty_secrets(page)


def _public_boundary(page, studio):
    # An export must enforce the same rules even if button state is stale.
    failures = page.evaluate(r"""async studio => {
      const errors=[];
      const solution=structuredClone(lessons[0]);
      solution.task+='\n'+solution.solution;
      const hint=structuredClone(lessons[0]);
      const hidden=hint.tests.find(test=>!test.public);
      hidden.input='387 456\n';
      hidden.hint='확인하세요\n'+hidden.input;
      for (const exercise of [solution,hint]) {
        const checks=[validate];
        if(studio) checks.push(studentPracticeZip);
        for (const check of checks) {
          try { await check(exercise); errors.push('miss'); }
          catch(error) { errors.push(error.message); }
        }
      }
      return errors;
    }""", studio)
    count = 2 if studio else 1
    assert len(failures) == count * 2
    assert all("정답" in e for e in failures[:count])
    assert all("비공개 입력" in e and "387" not in e for e in failures[count:])


def run(editor: Path, pictures: Path):
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    pictures.mkdir(mode=0o700, exist_ok=True)
    if any(pictures.iterdir()):
        raise ValueError("Use an empty screenshot directory")
    url = editor.as_uri()
    errors = []
    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome") as browser:
        for width in WIDTHS:
            with browser.new_context(offline=True, accept_downloads=True, service_workers="block", locale="ko-KR",
                                     viewport={"width": width, "height": 860},
                                     color_scheme="light" if width == 1366 else "dark") as context:
                context.on("request", lambda r: errors.append("network") if r.url != url else None)
                context.on("weberror", lambda _: errors.append("page error"))
                context.set_default_timeout(8_000)
                page = context.new_page()
                page.on("websocket", lambda _: errors.append("socket"))
                page.goto(url)
                assert not page.evaluate("navigator.onLine")
                studio = bool(page.locator("#student-export").count())
                _public_boundary(page, studio)
                saved, expected = _draft(page, pictures, width)
                page.close()
                second = context.new_page()
                second.on("websocket", lambda _: errors.append("socket"))
                second.goto(url)
                _recover(second, saved, expected, pictures, width)
                _empty_tests(second)
                _zip(second)
                assert not context.cookies() and not errors, errors
        return dict(passed=True, offline=True, widths=WIDTHS, studio=studio, chrome=browser.version,
                    editor_sha256=sha256(editor.read_bytes()).hexdigest(), production_approved=False,
                    checks=["incomplete", "empty_tests", "line_endings", "new_tab", "wrong_password_retry",
                            "cancel", "tamper", "missing_file", "same_size_mismatch", "approval_reset",
                            "verified_zip", "no_storage", "answer_and_private_input_rejected"])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Provide the rendered faculty HTML and a fresh screenshot folder")
    print(json.dumps(run(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve())))
