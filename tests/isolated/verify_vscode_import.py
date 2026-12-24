"""Drive the installed 0.5.36 VSIX from two real offline downloads to instructor exports."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "scripts")]
import python_vscode_institution as institution
import verify_vscode_python as ui


def choose(page, source, *, title="가장 긴 연속 수신 기록", mismatch=False):
    from playwright.sync_api import expect
    # The separate workbench profile uses VS Code's built-in simple file picker.
    field = page.locator(".quick-input-widget:visible input:visible").first
    expect(field).to_be_visible()
    field.fill(str(source))
    expect(field).to_have_value(str(source))
    field.press("Enter")
    expect(field).not_to_be_visible()
    frame = ui.webview(page, "main", "현재 과제에 적용" if mismatch else "main.py에 적용", timeout=10)
    expect(frame.locator("bdi")).to_have_text(source.name)
    expect(frame.locator("h1")).to_have_text(title)
    ui.require(frame.locator("pre code").nth(1).text_content().encode() == source.read_bytes(), "chosen text")
    ui.require(frame.locator("main").evaluate("e=>document.documentElement.scrollWidth<=innerWidth"), "review width")
    return frame


def review(page, source, main, *, title="가장 긴 연속 수신 기록", mismatch=False):
    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
    frame = ui.webview(page, 'button[data-action="importPython"]:enabled')
    frame.locator('button[data-action="importPython"]').click()
    panel = choose(page, source, title=title, mismatch=mismatch)
    ui.require(panel.locator("pre code").first.text_content().encode() == main.read_bytes(), "current code")
    return panel


def apply(page, panel, main, expected, *, undo=False):
    from playwright.sync_api import expect
    old = main.read_bytes()
    panel.locator("#apply").click()
    expect(page.locator(".tab.active").filter(has_text="main.py")).to_be_visible()
    lines = page.locator(".editor-instance .view-lines:visible")
    expect(lines).not_to_contain_text("pass")
    if b"else:" in expected:
        expect(lines).to_contain_text("else:")
    ui.require(main.read_bytes() == old, "import is a single unsaved editor change")
    if undo:
        page.keyboard.press("Meta+z")
        expect(lines).to_contain_text("pass")
        page.keyboard.press("Meta+Shift+z")
        expect(lines).not_to_contain_text("pass")
    page.keyboard.press("Meta+s")
    deadline = time.monotonic() + 5
    while main.read_bytes() != expected and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    ui.require(main.read_bytes() == expected, "explicitly saved imported text")


def capture(page, screens, element, filename):
    from test_python_mac_desktop import _dismiss_toasts
    _dismiss_toasts(page)
    element.screenshot(path=screens / filename, timeout=8000)


def import_answers(page, evidence, root, main, answers, *, screens=None, practice=None):
    from playwright.sync_api import expect
    first, second = root / "main.py", root / "main (1).py"
    starter = main.read_bytes()
    dialog = page.locator(".monaco-dialog-box:visible")
    confirm = dialog.get_by_text("본인 작업물 확인 후 제출", exact=True)
    ui.stage("가져오기 취소 · 현재 코드 보존")
    panel = review(page, first, main)
    panel.locator("#cancel").click()
    expect(page.locator(".tab").filter(has_text="Python 연습 파일 비교")).to_have_count(0)
    ui.require(evidence.count() == 0 and main.read_bytes() == starter, "cancelled import")
    ui.stage("다른 파일 다시 선택 · 저장 전 편집기 실행 취소와 다시 실행")
    panel = review(page, second, main)
    panel.locator("#choose").click()
    panel = choose(page, first)
    if screens:
        capture(page, screens, panel.locator("main"), "review.png")
    apply(page, panel, main, answers[0], undo=True)
    if practice:
        practice(page, screens)
    ui.require(evidence.count() == 0, "first edit has not been submitted")
    ui.stage("첫 제출과 힌트")
    ui.submit(page)
    expect(dialog).to_contain_text("최상위 main.py만 채점합니다.")
    confirm.click()
    ui.grade(page, evidence, 1, 60)
    if screens:
        issue = ui.webview(page, "details.criterion.needs-work").locator("details.criterion.needs-work").first
        capture(page, screens, issue, "feedback.png")
    ui.stage("수정본 적용 전 제출 보류")
    panel = review(page, second, main)
    ui.submit(page)
    panel = ui.webview(page, "#apply", "main.py에 적용")
    expect(dialog).not_to_be_visible()
    ui.require(evidence.count() == 1 and main.read_bytes() == answers[0], "pending review")
    ui.stage("수정한 코드만 적용 · 재제출과 이전 최고점")
    apply(page, panel, main, answers[1])
    ui.require(evidence.count() == 1, "second edit has not been submitted")
    ui.submit(page)
    expect(dialog).to_contain_text("최상위 main.py만 채점합니다.")
    confirm.click()
    ui.grade(page, evidence, 2, 100)
    if screens:
        selector = 'section[aria-label="채점 결과 요약"]'
        capture(page, screens, ui.webview(page, selector).locator(selector), "result.png")
        capture(page, screens, ui.webview(page, "dl.scores").locator("dl.scores"), "scores.png")
    ui.require([source.read_bytes() for source in (first, second)] == answers, "downloads intact")
    ui.require(list(main.parent.glob("*.py")) == [main], "no duplicate in assignment")
    ui.stage("교수자 개별 원본과 전체 학생 정산")
    return evidence.verify(answers)


def run(options):
    ui.require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64", "Apple Silicon")
    ui.require(re.fullmatch(r"[a-z0-9./_-]+@sha256:[a-f0-9]{64}", options.image), "local pinned grader")
    from playwright.sync_api import sync_playwright
    ui.stage("기관 설치본의 서버 패키지 확인")
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="agui-") as scratch:
        root = Path(scratch)
        package = institution.install(root, options.kit)
        import demo_python_class as demo
        from python_vscode_receipts import SubmissionEvidence
        with sync_playwright() as pw:
            answers = ui.offline_answers(pw, root, options.student_zip, release="R10.12")
            with demo.classroom(options.image) as session:
                assignment = demo.rehearse_lab(*session)
                evidence = SubmissionEvidence(session, assignment)
                web, api, _, _, _, admin, _ = session
                ui.stage("별도 프로필에 VSIX 설치")
                with ui.editor(pw, root, options.vsix, api.public_base_url, web.public_base_url,
                               import_trial=True) as (page, version):
                    main = ui.receive(page, root / "classroom", evidence)
                    proof = import_answers(page, evidence, root, main, answers)
        count = institution.require_installed(package)
    ui.require(not root.exists() and not admin.paths.root.exists(), "temporary profile and class cleanup")
    return dict(schema="autograde.vscode.python-import.v1", synthetic=True, approved_for_production=False,
                vscode=version, extension="0.5.36", vsix_sha256=ui.IMPORT_VSIX, grader=options.image,
                kit_sha256=institution.KIT_SHA256, server_wheel_sha256=institution.WHEEL_SHA256, modules=count,
                student_lab_sha256=ui.BUILDER["REVIEWED_INPUTS"]["R10.12"][ui.BUILDER["LAB"]],
                offline_examples_passed=[2, 3], cancel=True, reselect=True, undo_redo=True, retained_files=True,
                no_submission_before_confirmation=True, preview_blocks_submit=True, cleanup=True, **proof)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("vsix", "student-zip", "kit", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--image", required=True)
    options = parser.parse_args()
    if os.path.lexists(options.report) or not options.report.parent.is_dir():
        parser.error("Choose a new report path")
    try:
        result = run(options)
        with options.report.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, ensure_ascii=False)
            file.write("\n")
    except Exception as error:
        # Avoid credentials, local paths, page snapshots and source code in the output.
        steps = [f"{Path(frame.filename).name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
                 if Path(frame.filename).resolve().parent == HERE]
        print("VS Code import QA failed ·", type(error).__name__, *steps, file=sys.stderr)
        sys.exit(1)
    ui.stage("통과")
