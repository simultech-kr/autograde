"""Receive a signed classroom kit, run two loopback seats, teach and restore on Apple Silicon."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import pwd
import re
import runpy
import secrets
import subprocess
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT), str(ROOT / "src")]
from scripts import build_service_school_lab as lab
from scripts.qa_files import _read, _cli_path
import check_service_school as school
import check_service_lab_live as live
import check_opening_mac as installer
import check_installed_deadlines as due
import check_deadlines_lab_class as seats
import institution_web_capacity as web
from restore_class import _download, _replace
from playwright.sync_api import expect, sync_playwright

kit, lesson, progress = live.kit, live.lesson, live.operations.progress
EDITION = ("standard", "google")
TARGET = "macos-arm64"
PROOFS = ROOT / "docs/testing/assets"
RELEASE = "81c570880dc0"


def receive(app, args, delivery):
    """Run the two real approval CLIs. Only the new combined ZIP is executed at the school."""
    edition = args.operator
    number = school.STANDARD if edition == "standard" else school.GOOGLE
    with school.signer() as keys:
        trial = school.Trial(args.media, app.stage, *keys)
        room, _ = trial.order(edition, number)
        # Preserve the earlier stand-alone desk for byte comparison in the private test tree.
        saved = room / "tool"
        previous = saved.rename(app.stage / "standalone")
        raw = _read(args.media / lab.ZIP, 1 << 20)
        assert live.digest(raw) == delivery["zip_sha256"]
        expected = {"tool/" + k for k in ("School-Intake.pyz", "START.html", "SHA256SUMS",
                                            "lab/START.html", "lab/Lab.pyz", "lab/Seat.pyz")}
        with ZipFile(BytesIO(raw)) as package:
            assert sorted(package.namelist()) == sorted(expected)
            for name in expected:
                f = room / name
                f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with f.open("xb") as stream:
                    stream.write(package.read(name))
        assert _read(saved / "School-Intake.pyz", 512 << 10) == _read(previous / "School-Intake.pyz", 512 << 10)
        subprocess.run(["/usr/bin/shasum", "-a", "256", "-c", "SHA256SUMS"], cwd=saved, check=True,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        trial.exchange(room, number, "active")
    prepared = room / "checks/request-000001/verified/classroom"
    status = json.loads(_read(prepared.parent / "status.json", 4096))
    receipt = json.loads(_read(prepared / "receipt.json", 4096))
    assert status["state"] == "active" and receipt["dispatch_sha256"] == status["dispatch_sha256"]
    assert receipt["recipient_matched"] and receipt["receiver_sha256"] == delivery["intake_sha256"]
    assert receipt["edition"] == edition and receipt["target"] == TARGET
    assert receipt["runner_image"] == args.image and receipt["release"] == RELEASE
    assert receipt["prepared_server_files"] == (507 if edition == "standard" else 508)
    tools = saved / "lab"
    for name, pin in lab.PINS.items():
        raw = _read(tools / name, 1 << 20)
        assert live.digest(raw) == pin and _read(prepared / "school" / name, 1 << 20) == raw
    grader = prepared / lab.intake.receipt.grader(TARGET)
    result = json.loads(subprocess.check_output([sys.executable, "-ISB", grader, "--check", "--json"],
                                                env=app.env, cwd=prepared, timeout=120))
    assert result["status"] == "reused" and result["probe"] == "ok" and result["runner_image"] == args.image
    app.log.update(signed_files=11, verified_signatures=4, recipient_matched=True, verified_status=True,
                   prepared_files=receipt["prepared_server_files"], grader_reused=True)
    print("Signed shipment received, grader probe passed", flush=True)
    return prepared, tools


def inspection(app, prepared, tools, page, edition):
    page.goto((tools.parent / "START.html").as_uri())
    page.locator("#open-lab").click()
    assert page.url == (tools / "START.html").as_uri()
    for name in ("Lab", "Seat"):
        assert page.locator("#" + name.lower() + "Pin").inner_text() == lab.PINS[name + ".pyz"]
    seats.upload(page, "statusIn", prepared.parent / "status.json")
    seats.upload(page, "receiptIn", prepared / "receipt.json")
    page.locator("#prepare").click()
    expect(page.locator("#lesson")).to_be_visible()
    assert page.locator("#practice input").count() >= 16
    expect(page.locator("#practice input:checked")).to_have_count(0)
    page.locator("#lessonNext").click()
    line = page.locator("#serverCmd code").text_content()
    match = re.fullmatch(r"python3\.12 -ISB Lab\.pyz --expect " + edition +
                         r" --target macos-arm64 --ticket ([a-f0-9]{32}) --save", line)
    assert match
    dest = app.stage / "seat-report"
    result = subprocess.run([sys.executable, *line.split()[1:]], cwd=tools, env=app.env, timeout=470,
                            input=f"{app.root}\n{dest}\n".encode(), capture_output=True)
    assert result.returncode == 0 and result.stdout == _read(dest / "report.json", 4096)
    report = json.loads(result.stdout)
    assert report["ticket"] == match[1] and report["scope"] == "live" and report["ok"]
    assert not report["production_approved"] and report["release"] == RELEASE
    assert report["installation"] == report["packages"] == "verified" and report["routes"] == "passed"
    assert report["internal"] == report["https"] == [] and report["portal"] == "ok"
    assert report["target"] == TARGET and report["edition"] == edition
    bom = live.digest(_read(dest / "installed.cdx.json", 2 << 20))
    prior = json.loads(_read(PROOFS / "grade227/live" / (edition + ".json"), 64 << 10))
    assert prior["installed_bom_sha256"] == bom
    request = _read(dest / "room.json", 4096)
    assert live.digest(request) == report["room"]
    room = json.loads(request)
    for field in ("ticket", "edition", "target", "release", "checked_at"):
        assert room[field] == report[field]
    for role in ("web", "api"):
        url = room[role + "_url"]
        assert url == getattr(app, role).public_base_url and re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", url)
        assert url.encode() not in result.stdout
    seats.upload(page, "reportIn", dest / "report.json")
    page.locator("#goSeats").click()
    a = seats.station(page, app, tools, request, "A", trusted=True)
    bad = seats.station(page, app, tools, request, "B", trusted=False)
    expect(page.locator("#goReview")).to_be_disabled()
    expect(page.locator("#inB p")).to_contain_text("인증서")
    b = seats.station(page, app, tools, request, "B", trusted=True)
    assert len({a["run"], b["run"], bad["run"]}) == 3
    page.locator("#goReview").click()
    expect(page.locator("#download")).to_be_disabled()
    page.locator("#begin").click()
    app.log.update(installed_bom_sha256=bom, packages=report["present"], distinct_seat_runs=True,
                   seat_checks={k["seat"]: k["checks"] for k in (a, b)}, tls_rejected_and_recovered=True,
                   seat_folders_removed=True, physical_seats=False)
    print("Server inspection accepted, paired seats and certificate recovery passed", flush=True)


def check_lab(app, tools, prepared, demo, admin, teacher, base, edition):
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        page = browser.new_page(offline=True, service_workers="block", locale="ko-KR")
        page.set_default_timeout(8000)
        events = []
        page.on("pageerror", lambda _: events.append("error"))
        page.on("request", lambda r: events.append("network") if r.url.startswith(("http:", "https:")) else None)
        page.on("download", lambda _: events.append("download"))
        inspection(app, prepared, tools, page, edition)
        live.readiness(app, demo, admin, teacher, base)
        report = admin.request(live.operations.BOARD + "/diagnostics.json")
        seats.upload(page, "opsIn", dict(name="operations.json", mimeType="application/json",
                                         buffer=json.dumps(report, ensure_ascii=False).encode()))
        expect(page.locator("#opsIn p")).to_contain_text("7/7")
        expect(page.locator("input[type=checkbox]:checked")).to_have_count(0)
        expect(page.locator("#download")).to_be_disabled()
        assert not events
        app.log.update(offline_browser=True, chrome=browser.version, manual_checks=0, approval_exported=False,
                       unapproved_export_blocked=True, privileged_diagnostics_denied=True, readiness_passed=7,
                       python_validation=[100, 0])
    print("Admin 7/7, no manual sign-off", flush=True)


def practice(demo, app, teacher, base, key, task, pins):
    detail = base + "/assignments/" + task
    web._grant(demo, teacher, detail, "practice-sharing")
    web._grant(demo, teacher, detail, "web-submission")
    practice_zip = teacher.request(detail + "/downloads/practice.zip")
    with ZipFile(BytesIO(practice_zip)) as archive:
        assert archive.namelist() == ["Autograde-Python-Lab.html"]
        html = archive.read(archive.namelist()[0])
        marker = b'<script type="application/json" id="data">'
        data = json.loads(html.split(marker, 1)[1].split(b"</script>", 1)[0])
        lesson_data, = data["lessons"]
        root = app.source / "src/autograde/workshops/python_bicycle"
        assert lesson_data["starter"] == (root / "starter/main.py").read_text()
        assert lesson_data["task"] == (root / "starter/README.md").read_text().strip()
        cases = json.loads((root / "instructor/tests.json").read_bytes())["tests"]
        assert len(cases) == 5 and len(lesson_data["cases"]) == 3
        assert lesson_data["cases"] == [dict(name=c["title"], input=c["input"], output=c["output"])
                                         for c in cases if c.get("public") and c.get("practice")]
    scope = f"/student/api/course/{key}/assignments/{task}"
    for student, password in pins.items():
        portal, csrf = web._login(demo, app.web, student, password)
        try:
            overview, token, _ = web._overview(portal, scope, key, student, task)
            assert len(overview["latest"]) == int(student == progress.AUTHOR)
            assert portal.request(scope + "/practice.zip", form=dict(csrf=token)) == practice_zip
        finally:
            portal.request("/student/api/logout", form=dict(csrf=csrf))
    app.log.update(practice_downloads=len(pins), public_examples=3, practice_bytes=len(practice_zip))


def run_lesson(app, demo, admin, teacher, base, key):
    students = progress.AUTHOR, progress.PEER
    attempts = {student: [] for student in students}
    common = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(days=1)
    personal = common + timedelta(minutes=45)
    enrol, tasks, pins = kit.enroll_one, [], {}

    def register(driver, instructor, course_key, student):
        pins[student] = enrol(driver, instructor, course_key, student)
        return pins[student]

    def publish(*args):
        tasks.append(demo["publish"](*args, due_at=common.isoformat()))
        return tasks[0]

    def submit(client, task, store, source):
        assert tasks == [task]
        # The API identifies the complete submitted bundle, including its manifest.
        bundle = demo["_submission_bundle"](store, source)
        version = "sha256:" + live.digest(bundle.path.read_bytes())
        sid, result = demo["submit_bundle"](client, task, bundle)
        assert result["source_sha256"] == bundle.digest == version
        attempts[progress.AUTHOR].append((sid, result["score"], version, source))
        if len(attempts[progress.AUTHOR]) == 1:
            due._extend(demo, teacher, base, task, personal)
        return sid, result

    with patch.object(kit, "enroll_one", register), patch.object(due, "STUDENTS", students):
        record = progress.check(app, dict(demo, publish=publish, submit=submit), admin, teacher, base, key)
        assert record["latest"] == 60 and record["previous_best"] == 100
        assert record["report_progress"]["versions"] == 3 and record["report_progress"]["peer_isolated"]
        assert set(pins) == set(students) and len(attempts[progress.AUTHOR]) == 2
        due._deadlines(demo, app, key, tasks[0], pins, common, personal)
    print("IDE submission, resubmission, individual deadline and report versions passed", flush=True)
    practice(demo, app, teacher, base, key, tasks[0], pins)
    print("Both student ZIP downloads matched instructor and public cases", flush=True)
    app.log.update(record, first_receipt_unchanged=True, individual_deadline_minutes=45,
                   deadlines_private=True, student_and_ide_agree=True, schema=29)
    return tasks[0], attempts, common, personal, pins


def check_restored(app, demo, key, lesson_data):
    task, attempts, common, personal, pins = lesson_data
    scope = f"/student/api/course/{key}/assignments/{task}"
    with patch.object(due, "STUDENTS", (progress.AUTHOR, progress.PEER)):
        assert due._database(app, 29, task, attempts, common, personal)
    with app.serving():
        for student, password in pins.items():
            portal, csrf = web._login(demo, app.web, student, password)
            try:
                overview, token, revision = web._overview(portal, scope, key, student, task)
                seat = web.WebSeat(portal, csrf, scope, token, revision)
                trial = SimpleNamespace(course=key, assignment=task)
                for attempt in attempts[progress.AUTHOR]:
                    _download(seat, trial, attempt, denied=student != progress.AUTHOR)
                report = progress._report(portal, csrf, scope + "/report", "load")
                if student == progress.AUTHOR:
                    first, second = attempts[student]
                    latest, = overview["latest"]
                    assert (latest["submission_id"], latest["score"], latest["code_version"]) == second[:3]
                    assert [(r["submission_id"], r["score"], r["code_version"])
                            for r in overview["history"]] == [second[:3], first[:3]]
                    assert (latest["previous_best_id"], latest["previous_best_score"]) == (first[0], 100)
                    assert len(report["history"]) == 3 and report["blocks"][0]["markdown"] == progress.DRAFT
                    evidence = report["blocks"][0]["evidence"]
                    assert evidence["submission_id"] == second[0] and evidence["score"] == 60
                    assert evidence["source"].encode() == second[3]
                else:
                    assert not overview["latest"] and not report["head"] and not report["history"]
            finally:
                portal.request("/student/api/logout", form=dict(csrf=csrf))
    app.log.update(restored_scores=True, restored_versions=3, restored_peer_isolated=True,
                   restored_current_code=True, restored_deadlines=True, source_versions_checked=2,
                   peer_source_denials=2)


def run(args):
    dest, edition = args.output, args.operator
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
    assert dest.parent.resolve(strict=True) == dest.parent and not os.path.lexists(dest)
    assert dest.parent.stat().st_uid == os.getuid() and not dest.parent.stat().st_mode & 0o077
    assert not any(dest.is_relative_to(p.resolve()) for p in (args.offline, args.media, ROOT))
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    delivery = lab.build(args.media, args.media / lab.ZIP, check=True)
    assert delivery["release"] == lab.RELEASE == live.VERSION == RELEASE
    assert delivery == json.loads(_read(PROOFS / "grade230/kit.json", 8192))
    # The received installer uses the user's Docker Desktop socket. Confirm the
    # active context addresses that same socket before starting the trial.
    socket = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".docker/run/docker.sock"
    assert socket.resolve(strict=True) == socket and socket.is_socket() and socket.stat().st_uid == os.getuid()
    assert socket.samefile(Path(live.local_docker().removeprefix("unix://")))
    endpoint = "unix://" + str(socket)
    args.image = live.grader_for(TARGET)
    assert args.image == progress.IMAGE
    lesson.RunnerImageAvailabilityChecker().check(lesson.normalize_runner_image(args.image))
    catalog = lab.intake.order.intake
    args.archive = args.media / catalog.PORTAL / catalog.server(edition)
    args.sha256 = lab.intake.order.original.INSTALLERS[edition, 2]
    assert live.digest(_read(args.archive, 34 << 20)) == args.sha256
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        with patch.object(kit, "_certificate", live._trial_tls):
            app = kit.Installation(stage, args, log)
        assert log["source_commit"].startswith(RELEASE) and log["modified"] is False
        assert log["google_available"] is (edition == "google")
        assert live.digest(json.dumps(app.manifest, sort_keys=True).encode()) == lab.MANIFESTS[edition]
        app.env["DOCKER_HOST"] = endpoint
        live.verify_grader(TARGET, app.env, stage)
        prepared, tools = receive(app, args, delivery)
        # This driver checks the received source tree against the operator ZIP
        # then runs the school's own Portal-Offline.pyz, including an identical retry.
        with patch.object(installer, "VERSION", RELEASE):
            installer.install(app, prepared / "ready")
        assert app.source.is_relative_to(prepared) and app.env["DOCKER_HOST"] == endpoint
        owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
        app.accounts(owner, faculty)
        assert app.invoke("setup-status")["first_admin"] == "ready"
        with app.serving():
            assert app.invoke("setup-status")["first_admin"] == "service-active"
        app.backup(0, receipts=0)
        with app.serving():
            admin, teacher, base, course = lesson._section(app, demo, owner, faculty)
            check_lab(app, tools, prepared, demo, admin, teacher, base, edition)
            data = run_lesson(app, demo, admin, teacher, base, course)
        with patch.object(due, "STUDENTS", (progress.AUTHOR, progress.PEER)):
            assert due._database(app, 29, *data[:4])
        app.vault = stage / "after-class-backup"
        app.vault.mkdir(mode=0o700)
        archive = app.backup(0, receipts=2)
        initial = app.root.lstat()
        _replace(app, archive, 2)
        original, previous = stage / "offline", stage / "previous"
        assert os.path.samestat(initial, original.lstat()) and not os.path.lexists(previous)
        original.rename(previous)
        assert os.path.samestat(initial, previous.lstat())
        check_restored(app, demo, course, data)
        assert app.invoke("status")["running"] is False
        assert delivery == lab.build(args.media, args.media / lab.ZIP, check=True)
        assert len(log["routes"]) == 3 and all(r == dict.fromkeys(live.LABELS, True)
                                                for pair in log["routes"] for r in pair.values())
        log.pop("release_id")
        log.update(release=RELEASE, target=TARGET, synthetic=True, real_portal=True,
                   local_https=True, external_provider=False, local_docker=True,
                   setup_ready=True, setup_active=True, mfa=True, verified_backups=2, stopped=True,
                   replacement_restore=True, restored_receipts=2, production_approved=False,
                   redistribution_approved=False, zip_sha256=delivery["zip_sha256"],
                   trial_sha256=live.digest(_read(Path(__file__), 64 << 10)),
                   passed=True, bytes=lesson._size(stage))
    result = json.loads(_read(dest / "summary.json", 65536))
    assert result["passed"] and result["stopped"]
    assert not stage.exists() or lesson._size(stage) == 0
    assert result["scratch_removed"] == (not os.path.lexists(stage))
    print("Verified", edition, RELEASE, "and stopped", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=EDITION, required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use isolated Python 3.12 -IB on an Apple Silicon test host")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
