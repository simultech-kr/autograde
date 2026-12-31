"""A synthetic school opens the final receiver archive and teaches one loopback Python class."""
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
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_opening_ready as live
import check_school_dispatch as supplier
from scripts.school_dispatch import package, receipt
from scripts.qa_files import _cli_path, _read

kit, course, ops = live.kit, live.course, live.ops


def receive(app, media, reference):
    folder = app.stage / "school-trial"
    folder.mkdir(mode=0o700)
    code = _read(media / (package.kit.FOLDER + ".zip"), 1 << 20)
    assert sha256(code).hexdigest() == reference["zip_sha256"]
    with ZipFile(BytesIO(code)) as z:
        tool = app.stage / "independent"
        tool.mkdir(mode=0o700)
        for name in ("README.md", "SHA256SUMS", package.kit.TOOL):
            (tool / name).write_bytes(z.read("tool/" + name))
    assert package.kit.tool(media, tool, check=True)["tool_sha256"] == reference["tool_sha256"]
    supplier.issue(media, tool, folder, "standard", "macos-arm64")
    received = folder / "tool" / package.kit.TOOL
    assert sha256(received.read_bytes()).hexdigest() == reference["tool_sha256"]
    pin = (folder / "test.pin").read_text()
    answer = "\n".join(("standard", supplier.ORG, supplier.NUMBER, pin, "yes", ""))
    run = subprocess.run([sys.executable, "-ISB", received, "guided"], cwd=folder, input=answer, text=True,
                         capture_output=True, timeout=180)
    assert run.returncode == 0 and "classroom/START.html" in run.stdout and not run.stderr
    assert not any(s in run.stdout for s in (pin, supplier.ORG, supplier.NUMBER))
    prepared = folder / "classroom"
    data = json.loads(_read(prepared / "receipt.json", 4096))
    assert data["verified_signatures"] == 3 and data["recipient_matched"] and data["prepared_server_files"] == 503
    assert data["runner_image"] == app.log["image"] and data["receiver_sha256"] == reference["tool_sha256"]
    grader = prepared / receipt.grader("macos-arm64")
    check = json.loads(subprocess.check_output([sys.executable, "-ISB", grader, "--check", "--json"],
                                               cwd=prepared, timeout=120))
    assert check["probe"] == "ok" and check["status"] == "reused" and check["runner_image"] == data["runner_image"]
    app.log.update(signed_files=data["verified_files"], verified_signatures=3, recipient_matched=True,
                   tool_sha256=data["receiver_sha256"], zip_sha256=reference["zip_sha256"], grader_reused=True,
                   prepared_files=503)
    return prepared


def exercise(app, prepared):
    demo = runpy.run_path(str(live.trial.ROOT / "scripts/demo_python_class.py"))
    live.trial.install(app, prepared / "ready")
    owner, teacher_password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, teacher_password)
    assert app.invoke("setup-status")["first_admin"] == "ready"
    with app.serving():
        assert app.invoke("setup-status")["first_admin"] == "service-active"
    app.backup(0, receipts=0)
    app.log.update(verified_backup=True, setup_ready=True, setup_active=True)
    with app.serving():
        admin, teacher, base, key = ops.lesson._section(app, demo, owner, teacher_password)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
            events = []
            page.on("pageerror", lambda _: events.append("error"))
            page.on("request", lambda r: events.append("request") if r.url.startswith(("http:", "https:")) else None)
            page.goto((prepared / "START.html").as_uri())
            page.locator("a[href='school/START.html']").click()
            expect(page.locator("button[data-start=installed]")).to_be_visible()
            ticket = live.inspect(page, prepared / "school", app)
            live.verify_live(page, app, demo, admin, teacher, base, ticket)
            assert not events
            app.log.update(mfa=True, teacher_scoped=True, offline_browser=True, chrome=browser.version)
        app.log.update(ops.progress.check(app, demo, admin, teacher, base, key))
        assert app.log["latest"] == 60 and app.log["previous_best"] == 100
        print("submissions and report versions confirmed", flush=True)
        live.trial.probe(app, prepared / "school/site/Inspect.pyz", "after_class")
    app.vault = app.stage / "after-class-backup"
    app.vault.mkdir(mode=0o700)
    app.backup(0, receipts=2)
    kit.check_ports()
    app.log.update(backup_receipts=2, stopped=True)


def run(args):
    if not (__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
            and os.getuid() == os.geteuid() != 0 and sys.version_info[:2] == (3, 12)):
        raise ValueError("Dedicated Apple Silicon test host and ordinary account required.")
    with course.lab._lab(args), course.lab._interruptible():
        assert not os.path.lexists(args.output)
        archive = args.media / (package.kit.FOLDER + ".zip")
        reference = package.package(args.media, archive, check=True)
        stamp = course._stamp(args)
        assert args.image == live.trial.offline.IMAGE
        course.RunnerImageAvailabilityChecker().check(course.normalize_runner_image(args.image))
        with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            with patch.object(kit, "_certificate", live._trial_tls):
                app = kit.Installation(work, args, log)
            assert log["source_commit"].startswith(receipt.VERSION) and not log["google_available"]
            prepared = receive(app, args.media, reference)
            exercise(app, prepared)
            assert stamp == course._stamp(args) and reference == package.package(args.media, archive, check=True)
            log.update(passed=True, synthetic=True, real_portal=True, real_local_grading=True, production_approved=False,
                       external_provider=False, bytes=ops.lesson._size(work), release=receipt.VERSION,
                       trial_sha256=sha256(_read(Path(__file__).resolve(), 65536)).hexdigest())
    print("verified and stopped", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.set_defaults(operator="standard")
    os.umask(0o077)
    run(cli.parse_args())
