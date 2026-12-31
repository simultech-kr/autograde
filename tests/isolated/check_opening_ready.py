"""Synthetic first opening with a private TLS issuer, a verified backup and an offline field browser."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import runpy
import secrets
import subprocess
import sys
import time
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_opening_mac as trial
from check_inspection_browser import _ticket
from test_classroom_readiness_live import _trial_tls
from scripts import build_opening_desk as opening
from scripts.qa_files import _cli_path, _read

kit, ops, course = trial.kit, trial.ops, trial.course


def unpack(location, work, reference):
    raw = _read(location.with_suffix(".zip"), 512 << 10)
    assert sha256(raw).hexdigest() == reference["zip_sha256"]
    with ZipFile(BytesIO(raw)) as z:
        for name, pin in reference["entries"].items():
            data = z.read(opening.FOLDER + "/" + name)
            assert sha256(data).hexdigest() == pin
            path = work / opening.FOLDER / name
            path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
            with path.open("xb") as f:
                f.write(data)
    return work / opening.FOLDER


def inspect(page, desk, app):
    page.goto((desk / "site/START.html").as_uri() + "?platform=mac#standard")
    page.locator("input[value=live]").check()
    page.locator("#keepFiles").check()
    ticket = _ticket(page, "standard", "live")
    args = ["-ISB", "./Inspect.pyz", "--expect", "standard", "--ticket", ticket, "--online", "--save"]
    assert page.locator("#command").text_content() == "python3.12 " + " ".join(args)
    dest = app.stage / "live"
    proc = subprocess.run([sys.executable, *args], cwd=desk / "site", env=app.env, timeout=470,
                          input=f"{app.root}\n{dest}\n".encode(), capture_output=True)
    assert proc.returncode == 0 and str(app.stage).encode() not in proc.stdout
    assert proc.stderr.decode() == "서버 설치 폴더의 절대 경로 > 점검 결과를 저장할 새 폴더의 절대 경로 > "
    assert proc.stdout == _read(dest / "report.json", 4096)
    data = json.loads(proc.stdout)
    assert data["ticket"] == ticket and data["ok"] and data["target"] == "macos-arm64"
    page.locator("#reportFile").set_input_files(dest / "report.json")
    expect(page.locator("#diagnostic")).to_be_disabled()
    page.locator("#beginWindow").click()
    expect(page.locator("#diagnostic")).to_be_enabled()
    return ticket


def verify_live(page, app, demo, admin, teacher, base, ticket):
    status = ops.lesson.STATUS
    teacher.request(status + "/status", expected=(403,))
    assert "점검 전" in ops.lesson._notice(teacher, base)
    token = demo["field"](admin.request(ops.BOARD), "csrf")
    admin.request(status, expected=(303,), form=dict(csrf=token, python_check="yes"))
    deadline = time.monotonic() + 100
    while True:
        result = admin.request(status + "/status")
        if not result["checking"] and result["checked_at"]:
            break
        assert time.monotonic() < deadline
        time.sleep(.3)
    checks = {c["id"]: c["state"] for c in result["checks"]}
    print("classroom checks", checks, flush=True)
    assert len(checks) == 7 and set(checks.values()) == {"ok"} and result["state"] == "ready"
    assert "정답 100점, 오답 0점" in next(c["summary"] for c in result["checks"] if c["id"] == "validation")
    assert "점검 통과" in ops.lesson._notice(teacher, base)
    diagnostic = admin.request(ops.BOARD + "/diagnostics.json")
    assert diagnostic["readiness"]["checked_at"] == result["checked_at"]
    page.locator("#diagnostic").set_input_files(dict(name="operations.json", mimeType="application/json",
                                                    buffer=json.dumps(diagnostic, ensure_ascii=False).encode()))
    expect(page.locator("#verifications li[data-tone=good]")).to_have_count(7)
    expect(page.locator("#readinessPair input").first).to_be_enabled()
    expect(page.locator("#readinessPair input").last).to_be_disabled()
    with page.expect_download() as pending:
        page.locator("#saveReview").click()
    record = json.loads(pending.value.path().read_bytes())
    assert record["selected"] == [] and record["proof"]["receipt"] == ticket
    assert record["proof"]["checksPassed"] is True and record["proof"]["complete"] is False
    assert all(k not in json.dumps(record) for k in ("diagnostic_id", app.release[10:], "127.0.0.1"))
    app.log.update(checks=checks, privileged_status_denied=True, python_validation=[100, 0],
                   teacher_passed_notice=True, automatic_checks=True, manual_acceptance=False)


def exercise(app, desk, media, reference):
    demo = runpy.run_path(str(trial.ROOT / "scripts/demo_python_class.py"))
    ready, n = trial.receive(media, "standard", app.stage, desk, reference["sums_sha256"])
    app.log.update(prepared_files=n, temporary_signer=True, checked_both_signatures=True)
    trial.install(app, ready)
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, faculty)
    with app.serving():
        assert app.invoke("setup-status")["first_admin"] == "service-active"
    app.backup(0, receipts=0)
    app.log.update(verified_backup=True)
    with app.serving(), sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        admin, teacher, base, _ = ops.lesson._section(app, demo, owner, faculty)
        events = []
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        page.set_default_timeout(6000)
        page.on("request", lambda r: events.append("network") if r.url.startswith(("http:", "https:")) else None)
        page.on("pageerror", lambda _: events.append("script"))
        ticket = inspect(page, desk, app)
        verify_live(page, app, demo, admin, teacher, base, ticket)
        assert not events
        app.log.update(offline_browser=True, chrome=browser.version, mfa=True, teacher_scoped=True)
    kit.check_ports()
    app.log.update(stopped=True)


def run(args):
    if not (__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)):
        raise ValueError("Dedicated Apple Silicon test host and ordinary account required.")
    with course.lab._lab(args), course.lab._interruptible():
        assert not os.path.lexists(args.output)
        reference = opening.build(args.media, args.desk, check=True)
        stamp = course._stamp(args)
        assert args.image == trial.offline.IMAGE
        course.RunnerImageAvailabilityChecker().check(course.normalize_runner_image(args.image))
        with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            with patch.object(kit, "_certificate", _trial_tls):
                app = kit.Installation(work, args, log)
            assert log["source_commit"].startswith(trial.VERSION) and not log["google_available"]
            desk = unpack(args.desk, work, reference)
            exercise(app, desk, args.media, reference)
            assert stamp == course._stamp(args) and reference == opening.build(args.media, args.desk, check=True)
            log.update(passed=True, synthetic=True, real_portal=True, real_local_grading=True, production_approved=False,
                       external_provider=False, desk_sha256=reference["zip_sha256"], bytes=ops.lesson._size(work),
                       release=trial.VERSION, trial_sha256=sha256(_read(Path(__file__).resolve(), 65536)).hexdigest())
    print("verified and stopped", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard",), required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--desk", type=_cli_path, required=True)
    os.umask(0o077)
    run(cli.parse_args())
