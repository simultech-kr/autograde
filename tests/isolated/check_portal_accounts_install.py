"""Test the two sealed portal editions on a private Apple Silicon installation."""
import argparse
from hashlib import sha256
from io import BytesIO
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
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_first_class_install as first
import installed_google_connection
from check_first_class_install import seat
from institution_capacity import _login as student_login
from scripts.check_portal_snapshot import REVIEW, check
from scripts.qa_files import _cli_path, _read


def handoff(app, demo, course, password, student, latest):
    """Check both the browser handoff and the deliberate, separate IDE sign-out."""
    origin = app.web.public_base_url
    url = origin + "/app/student?course_key=" + course
    cert = seat.certificate_flag(SimpleNamespace(ca_path=app.stage / "ca.pem"), origin)
    result = "/v1/submissions/" + latest + "/result"
    number = seat.STUDENTS[0]
    errors = []

    def enter(context, *, old=False):
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        if old:
            page.clock.install()
        assert page.goto(url).ok
        form = page.locator("form:has(input[name=student_key])")
        form.locator("[name=student_key]").fill(number)
        form.locator("[name=password]").fill(password)
        form.locator("button").first.click()
        if old:
            page.get_by_role("button", name="나중에 선택하고 닫기").click()
        expect(page.get_by_role("button", name="IDE 연결 관리", exact=True)).to_be_visible()
        return page

    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True, args=[cert]) as browser:
        with seat.profile(browser, origin) as previous, seat.profile(browser, origin) as replacement:
            old = enter(previous, old=True)
            assert number in old.locator("body").text_content()
            new = enter(replacement)
            later = new.get_by_role("button", name="나중에 선택하고 닫기")
            if later.is_visible():
                later.click()
            old.bring_to_front()
            old.clock.fast_forward(20_100)
            expect(old.get_by_test_id("student-seat-ended")).to_be_visible()
            assert number not in old.locator("body").text_content()
            assert student.client.request(result)["result"]["score"] == 60
            print("browser switched, IDE still active", flush=True)
            new.bring_to_front()
            new.get_by_role("button", name="IDE 연결 관리", exact=True).click()
            modal = new.get_by_role("dialog", name="IDE 연결 관리", exact=True)
            expect(modal.locator("dd")).to_have_text(["1개", "0개", "0개"])
            modal.get_by_role("button", name="이 수업의 IDE 연결 해제", exact=True).click()
            expect(modal).to_contain_text("이 수업의 IDE 연결을 해제했습니다.")
            try:
                student.client.request(result)
            except demo["DemoHTTPError"] as error:
                assert error.status == 401
            else:
                raise AssertionError("IDE session still active")
            assert not errors
            app.log.update(chrome=browser.version, abandoned_browser_cleared=True, ide_survived_login=True,
                           ide_disconnect_http=401, web_errors=len(errors))
            print("IDE disconnect confirmed", flush=True)


def classroom(app, owner, faculty):
    demo = runpy.run_path(str(first.ROOT / "scripts/demo_python_class.py"))
    other, _ = first._login(demo, app.web, "faculty", faculty)
    base, course = first._open_section(app, demo, owner, other)
    teacher, _ = first._login(demo, app.web, "faculty", faculty)
    number, peer = seat.STUDENTS
    accounts = first.trial.prepare(app, demo, teacher, base, course)
    print("two accounts, distinct PDFs and marks", flush=True)
    task = demo["publish"](teacher, base, course, first._assignment_admin(app.root, seat.IMAGE),
                           preset=first.QUICK_START)
    example = first.build_workshop(first.QUICK_START)
    with ZipFile(BytesIO(example["starter"])) as archive:
        starter = {"main.py": archive.read("main.py")}
    student = first._connect(demo, starter, app.web, app.api, course, number, accounts[number], task)
    bundles = seat.BundleStore(app.stage / "client")
    receipts = []
    with ZipFile(BytesIO(example["grading"])) as private:
        for role, score in (("solution", 100), ("negative", 60)):
            ref, result = demo["submit"](student.client, task, bundles, private.read(role + "/main.py"))
            assert result["score"] == score and ref not in receipts
            if receipts:
                best = result["previous_best"]
                assert (best["submission_id"], best["score"]) == (receipts[0], 100)
            receipts.append(ref)
            print("addition", score, flush=True)
    handoff(app, demo, course, accounts[number], student, receipts[-1])
    for who in (number, peer):
        portal, _ = student_login(demo, app.web, who, accounts[who])
        page = portal.request(f"/courses/{course}/results").decode()
        block = page.split(f'data-score-assignment="{task}"', 1)[1]
        if who == number:
            assert block.index("60 / 100점") < block.index("100 / 100점")
        else:
            assert not any(r in page for r in receipts) and "60 / 100점" not in page
    app.log.update(assignment=first.QUICK_START, submissions=2, current=60, prior_best=100,
                   results_after_disconnect=True, second_student_no_submission=True, mfa_verified=True)


def run(args):
    rev = REVIEW.revision[:12]
    candidate = args.media / ("Autograde-Portal-Review-" + rev) / "candidate"
    check(candidate, release=rev)
    info = json.loads(_read(candidate / "portal/release.json", 8192))
    server = info["editions"][args.operator]
    args.archive = candidate / "portal" / server["file"]
    args.sha256, args.image = server["zip_sha256"], seat.IMAGE
    seat.RunnerImageAvailabilityChecker().check(seat.normalize_runner_image(seat.IMAGE))
    with seat.exclusive_rehearsal(), seat.qa_run.attempt(args.output, args.media, mac_grading=True) as (folder, log):
        app = first.Installation(folder, args, log)
        app.install()
        manifest = app.source / ".autograde-source-manifest.json"
        assert sha256(manifest.read_bytes()).hexdigest() == server["manifest_sha256"]
        assert log["source_commit"] == REVIEW.revision and log["wheel_sha256"] == server["wheel_sha256"]
        assert log["google_available"] is (args.operator == "google")
        if log["google_available"]:
            log["google_connection"] = installed_google_connection.exercise(app)
            print("installed Google connector, synthetic provider", flush=True)
        first.verify_status(app, "create")
        first.premature_start(app)
        subprocess.run([*app.identity(), "init"], env=app.env, capture_output=True,
                       timeout=20, check=True, cwd=app.root)
        first.verify_status(app, "resume")
        owner, faculty = (secrets.token_urlsafe(26) for _ in range(2))
        app.accounts(owner, faculty)
        first.verify_status(app, "ready")
        with app.serving():
            first.verify_status(app, "service-active")
            classroom(app, owner, faculty)
        seat.check_ports()
        first.verify_status(app, "ready")
        check(candidate, release=rev)
        log.update(passed=True, local_https=True, synthetic=True, production_approved=False,
                   candidate_sha256=REVIEW.candidate, installer_sha256=args.sha256, bytes=seat._size(folder))
    result = json.loads(_read(args.output / "summary.json", 65536))
    assert (result == dict(log, scratch_removed=True) and not os.path.lexists(folder)
            or result == dict(log, scratch_removed=False, retained_empty_directories=4)
            and seat._size(folder) == 0 and len(list(folder.rglob("*"))) == 3)
    print("verified", args.operator, flush=True)
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), required=True)
    parser.add_argument("--offline", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if (not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode or os.geteuid() == 0
            or sys.version_info[:2] != (3, 12) or (sys.platform, platform.machine()) != ("darwin", "arm64")
            or not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent
            or args.output.parent.stat().st_uid != os.geteuid() or args.output.parent.stat().st_mode & 0o077
            or os.path.lexists(args.output) or args.output.is_relative_to(args.offline.resolve())):
        parser.error("Apple Silicon 일반 계정에서 Python 3.12 -IB와 전용 임시 경로를 사용하세요.")
    os.umask(0o077)
    try:
        run(args)
    except BaseException as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
