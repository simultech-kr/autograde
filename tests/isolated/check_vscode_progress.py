"""Rehearse one ordinary macOS VS Code profile with a disposable installed HTTPS classroom."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import subprocess
import sys
import traceback
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from playwright.sync_api import sync_playwright
from check_rubric_installation import ROOT, Installation, _assignment_admin, _login, _open_section
from check_mac_pair import _size
from institution_guard import check_ports, exclusive_rehearsal
from institution_capacity import enroll_one, _login as student_login
from installed_mac_seat import _issue, _compare, _dashboard, _open_assignment_tools, _refresh_open_tools
from verify_vscode_python import APP, receive, stage, webview
from vscode_progress_profile import Profile
import test_python_mac_desktop as desktop
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.ide.check_macos_progress import PROGRESS_VERSION, VSIX, VSIX_PIN
from scripts.ide.package_macos_seat import INSTALLERS, _digest
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read


def resume(page, code):
    page.wait_for_selector(".monaco-workbench .part.editor", timeout=45_000)
    tree = page.get_by_text("학습 홈", exact=True)
    if not tree.is_visible():
        page.locator('a[aria-label="Autograde"]').locator("..").click(timeout=35_000)
    tree.click()
    home = webview(page, "#claim-code:enabled")
    assert not home.locator(".result, #switch-assignment").count()
    field = home.locator("#claim-code")
    assert field.input_value() == ""
    field.fill(code())
    field.press("Enter")
    pick = page.locator(".quick-input-widget .monaco-list-row:visible")
    pick.filter(has_text="기존 과제 이어서 열기").click(timeout=35_000)
    page.locator(".tab.active").filter(has_text="main.py").wait_for(timeout=25_000)


def editor(page, entry):
    # The previous submission leaves the learning home in the foreground.
    page.locator(".tab[role=tab]").filter(has_text="main.py").click()
    target = page.locator('.monaco-editor[data-uri$="/main.py"]:visible')
    target.wait_for(timeout=25_000)
    assert target.get_attribute("data-uri") == entry.as_uri()
    return target


def exercise(app, args, profile, owner, password):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    admin = _assignment_admin(app.root, args.image)
    other, _ = _login(demo, app.web, "faculty", password)
    base, course = _open_section(app, demo, owner, other)
    teacher, _ = _login(demo, app.web, "faculty", password)
    student = "990001"
    history = {student: [], "990002": []}
    pins = {key: enroll_one(demo, teacher, course, key) for key in history}
    assignment = demo["publish"](teacher, base, course, admin)
    portal, _ = student_login(demo, app.web, student, pins[student])
    work = app.source / "src/autograde/workshops/python_bicycle"
    for sample in ("partial.py", "solution.py"):
        assert (work / "instructor" / sample).read_bytes() == (desktop.EXAMPLES / sample).read_bytes()
    scores = []
    attempts = history[student]

    def claim():
        return _issue(portal, app, course, student, assignment)

    def count():
        _dashboard(admin, course, assignment, history)
        return len(attempts)

    def grade(page, source, score):
        stage("예제 실행 및 공식 제출 " + str(len(attempts) + 1))
        previous = attempts[-1][0] if attempts else None
        best = max(attempts, key=lambda pair: pair[1]) if attempts else None
        values = [score] + ([best[1]] if best else [])
        receipt = desktop._submit(page, editor(page, source), source,
                                  "solution.py" if score == 100 else "partial.py",
                                  [f"{value} / 100점" for value in values], previous, None)
        assert receipt and all(receipt != prior for prior, _ in attempts)
        _compare(page, portal, course, student, assignment, receipt, score, best, scores, app.stage.parent)
        attempts.append((receipt, score))
        _dashboard(admin, course, assignment, history)

    workspace = profile.workspace
    with sync_playwright() as pw:
        with profile.open(pw) as page:
            entry = receive(page, workspace, SimpleNamespace(claim=claim, count=count))
            assert _read(entry, 1 << 20) == _read(work / "starter/main.py", 1 << 20)
            grade(page, entry, 60)
            _open_assignment_tools(page)
            _refresh_open_tools(page)
            draft = (desktop.EXAMPLES / "solution.py").read_text() + "\n# personal draft\n"
            desktop._edit(page, page.locator('.monaco-editor[data-uri$="/main.py"]:visible'), draft)
            page.keyboard.press("Meta+s")
            desktop._until(page, lambda: entry.read_text().strip() == draft.strip(), "working copy save")
            saved, inode = _read(entry, 1 << 20), entry.stat().st_ino
        stage("다시 실행 · 새 수령 코드와 기존 과제")
        assert count() == 1
        with profile.open(pw) as page:
            resume(page, claim)
            assert list(workspace.rglob("main.py")) == [entry] and entry.stat().st_ino == inode
            assert _read(entry, 1 << 20) == saved and count() == 1
            grade(page, entry, 100)
            grade(page, entry, 60)
            final = _read(entry, 1 << 20)
        assert count() == 3
    app.log.update(scores=scores, launches=2, picker_cancelled_and_resumed=True, tools_stayed_open=True,
                   fresh_claim_required=True, saved_draft_preserved=True, unique_receipts=len(attempts),
                   dashboard_matched=True, portal_matched=True, other_student_submissions=0)
    return entry, final


def run(args):
    args.operator = "standard"
    args.sha256 = INSTALLERS["standard", 2]
    assert args.vsix.name == VSIX and _digest(args.vsix) == VSIX_PIN and _digest(args.archive) == args.sha256
    RunnerImageAvailabilityChecker().check(normalize_runner_image(args.image))
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", APP.parent], check=True, timeout=90)
    with exclusive_rehearsal(), qa_run.attempt(args.output, ROOT.parent / "output", mac_grading=True) as (folder, log):
        check_ports()
        app = Installation(folder, args, log)
        profile = Profile(folder, args.vsix, app.api.public_base_url, app.web.public_base_url)
        version, files = profile.install()
        stage(f"VS Code {version}, Autograde {PROGRESS_VERSION}, {files} files")
        app.install()
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, password)
        with app.serving():
            entry, final = exercise(app, args, profile, owner, password)
        check_ports()
        stage("확장 제거 및 개인 작업 보존 확인")
        profile.uninstall()
        assert final == _read(entry, 1 << 20)
        assert _digest(args.vsix) == VSIX_PIN and _digest(args.archive) == args.sha256
        verified_builds.wait_idle(profile.root)
        log.update(passed=True, synthetic=True, production_approved=False, extension=PROGRESS_VERSION,
                   vsix_sha256=VSIX_PIN, editor=version, matched_runtime_files=files,
                   extension_removed=True, source_after_uninstall=True, temporary_file_bytes=_size(folder))
    result = json.loads(_read(args.output / "summary.json", 65536))
    if result.get("scratch_removed") is True:
        assert result == dict(log, scratch_removed=True) and not os.path.lexists(folder)
        stage("verified and cleaned")
    else:
        assert result == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(folder) == 0 and len(list(folder.rglob("*"))) == 3
        stage("verified and cleaned all files, VM still holds four empty directories")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "vsix", "offline", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    parser.add_argument("--image", required=True)
    args = parser.parse_args()
    if not __debug__ or sys.platform != "darwin" or platform.machine() != "arm64" or os.geteuid() == 0:
        parser.error("Apple Silicon의 일반 계정에서 최적화를 끈 Python으로 실행하세요.")
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid()
            or args.output.parent.stat().st_mode & 0o077 or os.path.lexists(args.output)
            or args.output.is_relative_to(args.offline.resolve())):
        parser.error("mktemp로 만든 시험 전용 폴더 아래 새 test 경로를 지정하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as exc:
        # UI exception text can contain a claim code. Retain locations only.
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
