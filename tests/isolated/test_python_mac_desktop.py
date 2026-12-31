"""Opt-in GUI acceptance for the packaged IDE, with synthetic students on loopback."""
import base64
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "src/autograde/workshops/python_bicycle/instructor"


def _until(page, check, label, seconds=45):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        page.wait_for_timeout(200)
    pytest.fail("IDE timed out at " + label, pytrace=False)


def _visible(page, selector):
    # The webview document is replaced on every assignment or grading update.
    from playwright.sync_api import Error
    for frame in page.frames:
        try:
            element = frame.locator(selector).first
            if element.is_visible():
                return element
        except Error:
            if not frame.is_detached():
                raise


def _action(page, selector):
    # The webview is a nested out-of-process iframe. Dispatch the actual
    # button's activation without targeting coordinates in the desktop.
    _until(page, lambda: _visible(page, selector), selector).evaluate("button => button.click()")


def _receive(page, seat, issue_code, *, starter_token="rental_fee"):
    workspace = seat / "current/workspace"
    page.wait_for_selector(".monaco-workbench .part.editor", timeout=60_000)
    assert "/workbench.html" in page.url and " IDE Dev" not in page.title()
    _action(page, "button[data-action=manageTrust]")
    trust = page.get_by_role("button", name=re.compile("^(Trust|신뢰)$")).first
    trust.wait_for(timeout=10_000)
    assert workspace.resolve() == workspace and not any(workspace.iterdir())
    # A backdrop click can race the trust editor repaint and leave the home tab covered.
    # Confirm the trust change before asking the server to issue any one-use code.
    from playwright.sync_api import expect
    trust.click()
    status = page.get_by_text(re.compile("^(You trust this folder|이 폴더를 신뢰합니다[.]?)$")).first
    expect(status).to_be_visible(timeout=15_000)
    modal = page.locator(".monaco-modal-editor-block:visible")
    if modal.count():
        modal.locator('[aria-label^="Close Modal Editor"], [aria-label^="모달 편집기 닫기"]').first.click(timeout=10_000)
        expect(modal).to_have_count(0, timeout=10_000)
    home = page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first
    if home.is_visible() and home.get_attribute("aria-selected") != "true":
        home.click()
    field = _until(page, lambda: _visible(page, "#claim-code:enabled"), "trusted learning home")
    try:
        field.fill(issue_code())
        _action(page, "form[data-form=claim] button[type=submit]")
    except Exception:
        pytest.fail("Could not enter the disposable classroom code", pytrace=False)
    editor = page.locator('.monaco-editor[data-uri$="/main.py"]:visible').first
    editor.wait_for(timeout=45_000)
    entry, = workspace.rglob("main.py")
    assert entry.resolve().is_relative_to(workspace) and starter_token in entry.read_text()
    # A missing Oniguruma WASM leaves an editable but unhighlighted text file.
    tokens = editor.locator(".view-lines span[class^=mtk]")
    _until(page, lambda: tokens.evaluate_all("els => new Set(els.map(e => e.className)).size") >= 4,
           "Python syntax highlighting")
    return entry, editor


def _dismiss_toasts(page):
    # Dismiss transient notices as a presenter would, without altering the page
    # or switching off the shared-seat notice in the student's installation.
    toasts = page.locator(".notification-toast:visible")
    if toasts.count():
        page.locator('.tab[role=tab][aria-selected=true]').first.press("Escape")
        toasts.first.wait_for(state="hidden", timeout=20_000)


def _capture(page, destination):
    _dismiss_toasts(page)
    page.screenshot(path=destination)


def _run_example(page, *, matches, evidence):
    _action(page, "button[data-action=localPractice]")
    selector = _until(page, lambda: _visible(page, "#practice-example:enabled"), "practice selector")
    assert selector.locator("option").count() == 4
    assert "세 구간을 채운 뒤" not in selector.inner_text()
    selector.select_option("2")
    assert _visible(page, "#stdin").input_value() == "31\n"
    assert _visible(page, "#expected-output").text_content() == "500\n"
    assert _visible(page, "#result") is None
    _action(page, "#run:enabled")
    state = "true" if matches else "false"
    check = _until(page, lambda: _visible(page, f'#comparison[data-match="{state}"]'), "local output comparison")
    assert ("예제 일치" if matches else "예제 불일치") in check.inner_text()
    actual = _visible(page, "#result pre:first-of-type")
    assert actual.text_content() == ("500\n" if matches else "0\n")
    check.evaluate("el => el.scrollIntoView({block: 'center'})")
    if evidence is not None:
        _capture(page, evidence / ("example-match.png" if matches else "example-mismatch.png"))
    _visible(page, "#stdin").fill("41")
    assert _visible(page, "#expected-output") is None and _visible(page, "#comparison") is None
    assert _visible(page, "#practice-example").input_value() == ""
    page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()


def _edit(page, editor, data):
    page.locator(".tab[role=tab]").filter(has_text="main.py").first.click()
    editor.locator(".view-lines").click(position={"x": 45, "y": 21})
    page.keyboard.press("Meta+a")
    # Simulate the teacher pasting an example without using the host clipboard.
    assert page.evaluate("""text => {
        const clipboardData = new DataTransfer();
        clipboardData.setData("text/plain", text);
        const event = new ClipboardEvent("paste", {clipboardData, bubbles:true, cancelable:true});
        document.activeElement.dispatchEvent(event);
        return event.defaultPrevented;
    }""", data)


def _submit(page, editor, entry, answer, expected, previous, evidence, *, observe=None):
    data = (EXAMPLES / answer).read_text()
    _edit(page, editor, data)
    page.keyboard.press("Meta+s")
    _until(page, lambda: entry.read_text().strip() == data.strip(), "file save", seconds=10)
    page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()
    _run_example(page, matches=answer == "solution.py", evidence=evidence)
    return _publish(page, expected, previous, observe=observe)


def _publish(page, expected, previous, *, observe=None):
    _action(page, "[data-action=submit]:visible")
    dialog = page.locator(".monaco-dialog-box")
    dialog.get_by_role("button", name="본인 작업물 확인 후 제출").click(timeout=15_000)
    if observe is not None:
        observe(page)

    def published():
        from playwright.sync_api import Error

        # A publication recreates the webview. Read receipt and scores from
        # one document together. Never compare two different render cycles.
        for frame in page.frames:
            try:
                row = frame.evaluate("""() => {
                    const item = document.querySelector('.result');
                    if (!item?.getClientRects().length) return null;
                    return {id: item.querySelector('code')?.innerText,
                        scores: Array.from(item.querySelectorAll('.scores dd'), e => e.innerText)};
                }""")
            except Error as error:
                if frame.is_detached() or "Execution context was destroyed" in str(error):
                    continue
                raise
            if row and row.get("id") and row["id"] != previous and row["scores"] == expected:
                return row["id"]

    return _until(page, published, "current and previous score", seconds=90)


def _exercise(browser, seat, issue_code, evidence, *, version):
    context, = browser.contexts
    page = context.pages[0] if context.pages else context.wait_for_event("page")
    page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"))
    entry, editor = _receive(page, seat, issue_code)
    scores = ["60 / 100점"]
    if tuple(map(int, version.split("."))) < (0, 5, 40):
        scores.append("공개 기록 없음")
    receipt = _submit(page, editor, entry, "partial.py", scores, None, evidence)
    _submit(page, editor, entry, "solution.py", ["100 / 100점", "60 / 100점"], receipt, evidence)
    _capture(page, evidence / "example-grades.png")
    _finish_session(page)


def _finish_session(page):
    # The home is rebuilt as the initial download and receipt refresh settle.
    # A stale or disabled control must not consume the exit action.
    from playwright.sync_api import Error

    def request_exit():
        if page.locator(".monaco-dialog-box:visible").count():
            return True
        home = page.locator(".tab").filter(has_text="Autograde 학습 홈").first
        if home.is_visible() and home.get_attribute("aria-selected") != "true":
            home.click(timeout=2000)
        button = _visible(page, "button[data-action=endSession]:enabled")
        if not button:
            return False
        try:
            return button.evaluate("b => { if (b.isConnected && !b.disabled) { b.click(); return true; } }",
                                   timeout=1500)
        except Error:
            if page.is_closed():
                raise
            return False

    _until(page, request_exit, "shared session exit action")
    page.locator(".monaco-dialog-box").get_by_role("button", name="실습 종료", exact=True).click()
    # Shared seats always request confirmation. Keep this safety net enabled.
    page.locator(".monaco-dialog-box").get_by_role(
        "button", name=re.compile("^(Quit|종료)$")).click(timeout=30_000)


def test_student_receives_edits_resubmits_and_ends_seat(request, isolated_image, isolated_runtime, tmp_path):
    app = request.config.getoption("--mac-ide-app")
    if not (app and request.config.getoption("--mac-ide-gui") and sys.platform == "darwin"):
        pytest.skip("Use --mac-ide-gui and --mac-ide-app on a Mac desktop")
    from playwright.sync_api import sync_playwright

    resources = Path(app).resolve(strict=True) / "Contents/Resources"
    subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True, timeout=120)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with demo["classroom"](isolated_image, isolated_runtime) as session, \
            tempfile.TemporaryDirectory(prefix="agui-", dir="/private/tmp") as folder:
        web, api, course, teacher, pins, admin, _ = session
        header = "Basic " + base64.b64encode(("instructor:" + teacher).encode()).decode()
        instructor = demo["Browser"](web, header)
        assignment = demo["publish"](instructor, "/courses/" + course + "/instructor", course, admin)
        seat = Path(folder)
        command = [resources / "runtime/bin/node", Path(__file__).with_name("python_mac_desktop.mjs"),
                   seat, resources, web.public_base_url, api.public_base_url]
        with subprocess.Popen(command, cwd=ROOT) as child:
            try:
                port_file = seat / "current/r/user-data/DevToolsActivePort"
                deadline = time.monotonic() + 60
                while not port_file.is_file():
                    assert child.poll() is None and time.monotonic() < deadline, "IDE startup failed"
                    time.sleep(0.1)
                port = int(port_file.read_text().splitlines()[0])
                with sync_playwright() as pw:
                    browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                    version = json.loads((resources / "autograde/bundle.json").read_bytes())["extensionVersion"]
                    _exercise(browser, seat, lambda: demo["claim"](web, course, "990003", pins["990003"], assignment),
                              tmp_path, version=version)
                    assert child.wait(timeout=45) == 0
                assert not (seat / "current").exists()
            finally:
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=30)
