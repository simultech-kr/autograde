"""Run official submissions, teacher consent, lost replies and a concurrent submit on loopback."""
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
from check_vscode_progress import (APP, ROOT, Installation, Profile, _assignment_admin, _compare, _dashboard,
                                   _digest, _issue, _login, _open_section, _read, _size, check_ports,
                                   desktop, editor, enroll_one, exclusive_rehearsal, qa_run, receive,
                                   resume, stage, student_login, sync_playwright, verified_builds)
from check_vscode_recovery import IMAGE, _uncertain
from installed_mac_seat import _portal
from teacher_request_trial import issue_save_submit
from classroom_receipt_link import Link
from scripts.build_portal_candidate import verify
from scripts.qa_files import _cli_path
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image

CANDIDATE = "1d24b8a289a6b78942e52ee51a2efee941631fc9a074470eebed3c392ed0167d"
SERVER = "9de84a281e7fa7ba42c002b7692f11f8dbf46dbf"
VSIX = "c56514259355ea0dd574fbd6a39d8bdc8ecf1e12b1ff55bc50770c9691899c38"
FILE = "Autograde-VSCode-0.5.44-c5651425/autograde-vscode-0.5.44-local-preview.vsix"
CONFIRM = "본인 작업물 확인 후 제출"
GUARDED = SimpleNamespace(
    candidate="41d6efb9b4b940ba96ee3b624b89915dbcd47873c6dc668583fb960745469b0c",
    commit="f4ae05bfd427eeef722bf56fd221c8a52adb49fa",
    vsix="4c4a3e854ca9147fc80981db482c9558a7923d0ebfec3305d0cbb000d48a75f6",
    file="Autograde-VSCode-0.5.45-4c4a3e85/autograde-vscode-0.5.45-local-preview.vsix",
    version="0.5.45",
)
STATION = "e8ff875163c7f1d1b87660c0d7cfff2357f480c3ea8defe008573001bebc481b"


def _installed_checks(app, link, station):
    """A short-lived lab CA is deliberately inside the renewal warning window."""
    commands = {
        "server": [app.python, "-IB", "-m", "autograde.operations_cli",
                   "submission-check", "--config", app.root / "pilot.csv"],
        "station": [sys.executable, "-IB", station, "--api", app.api.public_base_url, "--json"],
    }
    results = []
    for force in (True, False):
        link.force_initial = force
        for origin, command in commands.items():
            link.checks.clear()
            run = subprocess.run(command, cwd=app.stage, env=app.env, capture_output=True, timeout=20)
            assert run.returncode == 2 and not run.stderr
            reply = json.loads(run.stdout)
            assert reply["ok"] is False
            row = reply["result"]
            assert row["schema"] == "autograde-submission-check-v1"
            assert row["state"] == ("error" if force else "warning")
            assert link.checks == [(True, 200), (False, 400 if force else 200)]
            checks = row["checks"]
            assert checks["submission_initial"]["state"] == "ok"
            assert checks["submission_guard"]["state"] == ("error" if force else "ok")
            results.append(dict(origin=origin, forced_none=force, initial=link.checks[0][1],
                                resubmission=link.checks[1][1], state=row["state"]))
    app.log["route_checks"] = results
    app.log["station_sha256"] = _digest(station)
    stage("설치 서버와 실습실 점검기 · 최초 제출과 재제출 구분")


def _home(page):
    page.locator(".tab[role=tab]").filter(has_text="Autograde 학습 홈").first.click()


def _edit(page, entry, answer):
    text = (desktop.EXAMPLES / answer).read_text()
    desktop._edit(page, editor(page, entry), text)
    page.keyboard.press("Meta+s")
    desktop._until(page, lambda: entry.read_text().strip() == text.strip(), "file save", seconds=10)
    _home(page)
    desktop._run_example(page, matches=answer == "solution.py", evidence=None)


def _visible_score(page, receipt, marks):
    from playwright.sync_api import Error

    def current():
        for frame in page.frames:
            try:
                correct = frame.evaluate("""([receipt, marks]) => {
                    const box = document.querySelector('.result');
                    if (!box?.getClientRects().length || box.querySelector('code')?.innerText !== receipt) return false;
                    const values = Array.from(box.querySelectorAll('.scores dd'), e => e.innerText);
                    return JSON.stringify(values) === JSON.stringify(marks);
                }""", [receipt, [f"{v} / 100점" for v in marks]])
            except Error as err:
                if frame.is_detached() or "Execution context was destroyed" in str(err):
                    continue
                raise
            if correct:
                return True
    desktop._until(page, current, "current and previous score", seconds=60)


def exercise(app, profile, owner, password, link):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    admin = _assignment_admin(app.root, IMAGE)
    other, _ = _login(demo, app.web, "faculty", password)
    base, course = _open_section(app, demo, owner, other)
    teacher, _ = _login(demo, app.web, "faculty", password)
    student = "990001"
    history = {student: [], "990002": []}
    codes = {key: enroll_one(demo, teacher, course, key) for key in history}
    assignment = demo["publish"](teacher, base, course, admin)
    portal, _ = student_login(demo, app.web, student, codes[student])
    work = app.source / "src/autograde/workshops/python_bicycle"
    for sample in ("partial.py", "solution.py"):
        assert (work / "instructor" / sample).read_bytes() == (desktop.EXAMPLES / sample).read_bytes()
    scores, events, commands = [], [], []
    attempts = history[student]

    def claim():
        return _issue(portal, app, course, student, assignment)

    def count():
        _dashboard(admin, course, assignment, history)
        return len(attempts)

    def teacher_request(page, scenario, *, accept=True):
        stage("교수자 요청 · " + scenario)
        command = issue_save_submit(teacher, course, student, assignment)
        command.respond(page, accept=accept)
        return command

    def record(page, mode, score):
        # The dialog closes before the extension host receives the HTTP reply.
        # Wait for the wire event instead of reading the relay's previous state.
        last = {"direct": "new", "lost": "found", "race": "submission_changed"}[mode]
        desktop._until(page, lambda: link.failed or (link.events and link.events[-1] == last),
                       "receipt relay result", seconds=30)
        events.append(link.check(mode))
        receipt = link.receipt
        assert receipt and all(receipt != prior for prior, _ in attempts)
        best = max(attempts, key=lambda pair: pair[1]) if attempts else None
        _visible_score(page, receipt, [score] + ([best[1]] if best else []))
        _compare(page, portal, course, student, assignment, receipt, score, best, scores, app.stage.parent)
        attempts.append((receipt, score))
        assert count() == len(events)

    with sync_playwright() as pw:
        with profile.open(pw) as page:
            entry = receive(page, profile.workspace, SimpleNamespace(claim=claim, count=count))
            assert _read(entry, 1<<20) == _read(work / "starter/main.py", 1<<20)
            link.start("direct", None)
            receipt = desktop._submit(page, editor(page, entry), entry, "partial.py", ["60 / 100점"], None, None)
            assert receipt == link.receipt
            record(page, "direct", 60)
            modal = page.locator(".monaco-dialog-box:visible")
            submit = modal.get_by_role("button", name=CONFIRM, exact=True)

            denied = teacher_request(page, "거절", accept=False)
            commands.append(denied.check("declined", "student_declined"))
            assert count() == 1 and not link.failed

            duplicate = teacher_request(page, "이미 공개된 동일 답안")
            inspect = modal.get_by_role("button", name="기존 접수 확인", exact=True)
            inspect.wait_for(timeout=15_000)
            assert modal.get_by_role("button", name="같은 답안 새로 제출").is_visible()
            assert receipt in modal.inner_text() and not submit.count()
            inspect.click()
            commands.append(duplicate.check("failed", "submission_unconfirmed"))
            assert count() == 1 and not link.failed
            _visible_score(page, receipt, [60])

            _edit(page, entry, "solution.py")
            cancelled = teacher_request(page, "학생이 최종 제출 취소")
            submit.wait_for(timeout=15_000)
            page.keyboard.press("Escape")
            commands.append(cancelled.check("failed", "cancelled"))
            assert count() == 1 and not link.failed
            if link.guarded:
                stripped = teacher_request(page, "프록시 헤더 누락 시 접수 차단")
                submit.wait_for(timeout=15_000)
                link.start("stripped", receipt)
                submit.click()
                page.get_by_text("중복 접수 방지 기능을 확인할 수 없어 제출을 중단했습니다",
                                 exact=False).first.wait_for(timeout=15_000)
                commands.append(stripped.check("failed", "submission_unconfirmed"))
                app.log["rejected_upload"] = link.check("stripped")
                assert count() == 1
                assert _portal(portal, course, student, assignment)["score"] == 60
            direct = teacher_request(page, "수락 후 별도 제출 확인")
            submit.wait_for(timeout=15_000)
            assert count() == 1 and not link.failed
            link.start("direct", receipt)
            submit.click()
            record(page, "direct", 100)
            commands.append(direct.check("completed", "submission_received", link.receipt))

            stage("학생 직접 제출 · 응답 세 번 유실")
            _edit(page, entry, "partial.py")
            link.start("lost", link.receipt)
            desktop._action(page, "[data-action=submit]:visible")
            submit.click(timeout=15_000)
            _uncertain(page)
            assert link.uploads == 3 and not link.failed
            lost = teacher_request(page, "학생이 보낸 요청을 재전송 없이 조회")
            commands.append(lost.check("failed", "submission_unconfirmed"))
            assert not modal.count()
            record(page, "lost", 60)
            saved, inode = _read(entry, 1<<20), entry.stat().st_ino

        with profile.open(pw) as page:
            stage("재실행 · 새 수령 코드 · 점수와 코드 확인")
            resume(page, claim)
            assert list(profile.workspace.rglob("main.py")) == [entry] and entry.stat().st_ino == inode
            assert _read(entry, 1<<20) == saved and count() == 3
            _home(page)
            _visible_score(page, link.receipt, [60, 100])
            _edit(page, entry, "solution.py")
            competing = teacher_request(page, "다른 창이 먼저 접수")
            button = page.locator(".monaco-dialog-box:visible").get_by_role("button", name=CONFIRM, exact=True)
            button.wait_for(timeout=15_000)
            assert count() == 3 and not link.failed
            link.start("race", link.receipt)
            button.click()
            page.get_by_text("확인하는 동안 제출 기록이 바뀌어 추가 접수하지 않았습니다", exact=False).first.wait_for(timeout=15_000)
            commands.append(competing.check("failed", "submission_unconfirmed"))
            assert not link.failed and link.receipt
            desktop._until(page, lambda: _portal(portal, course, student, assignment).get("score") == 100,
                           "winning upload graded", seconds=90)
            desktop._action(page, "[data-action=result]:visible")
            record(page, "race", 100)
            final = _read(entry, 1<<20)
    assert count() == 4 and not link.failed and len(commands) == (7 if link.guarded else 6)
    app.log.update(scores=scores, commands=commands, scenarios=events, dashboard_matched=True, portal_matched=True,
                   launches=2, reopened_scores=[60, 100], saved_draft_preserved=True,
                   unique_receipts=len(attempts), other_student_submissions=0)
    return entry, final


def run(args):
    release = GUARDED if args.station else SimpleNamespace(
        candidate=CANDIDATE, commit=SERVER, vsix=VSIX, file=FILE, version="0.5.44")
    if args.station:
        assert _digest(args.station) == STATION
    verify(args.candidate, release.candidate)
    info = json.loads(_read(args.candidate / "portal/release.json", 8192))
    assert info["source_commit"] == release.commit and info["production_approved"] is False
    server = info["editions"][args.operator]
    args.archive = args.candidate / "portal" / server["file"]
    args.sha256, args.image = server["zip_sha256"], IMAGE
    vsix = args.media / release.file
    assert _digest(vsix) == release.vsix
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", APP.parent], check=True, timeout=90)
    with exclusive_rehearsal(), qa_run.attempt(args.output, args.media, mac_grading=True) as (folder, log):
        app = Installation(folder, args, log)
        profile = Profile(folder, vsix, app.api.public_base_url, app.web.public_base_url,
                          version=release.version, pin=release.vsix)
        version, files = profile.install()
        assert files == 245
        stage(f"VS Code {version}, Autograde {release.version}, {files} files")
        app.install()
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, password)
        link = Link(guarded=bool(args.station))
        with app.serving(link):
            if args.station:
                _installed_checks(app, link, args.station)
            entry, final = exercise(app, profile, owner, password, link)
        check_ports()
        profile.uninstall()
        assert _read(entry, 1<<20) == final and _digest(vsix) == release.vsix and _digest(args.archive) == args.sha256
        verified_builds.wait_idle(profile.root)
        log.update(passed=True, synthetic=True, production_approved=False, extension=release.version,
                   vsix_sha256=release.vsix, editor=version, matched_runtime_files=files, preview=True,
                   extension_removed=True, source_after_uninstall=True, bytes=_size(folder))
    summary = json.loads(_read(args.output / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(folder)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(folder) == 0 and len(list(folder.rglob("*"))) == 3
    stage("정리 확인 완료")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", type=_cli_path, help="실습실 점검기를 지정하면 0.5.45 조합을 설치합니다.")
    for name in ("candidate", "media", "offline", "output"):
        parser.add_argument("--"+name, type=_cli_path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), default="standard")
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode or os.geteuid()==0 or (
            sys.platform, platform.machine()) != ("darwin","arm64"):
        parser.error("Apple Silicon 일반 계정에서 Python 3.12 -IB로 실행하세요.")
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid() or args.output.parent.stat().st_mode & 0o077
            or os.path.lexists(args.output) or args.output.is_relative_to(args.offline.resolve())):
        parser.error("전용 시험 폴더를 준비하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
