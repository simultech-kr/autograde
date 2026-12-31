"""Grade synthetic submissions through a real VS Code VSIX and an installed HTTPS server.

Run as a non-root user on an isolated Mac. No access to user profiles or classes.
"""
import argparse
from datetime import datetime, timezone, timedelta
from hashlib import sha256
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
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_vscode_progress import (APP, ROOT, Installation, Profile, _assignment_admin, _compare, _dashboard,
                                   _digest, _issue, _login, _open_section, _read, _size, check_ports,
                                   desktop, editor, enroll_one, exclusive_rehearsal, qa_run, receive,
                                   stage, student_login, sync_playwright, verified_builds)
from receipt_link import Link
from scripts import build_portal_candidate, check_maintenance_clock
from scripts.ide.build_receipt_vsix import FOLDER, NAME, VERSION, VSIX_PIN
from scripts.qa_files import _cli_path
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image

PIN = "bf90555207e2e5a54a251d6ae01c491a0e8e1655c8076cd6344b0c04f2844582"
SERVER = "4d5bfa436284ddd43600e5437f20acf9a4a12f73"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45"
         "@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
MODES = (("direct",60), ("lost",100), ("missed",60), ("lookup",100))


def _uncertain(page):
    def prompt():
        block = desktop._visible(page, 'section.next:has(#next-action:text-is("접수 확인 필요"))')
        if block and block.locator('button[data-action="submit"]:enabled').count():
            assert block.locator("button").all_inner_texts() == ["접수 여부 확인", "다시 제출 검토"]
            assert not desktop._visible(page, ".result") and not desktop._visible(page, ".scores")
            return block
    return desktop._until(page, prompt, "unconfirmed response", seconds=25)


def _decide(page, mode, link, output):
    assert mode in {"lost", "missed", "lookup"}
    notice = _uncertain(page)
    assert link.uploads == 3 and not link.failed
    stage(mode+" · uncertain, no stale scores")
    if mode == "lost":
        assert "접수 확인 필요" in notice.inner_text()
        assert not re.search(r'\b(?:bsub_|\d{5})', notice.inner_text())
        with (output/"unconfirmed.png").open("xb") as f:
            f.write(notice.screenshot(timeout=4000))
        # A failed lookup during manual retry must not expose a resend modal.
        notice.locator('button[data-action="submit"]').click()
        page.get_by_text("접수 기록을 확인할 수 없어 답안을 다시 보내지 않았습니다", exact=False).first.wait_for(timeout=15000)
        assert not page.locator(".monaco-dialog-box:visible").count()
        assert link.events[-1] == "unavailable" and link.uploads == 3
        _uncertain(page).locator('button[data-action="submit"]').click()
    elif mode == "missed":
        notice.locator('button[data-action="result"]').click()
        page.get_by_text("아직 이 요청의 접수번호가 없습니다", exact=False).first.wait_for(timeout=15000)
        assert link.events[-1] == "missing" and link.uploads == 3
        _uncertain(page).locator('button[data-action="submit"]').click()
        modal = page.locator(".monaco-dialog-box:visible")
        button = modal.get_by_role("button", name="같은 요청으로 다시 보내기")
        button.wait_for(timeout=15000)
        assert modal.get_by_role("button", name="접수 여부 확인").is_visible()
        assert link.events[-2:] == ["missing","missing"] and link.uploads == 3
        button.click()
    else:
        notice.locator('button[data-action="result"]').click()


def exercise(app, profile, owner, password, link):
    demo = runpy.run_path(str(ROOT/"scripts/demo_python_class.py"))
    admin = _assignment_admin(app.root, IMAGE)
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
        assert (work/"instructor"/sample).read_bytes() == (desktop.EXAMPLES/sample).read_bytes()
    scores, events = [], []
    attempts = history[student]
    output = app.stage.parent

    def claim():
        return _issue(portal, app, course, student, assignment)

    def count():
        _dashboard(admin, course, assignment, history)
        return len(attempts)

    with sync_playwright() as pw, profile.open(pw) as page:
        entry = receive(page, profile.workspace, SimpleNamespace(claim=claim, count=count))
        assert _read(entry, 1<<20) == _read(work/"starter/main.py", 1<<20)
        for mode, score in MODES:
            stage("예제 실행과 공식 제출 · " + mode)
            previous = attempts[-1][0] if attempts else None
            best = max(attempts, key=lambda pair: pair[1]) if attempts else None
            expected = [score]+([best[1]] if best else [])
            link.start(mode)
            receipt = desktop._submit(page, editor(page, entry), entry,
                                      "solution.py" if score == 100 else "partial.py",
                                      [f"{value} / 100점" for value in expected], previous, None,
                                      observe=None if mode=="direct" else lambda p:_decide(p, mode, link, output))
            assert receipt == link.receipt and receipt and all(receipt != prior for prior, _ in attempts)
            events.append(link.check(mode))
            _compare(page, portal, course, student, assignment, receipt, score, best, scores, output)
            attempts.append((receipt, score))
            assert count() == len(events)
        final = _read(entry, 1<<20)
    assert count() == len(MODES) and len({sid for sid, _ in attempts}) == len(MODES)
    app.log.update(scores=scores, scenarios=events, uncertainty_hidden_scores=True, failed_lookup_no_modal=True,
                   received_request_not_reposted=True, unique_receipts=len(attempts), same_key_and_payload=True,
                   portal_matched=True, dashboard_matched=True, other_student_submissions=0,
                   notice_sha256=_digest(output/"unconfirmed.png"))
    return entry, final


def run(args):
    build_portal_candidate.verify(args.candidate, PIN)
    info = json.loads(_read(args.candidate/"portal/release.json", 8192))
    assert info["source_commit"] == SERVER and info["production_approved"] is False
    server = info["editions"][args.operator]
    args.archive = args.candidate/"portal"/server["file"]
    args.sha256, args.image = server["zip_sha256"], IMAGE
    vsix = args.media/FOLDER/NAME
    assert _digest(vsix) == VSIX_PIN
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", APP.parent], check=True, timeout=90)
    with exclusive_rehearsal(), qa_run.attempt(args.output, args.media, mac_grading=True) as (folder, log):
        app = Installation(folder, args, log)
        profile = Profile(folder, vsix, app.api.public_base_url, app.web.public_base_url,
                          version=VERSION, pin=VSIX_PIN)
        version, files = profile.install()
        assert files == 245
        stage(f"VS Code {version}, Autograde {VERSION}, {files} files")
        app.install()
        owner, password = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, password)
        at = (datetime.now(timezone.utc) + timedelta(minutes=40)).strftime("%H:%M")
        with (app.root/"maintenance-utc.txt").open("x") as f:
            f.write(at+"\n")
        link = Link()
        with app.serving(link):
            check_maintenance_clock.check_portal(18081, at)
            with urlopen(app.web.public_base_url+check_maintenance_clock.PATH, timeout=5,
                         context=app.web.demo_tls_context) as reply:
                assert "no-store" in reply.headers["Cache-Control"] and json.load(reply)["daily_utc"] == at
            stage("공지 시각 확인")
            entry, final = exercise(app, profile, owner, password, link)
        check_ports()
        profile.uninstall()
        assert _read(entry, 1<<20) == final and _digest(vsix) == VSIX_PIN and _digest(args.archive)==args.sha256
        verified_builds.wait_idle(profile.root)
        log.update(passed=True, synthetic=True, production_approved=False, extension=VERSION,
                   vsix_sha256=VSIX_PIN, editor=version, matched_runtime_files=files, preview=True,
                   extension_removed=True, source_after_uninstall=True, notice_https=True, bytes=_size(folder))
    result = json.loads(_read(args.output/"summary.json", 65536))
    if result["scratch_removed"]:
        assert result == dict(log,scratch_removed=True) and not os.path.lexists(folder)
    else:
        assert result == dict(log,scratch_removed=False,retained_empty_directories=4)
        assert _size(folder)==0 and len(list(folder.rglob("*")))==3
    stage("정리 확인 완료")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "media", "offline", "output"):
        parser.add_argument("--"+name, type=_cli_path, required=True)
    parser.add_argument("--operator", choices=("standard","google"), default="standard")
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
        # Never print raw responses, request keys, user inputs or editor HTML.
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None


if __name__=="__main__":
    main()
