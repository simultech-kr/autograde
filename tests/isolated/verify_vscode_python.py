"""Run a real, isolated macOS VS Code instance against a disposable Python class.

No existing profile, active editor, course, credential or screenshot is used.
Only the locally packaged VSIX and offline lab with the reviewed digests run.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import platform
import runpy
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[2]
BUILDER = runpy.run_path(str(ROOT / "scripts/build_python_class_review.py"))
APP = Path("/Applications/Visual Studio Code.app/Contents")
VERSION = "0.5.35"
VSIX = "bc0fce74b414ca614882136c919353be9dd6454375524022adbbd90b5fd90ae2"
IMPORT_VSIX = "10e2456ee232e2ac1ea07e8b48e35e09224fceabb7f15ea526500856bae06f51"
RECEIPT_VSIX = "45eca5c34e191e8b06d68736c544b087ae3a0eac8523e23f628c3fa6763eb817"


def require(value, step):
    if not value:
        raise ValueError(step)


def checked_copy(source, target, digest, limit):
    require(source.absolute() == source.resolve(strict=True) and source.is_file()
            and 0 < source.stat().st_size <= limit, "regular release input")
    with source.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(hashlib.sha256(raw).hexdigest() == digest, "reviewed release digest")
    with target.open("xb") as stream:
        stream.write(raw)
    return target


def check_classroom(root, teacher, *, release=BUILDER["RELEASE"]):
    """Tie the local fixture to the reviewed instructor package without running the ZIP."""
    prefix = "Autograde-Python-Class/teacher/server/"
    script = "scripts/demo_python_class.py"
    digest = BUILDER["REVIEWED_INPUTS"][release][BUILDER["TEACHER"]]
    with zipfile.ZipFile(checked_copy(teacher, root / "teacher.zip", digest, 80 << 20)) as kit:
        require(kit.read(prefix + script) == (ROOT / script).read_bytes(), f"{release} demo server source")
        wheel, = [name for name in kit.namelist()
                  if name.startswith(prefix + "school_autograde-") and name.endswith(".whl")]
        with zipfile.ZipFile(io.BytesIO(kit.read(wheel))) as package:
            modules = {name for name in package.namelist() if name.startswith("autograde/")}
            local = {p.relative_to(ROOT / "src").as_posix()
                     for p in (ROOT / "src/autograde").rglob("*")
                     if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"}
            require(modules == local and all(package.read(name) == (ROOT / "src" / name).read_bytes()
                                             for name in modules), f"checkout matching the {release} server wheel")
            return len(modules)


def prepare_editor(root, vsix, api, portal, *, import_trial=False, receipt_trial=False):
    require(not (import_trial and receipt_trial), "single preview selection")
    digest, extension = (RECEIPT_VSIX, "0.5.38") if receipt_trial else (
        (IMPORT_VSIX, "0.5.36") if import_trial else (VSIX, VERSION))
    for origin in (api, portal):
        require(re.fullmatch(r"http://127\.0\.0\.1:\d+", origin), "synthetic loopback classroom")
    profile = root / "profile"
    user = profile / "User"
    user.mkdir(parents=True, mode=0o700)
    assignment = root / "classroom"
    assignment.mkdir(mode=0o700)
    settings = {
        "autograde.serviceBaseUrl": api, "autograde.studentPortalBaseUrl": portal,
        "autograde.discovery.enabled": False, "telemetry.telemetryLevel": "off",
        "settingsSync.ignoredExtensions": ["autograde.autograde-vscode"],
        "update.mode": "none", "extensions.autoUpdate": False, "extensions.autoCheckUpdates": False,
        "extensions.ignoreRecommendations": True, "git.enabled": False,
        "workbench.startupEditor": "none", "workbench.enableExperiments": False,
        "window.dialogStyle": "custom", "files.simpleDialog.enable": True,
        "workbench.quickOpen.closeOnFocusLost": False,
        "security.workspace.trust.startupPrompt": "never",
        "window.title": "Autograde · VSIX local QA", "window.restoreWindows": "none",
        "workbench.colorTheme": "Default Light Modern",
    }
    (user / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "USER", "SHELL", "TMPDIR") if k in os.environ}
    env.update(HOME=str(root), NO_PROXY="localhost,127.0.0.1", HTTPS_PROXY="http://127.0.0.1:1",
               HTTP_PROXY="http://127.0.0.1:1", VSCODE_DISABLE_CRASH_REPORTER="1")
    package = checked_copy(vsix, root / "autograde.vsix", digest, 8 << 20)
    flags = ["--user-data-dir", str(profile), "--extensions-dir", str(root / "extensions"),
             "--disable-telemetry", "--disable-updates", "--locale=en"]
    cli = APP / "Resources/app/bin/code"
    def run(*args):
        return subprocess.check_output([cli, *flags, *args], cwd=root, env=env,
                                       stderr=subprocess.DEVNULL, text=True, timeout=90).strip()
    run("--install-extension", package)
    require(run("--list-extensions", "--show-versions") == "autograde.autograde-vscode@" + extension,
            "single installed extension")
    return flags, env, run("--version").splitlines()[0]


@contextmanager
def editor(pw, root, vsix, api, portal, *, import_trial=False, receipt_trial=False):
    flags, env, version = prepare_editor(root, vsix, api, portal, import_trial=import_trial, receipt_trial=receipt_trial)
    args = [APP / "MacOS/Code", *flags, "--use-mock-keychain", "--skip-welcome", "--skip-release-notes",
            "--new-window", "--disable-crash-reporter", "--disable-background-networking",
            "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0", root / "classroom"]
    with subprocess.Popen(args, cwd=root, env=env, stdin=subprocess.DEVNULL, start_new_session=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            marker = root / "profile/DevToolsActivePort"
            deadline = time.monotonic() + 40
            while process.poll() is None and not marker.is_file() and time.monotonic() < deadline:
                time.sleep(.1)
            require(marker.is_file() and not marker.is_symlink() and process.poll() is None, "temporary editor")
            port, endpoint = marker.read_text().splitlines()
            require(1024 <= int(port) <= 65535 and re.fullmatch(r"/devtools/browser/[a-f0-9-]+", endpoint),
                    "temporary editor endpoint")
            browser = pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{port}{endpoint}", timeout=15_000)
            context, = browser.contexts
            page = context.pages[0] if context.pages else context.wait_for_event("page", timeout=30_000)
            page.wait_for_url(re.compile(r"^vscode-file:.*?/workbench\.html(?:$|[?#])"), timeout=45_000)
            page.set_default_timeout(15_000)
            yield page, version
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.kill()


def stage(name):
    # Never dump page content or a Playwright trace containing the claim code.
    print("VS Code QA · " + name, flush=True)


def offline_answers(pw, root, student, *, release=BUILDER["RELEASE"]):
    from test_python_lab_handoff import _offline_lab, _save_answer

    page = root / "Autograde-Python-Lab.html"
    digest = BUILDER["REVIEWED_INPUTS"][release][BUILDER["LAB"]]
    with zipfile.ZipFile(checked_copy(student, root / "lab.zip", digest, 8 << 20)) as archive:
        member, = archive.infolist()
        require(member.filename == page.name and member.file_size <= 24 << 20, "offline lab")
        page.write_bytes(archive.read(member))
    with pw.chromium.launch(channel="chrome") as browser, _offline_lab(browser, page) as lab:
        return [_save_answer(lab, root / name, corrected=index == 1).read_bytes()
                for index, name in enumerate(("main.py", "main (1).py"))]


def webview(page, selector, text="", *, timeout=25):
    """VS Code replaces webview frames when authentication or results change."""
    from playwright.sync_api import Error

    stop = time.monotonic() + timeout
    while not page.is_closed() and time.monotonic() < stop:
        for frame in reversed(page.frames):
            if frame is page.main_frame or frame.is_detached():
                continue
            try:
                element = frame.locator(selector).filter(has_text=text).first
                if element.is_visible():
                    return frame
            except Error:
                if not frame.is_detached():
                    raise
        page.wait_for_timeout(100)
    raise TimeoutError("webview unavailable")


def open_home(page, workspace):
    from playwright.sync_api import expect

    page.bring_to_front()
    page.get_by_text("Manage", exact=True).click(timeout=35_000)
    trust = page.locator(".monaco-button").filter(has_text=re.compile("^Trust$"))
    expect(trust).to_be_visible()
    require(workspace.resolve(strict=True) == workspace and not list(workspace.iterdir()),
            "empty temporary workspace")
    expect(page.get_by_text(workspace.name, exact=True).first).to_be_visible()
    trust.click()
    expect(page.get_by_text("You trust this folder", exact=True)).to_be_visible()
    expect(page.locator("body")).to_contain_text(str(workspace))
    page.locator('.monaco-modal-editor-block [aria-label^="Close Modal Editor"]').click()
    page.locator('a[aria-label="Autograde"]').locator("..").click()
    page.get_by_text("학습 홈", exact=True).click()
    return webview(page, "#claim-code")


def receive(page, workspace, evidence):
    from playwright.sync_api import expect

    stage("학습 홈")
    home = open_home(page, workspace)
    stage("과제 수령")
    field = home.locator("#claim-code")
    field.fill(evidence.claim())
    field.press("Enter")
    pick = page.locator(".quick-input-widget .monaco-list-row:visible").filter(has_text="새 과제 파일 다운로드")
    expect(pick).to_be_visible(timeout=35_000)
    # Students may dismiss the picker after redeeming a single-use code.
    page.keyboard.press("Escape")
    expect(pick).not_to_be_visible()
    stage("수령 후 취소와 다운로드 재개")
    # Cancelling the picker first refreshes the context, then replaces the
    # busy frame. Wait for a usable action inside that same frame.
    home = webview(page, 'body:has(section.context):has(button[data-action="downloads"]:enabled)',
                   "과제 폴더 연결 필요")
    home.locator('button[data-action="downloads"]:visible').first.click()
    downloads = webview(page, "body", "현재 학생에게 배포된 개인 자료가 없습니다.")
    expect(downloads.locator("body")).to_contain_text("내 배포 자료 0개")
    expect(downloads.locator("body")).to_contain_text("본인에게 공개된 최신 목록입니다.")
    downloads.get_by_text("과제 받기", exact=True).click()
    pick.click()
    expect(page.locator(".tab.active").filter(has_text="main.py")).to_be_visible(timeout=25_000)
    source, = workspace.rglob("main.py")
    require(source.resolve() == source and source.is_file() and source.stat().st_nlink == 1,
            "regular starter")
    require(evidence.count() == 0, "download must not submit")
    return source


def submit(page):
    page.locator(".tab").filter(has_text="Autograde 학습 홈").first.click()
    home = webview(page, 'body:has(section.next button[data-action="submit"]:enabled)', "과제 폴더 연결됨")
    home.locator('section.next button[data-action="submit"]').click()


def grade(page, evidence, attempt, score):
    from playwright.sync_api import expect

    require(evidence.wait_for(attempt) == score, "official published score")
    current = f"{score} / 100점"
    previous = "공개 기록 없음" if attempt == 1 else "60 / 100점"
    home = webview(page, "dl.scores div:first-child dd", current)
    expect(home.locator("dl.scores dd")).to_have_text([current, previous])
    detail = webview(page, 'section[aria-label="채점 결과 요약"] p.score', current)
    expect(detail.locator("p.score")).to_have_text(current)
    best = detail.locator("details.previous-best > summary")
    if attempt == 1:
        failed = detail.locator("details.criterion.needs-work")
        expect(failed).to_have_count(2)
        expect(failed.locator("p.feedback").filter(has_text="끊어진 구간").first).to_be_visible()
    else:
        expect(best).to_have_text("이번 제출 이전 최고점: 60 / 100점")
        expect(detail.locator("details.criterion.needs-work")).to_have_count(0)


def submissions(page, evidence, source, answers):
    from playwright.sync_api import expect

    dialog = page.locator(".monaco-dialog-box:visible")
    confirm = dialog.get_by_text("본인 작업물 확인 후 제출", exact=True)
    stage("첫 제출과 항목별 피드백")
    original, corrected = answers
    source.write_bytes(original)
    submit(page)
    expect(dialog).to_contain_text("최상위 main.py만 채점합니다.")
    confirm.click()
    grade(page, evidence, 1, 60)

    stage("사본 확인 후 제출 중단")
    copy = source.with_name("main (1).py")
    with copy.open("xb") as f:
        f.write(corrected)
    submit(page)
    expect(dialog).to_contain_text("main.py의 다운로드 사본이 1개 있습니다.")
    dialog.get_by_text("main.py 열고 확인", exact=True).click()
    expect(page.locator(".tab.active").filter(has_text="main.py")).to_be_visible()
    editor_lines = page.locator(".editor-instance .view-lines:visible")
    expect(editor_lines).to_contain_text("def longest_run")
    require(evidence.count() == 1 and source.read_bytes() == original and copy.read_bytes() == corrected,
            "review must not submit or replace files")

    stage("수정본 제출과 이전 최고점")
    # Model a file copy from Downloads without using the system clipboard.
    source.write_bytes(copy.read_bytes())
    expect(editor_lines).to_contain_text("else:")
    submit(page)
    dialog.get_by_text("사본 제외하고 계속", exact=True).click()
    expect(dialog).to_contain_text("번호가 붙은 main.py 사본 1개는 제출에서 제외됩니다.")
    require(evidence.count() == 1, "second confirmation required")
    confirm.click()
    grade(page, evidence, 2, 100)
    require(source.read_bytes() == corrected and copy.read_bytes() == corrected, "student files retained")
    stage("교수자 제출 원본 및 학기 정산")
    return evidence.verify(answers)


def run(options):
    require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64",
            "Apple Silicon test host")
    require(re.fullmatch(r"[a-z0-9./_-]+@sha256:[a-f0-9]{64}", options.image), "pinned grader")
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(Path(__file__).resolve().parent)]
    from playwright.sync_api import sync_playwright
    import demo_python_class as demo
    from python_vscode_receipts import SubmissionEvidence

    stage("학생 실습 ZIP과 격리 채점 수업")
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="agui-") as folder, sync_playwright() as pw:
        root = Path(folder)
        files = check_classroom(root, options.teacher_zip, release=options.release)
        answers = offline_answers(pw, root, options.student_zip, release=options.release)
        with demo.classroom(options.image) as session:
            assignment = demo.rehearse_lab(*session)
            evidence = SubmissionEvidence(session, assignment)
            web, api, _, _, _, admin, _ = session
            stage("별도 프로필에 VSIX 설치")
            with editor(pw, root, options.vsix, api.public_base_url, web.public_base_url) as (page, version):
                source = receive(page, root / "classroom", evidence)
                proof = submissions(page, evidence, source, answers)
    require(not root.exists() and not admin.paths.root.exists(), "test profile and class cleanup")
    pins = BUILDER["REVIEWED_INPUTS"][options.release]
    return dict(schema="autograde.vscode.python-trial.v1", synthetic=True, vscode=version, release=options.release,
                extension=VERSION, vsix_sha256=VSIX, student_lab_sha256=pins[BUILDER["LAB"]], grader=options.image,
                teacher_sha256=pins[BUILDER["TEACHER"]], matched_server_files=files,
                practice=[2, 3], picker_resume=True, empty_personal_materials=True,
                review_kept_receipt_count=True, feedback=True, home_and_detail_scores=True,
                cleanup=True, **proof)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=BUILDER["RELEASES"], default=BUILDER["RELEASE"],
                        help="Require the selected classroom ZIP and matching local server sources.")
    parser.add_argument("--vsix", type=Path, required=True)
    parser.add_argument("--teacher-zip", type=Path, required=True)
    parser.add_argument("--student-zip", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args()
    if options.report.exists() or options.report.is_symlink() or not options.report.parent.is_dir():
        parser.error("Choose a new report file in an existing directory.")
    try:
        result = run(options)
        with options.report.open("x", encoding="utf-8") as file:
            json.dump(result, file, indent=2, ensure_ascii=False)
            file.write("\n")
    except Exception as error:
        steps = [f"{Path(frame.filename).name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)
                 if Path(frame.filename).resolve().is_relative_to(ROOT / "tests/isolated")]
        print("VS Code QA failed ·", type(error).__name__, *steps, file=sys.stderr)
        return 1
    stage("통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
