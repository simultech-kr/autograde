"""Validate one pinned Apple Silicon ZIP and two students on the same temporary seat."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "scripts")]
import test_python_mac_desktop as desktop
from verify_vscode_import import capture, import_answers, institution, ui

APP_ARCHIVE = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
APP_CODE = "9c24f4642936a706a1388c8b5146cf86fc85fbc490269cc99e7edfa4102e16bb"


def unpack(root, options):
    source = options.mac_zip
    ui.require(source.is_file() and not source.is_symlink() and source.stat().st_size < 700 << 20, "Mac app")
    archive = root / "app.zip"
    with source.open("rb") as file, archive.open("xb") as out:
        shutil.copyfileobj(file, out)
    with archive.open("rb") as file:
        ui.require(hashlib.file_digest(file, "sha256").hexdigest() == APP_ARCHIVE, "verified Mac archive")
    subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, root], timeout=150, check=True)
    app = root / "Autograde IDE.app"
    subprocess.run(["/bin/bash", ROOT / "scripts/ide/check-macos-classroom.command",
                    "--app", app, "--expected-cdhash", APP_CODE], check=True, timeout=150)
    resources = app / "Contents/Resources"
    extension = resources / "editor/app/extensions/autograde"
    vsix = ui.checked_copy(options.vsix, root / "reviewed.vsix", ui.IMPORT_VSIX, 8 << 20)
    with zipfile.ZipFile(vsix) as package:
        meta = json.loads(package.read("extension/package.json"))
        # The built-in packaging step removes these build-only fields.
        del meta["scripts"], meta["devDependencies"]
        ui.require(meta["version"] == "0.5.36" and meta == json.loads((extension / "package.json").read_bytes()),
                   "same VSIX and built-in extension manifest")
        files = {name.removeprefix("extension/") for name in package.namelist()
                 if name.startswith("extension/out/") and name.endswith(".js")}
        ui.require(files == {path.relative_to(extension).as_posix() for path in (extension / "out").rglob("*.js")}
                   and "out/pythonImportView.js" in files, "same extension file set")
        for name in files:
            ui.require((extension / name).read_bytes() == package.read("extension/" + name), "same extension program")
    return resources, len(files)


@contextmanager
def launch(pw, seat, resources, session):
    web, api = session[:2]
    ui.require(not any(seat.iterdir()), "shared seat empty before launch")
    command = [resources / "runtime/bin/node", HERE / "python_mac_desktop.mjs", seat, resources,
               web.public_base_url, api.public_base_url]
    with subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
        try:
            port_file = seat / "current/r/user-data/DevToolsActivePort"
            deadline = time.monotonic() + 60
            while not port_file.is_file() or not port_file.stat().st_size:
                ui.require(child.poll() is None and time.monotonic() < deadline, "IDE startup")
                time.sleep(0.1)
            port = int(port_file.read_text().splitlines()[0])
            ui.require(1024 <= port < 65536, "test-only listener")
            browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
            context, = browser.contexts
            page = context.pages[0] if context.pages else context.wait_for_event("page")
            page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"))
            yield page
            page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
            desktop._finish_session(page)
            ui.require(child.wait(timeout=45) == 0 and not any(seat.iterdir()), "launcher removed profile and workspace")
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=30)


def practice(page, screens):
    ui.stage("공용 IDE의 내장 Python으로 공개 예제 실행")
    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
    desktop._action(page, "button[data-action=localPractice]")
    frame = ui.webview(page, "#practice-example:enabled")
    frame.locator("#practice-example").select_option("0")
    ui.require(frame.locator("#stdin").input_value() == "5\n75 70 99 62 35\n", "assignment example")
    frame.locator("#run:enabled").click()
    frame = ui.webview(page, '#comparison[data-match="true"]', "예제 일치")
    ui.require(frame.locator("#result pre").first.text_content() == "3\n", "sample output")
    if screens:
        capture(page, screens, frame.locator("#result"), "example.png")


def run(options):
    from playwright.sync_api import sync_playwright
    ui.require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64", "Apple Silicon")
    ui.require(re.fullmatch(r"[a-z0-9./_-]+@sha256:[a-f0-9]{64}", options.image), "pinned Docker image")
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="agui-") as scratch, \
            tempfile.TemporaryDirectory(dir="/private/tmp", prefix="agui-") as directory:
        root, seat = Path(scratch), Path(directory)
        package = institution.install(root, options.kit)
        ui.stage("새 경로에 Mac ZIP 설치 · 앱 서명과 VSIX 비교")
        resources, scripts = unpack(root, options)
        import demo_python_class as demo
        from python_vscode_receipts import SubmissionEvidence
        with sync_playwright() as pw:
            answers = ui.offline_answers(pw, root, options.student_zip, release="R10.12")
            with demo.classroom(options.image) as session:
                assignment = demo.rehearse_lab(*session)
                evidence = SubmissionEvidence(session, assignment)
                web, _, course, _, pins, admin, _ = session
                ui.stage("공용 좌석 첫 학생 · 새 과제")
                with launch(pw, seat, resources, session) as page:
                    main, _ = desktop._receive(page, seat, evidence.claim, starter_token="def longest_run")
                    starter = main.read_bytes()
                    proof = import_answers(page, evidence, root, main, answers, screens=options.screens, practice=practice)
                ui.stage("같은 좌석의 두 번째 학생 · 새 로그인과 초기 코드")
                with launch(pw, seat, resources, session) as page:
                    other, editor = desktop._receive(page, seat, lambda: demo.claim(
                        web, course, "990002", pins["990002"], assignment), starter_token="def longest_run")
                    ui.require(other.read_bytes() == starter and starter not in answers, "fresh starter after turnover")
                    ui.require(len(list((seat / "current/workspace").rglob("*.py"))) == 1, "no extra sources")
                    # Closing an untouched starter intentionally doesn't upload it over prior work.
                    # Exercise the warning and go back without authorizing any discard.
                    ui.stage("빈 시작 코드의 종료 경고 · 보존 후 작업 계속")
                    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
                    home = ui.webview(page, 'button[data-action="checkpointSave"]:enabled')
                    home.locator('button[data-action="endSession"]').click()
                    dialog = page.locator(".monaco-dialog-box:visible")
                    dialog.get_by_role("button", name="실습 종료", exact=True).click()
                    dialog.get_by_role("button", name="서버 저장 재시도").wait_for(timeout=15000)
                    page.keyboard.press("Escape")
                    dialog.wait_for(state="hidden")
                    ui.require(other.read_bytes() == starter, "starter unchanged after cancel")
                    ui.stage("두 번째 학생의 별도 작업 · 공식 제출 없이 서버 저장")
                    page.locator(".tab").filter(has_text="main.py").first.click()
                    editor.locator(".view-lines").click(position={"x": 30, "y": 20})
                    page.keyboard.press("Meta+Home")
                    page.keyboard.insert_text("# independent practice\n")
                    page.keyboard.press("Meta+s")
                    desktop._until(page, lambda: b"# independent practice" in other.read_bytes(), "second student save")
                    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
                    ui.webview(page, 'button[data-action="checkpointSave"]:enabled').locator(
                        'button[data-action="checkpointSave"]').click()
                    ui.webview(page, 'aside[aria-label="작업 코드 자동 저장"] p[role="status"]', "서버 보관 v")
                    ui.stage("두 번째 학생 저장 확인 · 공용 실습 종료")
                ui.require(evidence.count() == 2, "no submission on session close or student change")
                ui.require([f.read_bytes() for f in (root / "main.py", root / "main (1).py")] == answers,
                           "external originals retained")
        count = institution.require_installed(package)
    ui.require(not root.exists() and not seat.exists() and not admin.paths.root.exists(), "cleanup")
    return dict(schema="autograde.mac.python-import.v1", synthetic=True, approved_for_production=False,
                mac_zip_sha256=APP_ARCHIVE, mac_cdhash=APP_CODE, signing="ad-hoc-pilot", extension="0.5.36",
                vsix_sha256=ui.IMPORT_VSIX, matched_javascript=scripts, grader=options.image, modules=count,
                kit_sha256=institution.KIT_SHA256, server_wheel_sha256=institution.WHEEL_SHA256,
                student_lab_sha256=ui.BUILDER["REVIEWED_INPUTS"]["R10.12"][ui.BUILDER["LAB"]],
                offline_examples_passed=[2, 3], local_example=True, cancel=True, reselect=True, undo_redo=True,
                preview_blocks_submit=True, external_files_retained=True, clean_exits=2, fresh_second_student=True,
                untouched_starter_exit_cancelled=True, second_student_server_save=True,
                no_submission_before_confirmation=True, cleanup=True, **proof)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for label in ("mac-zip", "student-zip", "vsix", "kit", "report"):
        parser.add_argument("--" + label, type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--screens", type=Path)
    options = parser.parse_args()
    if os.path.lexists(options.report) or not options.report.parent.is_dir():
        parser.error("Use a new report path")
    if options.screens:
        options.screens.mkdir(mode=0o700)
    try:
        result = run(options)
        with options.report.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, ensure_ascii=False)
            file.write("\n")
    except (Exception, desktop.pytest.fail.Exception) as error:
        steps = [f"{Path(frame.filename).name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
                 if Path(frame.filename).resolve().parent == HERE]
        print("Mac import QA failed ·", type(error).__name__, *steps, file=sys.stderr)
        sys.exit(1)
    ui.stage("좌석 교대 통과")
