"""Exercise the shipped field kit after a real upgrade of a populated Mac classroom."""
from argparse import ArgumentParser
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
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_installed_attachment as update
import check_service_lab_live as live
import classwork_course as course
from scripts import build_service_lab as shipping
from scripts.qa_files import _cli_path, _read

driver, kit = update.driver, live.kit
release = update.records.release
PROOF = ROOT / "docs/testing/assets/grade227"


def payload(media):
    archive = media / shipping.ZIP
    evidence = shipping.build(media, archive, check=True)
    assert evidence == json.loads(_read(PROOF / "kit.json", 8192))
    data = _read(archive, shipping.LIMIT)
    assert live.digest(data) == evidence["zip_sha256"]
    with ZipFile(BytesIO(data)) as z:
        return z.read("lab/Lab.pyz"), z.read("lab/Seat.pyz")


def incompatible(app, program, edition):
    # The old and new inspectors must never issue a seat request for each other's server.
    base = app.stage / ("mismatch-" + live.digest(program)[:12])
    base.mkdir(mode=0o700)
    tool, dest = base / "Lab.pyz", app.stage / (base.name + "-result")
    tool.write_bytes(program)
    proc = subprocess.run([sys.executable, "-ISB", tool, "--expect", edition, "--target", live.TARGET,
                           "--ticket", secrets.token_hex(16), "--root", app.root, "--save", dest],
                          capture_output=True, cwd=base, env=app.env, timeout=360)
    assert proc.returncode == 1 and proc.stdout == _read(dest / "report.json", 4096)
    report = json.loads(proc.stdout)
    assert report["ok"] is False and report["room"] is None and not (dest / "room.json").exists()
    assert report["installation"] != "verified"
    return report["installation"]


def upgraded(app, args, demo, ctx, commands):
    with ZipFile(args.media / shipping.page.SOURCE_ZIP) as archive:
        previous = archive.read("tool/lab/Lab.pyz")
    assert live.digest(previous) == live.lab.OLD_LAB
    app.log["previous_tool_rejected"] = incompatible(app, previous, args.operator)
    request, report, pin = live.inspect(app, commands, args.operator)
    a, first = live.station(app, commands[1], request, "A", trusted=True)
    b, second = live.station(app, commands[1], request, "B", trusted=True)
    assert a != b
    print("Inspected switched installation and two loopback seats", flush=True)
    assert ctx.stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
    admin, _ = course.trial._teacher(demo, ctx.mfa, app.web)
    teacher, _ = course.kit._login(demo, app.web, "faculty", ctx.faculty)
    ops = live.readiness(app, demo, admin, teacher, ctx.base)
    fresh = json.loads(_read(PROOF / "live" / (args.operator + ".json"), 64 << 10))
    assert fresh["installed_bom_sha256"] == pin
    for label, value in dict(report=report, A=first, B=second, operations=ops).items():
        assert fresh["fixtures"][label] == value, label
    app.log.update(lab_sha256=live.digest(commands[0]), seat_sha256=live.digest(commands[1]),
                   installed_bom_sha256=pin, normalized_diagnostics_match=True, readiness_passed=7,
                   distinct_seat_runs=True, physical_seats=False)
    app.log["preserved"] = course._verify(demo, app, teacher, ctx)
    course._peer(demo, app, ctx, save=True)
    app.log["resubmissions"] = course._finish(demo, app, teacher, ctx)


def run(args):
    dest, ed = args.output, args.operator
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
    assert dest.parent.resolve(strict=True) == dest.parent and not os.path.lexists(dest)
    assert dest.parent.stat().st_uid == os.getuid() and not dest.parent.stat().st_mode & 0o077
    assert not any(dest.is_relative_to(p.resolve()) for p in (args.offline, args.media, ROOT))
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    endpoint = live.local_docker()
    args.image = live.grader_for(live.TARGET)
    assert args.image == driver.IMAGE
    live.lesson.RunnerImageAvailabilityChecker().check(live.lesson.normalize_runner_image(args.image))
    updater, pins, proof = update.records.material(args.media)
    args.archive, args.target = pins[ed, 1], pins[ed, 2]
    args.sha256 = release.INSTALLERS[ed, 1]
    commands = payload(args.media)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        args.updater = stage / updater.name
        args.updater.write_bytes(_read(updater, 2 << 20))
        assert live.digest(args.updater.read_bytes()) == proof["updater_sha256"]
        with patch.object(kit, "_certificate", live._trial_tls):
            app = kit.Installation(stage, args, log)
        assert log["source_commit"] == proof["source_commit"] and log["modified"] is False
        log.update(proof, target_sha256=release.INSTALLERS[ed, 2], switches=[], comparisons=[])
        app.env["DOCKER_HOST"] = endpoint
        live.verify_grader(live.TARGET, app.env, stage)
        manifest = driver.switch._manifest(args.target, ed, installers=release.INSTALLERS)
        app.install()
        args.owner, args.faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
        app.accounts(args.owner, args.faculty)
        with app.serving():
            log["new_tool_rejected"] = incompatible(app, commands[0], ed)
            ctx = course.before(demo, app, args)
        log["initial"] = course.stopped(app, ctx)
        snapshot = driver.backup(app, 2, 2)
        with patch.object(driver, "release", release), patch.object(driver, "fingerprint", update.stopped_files):
            update.transition(app, args, manifest, snapshot)
        assert course.stopped(app, ctx) == log["initial"]
        driver.backup(app, 2, 2)
        with app.serving():
            upgraded(app, args, demo, ctx, commands)
        log["final_state"] = course.stopped(app, ctx)
        driver.backup(app, 4, 3)
        assert app.invoke("status")["running"] is False
        assert update.records.material(args.media) == (updater, pins, proof) and commands == payload(args.media)
        log.update(passed=True, stopped=True, synthetic=True, local_https=True, production_approved=False,
                   bytes=driver.trial._size(stage), trial_sha256=live.digest(Path(__file__).read_bytes()))
    saved = json.loads(_read(dest / "summary.json", 64 << 10))
    if saved["scratch_removed"]:
        assert saved == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert saved == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert driver.trial._size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified school upgrade, field checks and resubmissions", ed, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use isolated Python 3.12 -IB on the dedicated Apple Silicon test host")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
