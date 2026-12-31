"""Offline Mac rehearsal of a schema-29 upgrade with student work after the change."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sys
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from check_installed_classwork import prior, backup, program, refuse
from check_seat_update import fingerprint
from check_interruptions_update import CLEAR, IMAGE, PREVIOUS, SCHEMA, material, records, verify_class, verify_incident
from scripts.portal_update import interruptions_release as release
from scripts.qa_files import _cli_path, _read

kit, trial, switch = prior.kit, prior.trial, prior.trial.update


def replace(app, args, manifest, snapshot, *, rollback=False, interrupted=0):
    action = "rollback" if rollback else "upgrade"
    before = program(app)
    state = fingerprint(app.root)
    plan = switch._invoke(app, args, action + "-plan")
    assert plan["status"] == action + "-available"
    assert before == program(app) and state == fingerprint(app.root)
    print(action, "plan checked, replacing application", flush=True)
    answer = switch._invoke(app, args, action, snapshot)
    assert answer["status"] == ("rolled-back" if rollback else "upgraded")
    assert answer["backup_checks"] == 2 and answer["proxy_changed"] is False
    assert answer["started"] is answer["data_restored"] is answer["production_approved"] is False
    assert answer["schema_verification"] == SCHEMA
    expected = dict(CLEAR, interrupted=interrupted)
    assert json.dumps(answer["grading_at_switch"], sort_keys=True) == json.dumps(expected, sort_keys=True)
    assert "grading_at_switch" not in plan
    assert answer["requested_version"] == answer["installed_version"] == release.COMMITS[1 if rollback else 2][:12]
    assert program(app) != before and state == fingerprint(app.root)
    switch._use_installed(app, manifest)
    prior_record = program(app)
    now = "upgrade-available" if rollback else "up-to-date"
    assert switch._invoke(app, args, "upgrade-plan")["status"] == now
    if not rollback:
        assert switch._invoke(app, args, "upgrade")["status"] == now
    assert switch._invoke(app, args, "recover-upgrade")["status"] == "no-pending-upgrade"
    assert state == fingerprint(app.root) and prior_record == program(app)
    assert sha256(snapshot[0].read_bytes()).hexdigest() == snapshot[-1]
    app.log["switches"].append(dict(action=action, status=answer["status"], backup_checks=2,
                                    schema_verification=SCHEMA, installed_tree_matched=True,
                                    unchanged_files=len(state), proxy_changed=False, no_pending=True,
                                    grading_at_switch=expected))
    print(action, "verified", flush=True)


def recover_copy(app, args, current, receipts=4):
    """Restore into an empty replacement using the new edition's setup, never the old CLI."""
    from restore_class import _replace
    origin = app.stage / "replacement"
    origin.mkdir(mode=0o700)
    app.source = kit._prepare(SimpleNamespace(operator=args.operator, archive=args.target,
                              sha256=release.INSTALLERS[args.operator, 2]), origin)
    app.profile = app.stage / "test.json"
    app.entry = [sys.executable, "-B", app.source / "scripts/deploy/deploy.py"]
    assert json.loads((app.source / ".autograde-source-manifest.json").read_bytes()) == app.manifest
    initial = app.root.lstat()
    previous, offline = app.stage / "previous", app.stage / "offline"
    assert not os.path.lexists(previous) and not os.path.lexists(offline)
    _replace(app, current, receipts)
    # QA cleanup recognizes only previous/ and server/ as grading mounts.
    assert os.path.samestat(initial, offline.lstat()) and not os.path.lexists(previous)
    offline.rename(previous)
    assert os.path.samestat(initial, previous.lstat())
    app.log["replacement_restore"] = True
    switch._use_installed(app, app.manifest)


def classroom(app, args):
    import classwork_course as course
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    old = app.manifest
    new = switch._manifest(args.target, args.operator, installers=release.INSTALLERS)
    assert old != new
    app.install()
    args.owner, args.faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(args.owner, args.faculty)
    log = app.log
    log.update(comparisons=[], switches=[])
    with app.serving():
        ctx = course.before(demo, app, args)
    log["initial"] = course.stopped(app, ctx)
    stale = app.backup(0, receipts=2)
    current = backup(app, 2, 2)
    assert stale[-1] != current[-1]
    refuse(app, args, "upgrade", stale)
    log["superseded_backup_rejected"] = True
    replace(app, args, new, current)
    assert course.stopped(app, ctx) == log["initial"]
    original = backup(app, 2, 2)
    with app.serving():
        log["report_update"] = course.after(demo, app, ctx, split=True)
    log["report_state"] = course.stopped(app, ctx)
    app.invoke("rehearse-restore", *original, "--compare-data-root", app.root / "data",
               ops=True, denied="report_history_mismatch")
    refuse(app, args, "rollback", original)
    log["stale_report_rejected"] = True
    print("Stale backup refused on changed report with unchanged receipt count", flush=True)
    backup(app, 2, 3)
    with app.serving():
        log["resubmissions"] = course.finish(demo, app, ctx)
    log["final_state"] = course.stopped(app, ctx)
    latest = backup(app, 4, 3)
    replace(app, args, old, latest, rollback=True)
    backup(app, 4, 3)
    with app.serving():
        log["after_rollback"] = course.restored(demo, app, ctx)
    assert course.stopped(app, ctx) == log["final_state"]
    again = backup(app, 4, 3)
    replace(app, args, new, again)
    current = backup(app, 4, 3)
    recover_copy(app, args, current)
    assert course.stopped(app, ctx) == log["final_state"]
    with app.serving():
        log["after_restore"] = course.restored(demo, app, ctx)
    assert log["after_rollback"] == log["after_restore"]
    assert course.stopped(app, ctx) == log["final_state"]
    backup(app, 4, 3)
    assert app.invoke("status")["running"] is False
    log.update(restored_to_new_install=True, stopped=True)


def run(args):
    updater, pins, proof = material(args.media, args.maintenance)
    if args.check or args.verify:
        if args.verify:
            proof.update(records(proof))
        print(json.dumps(dict(proof, media_verified=True, installed_now=False), sort_keys=True))
        return
    assert trial.IMAGE == IMAGE and prior.TARGET == PREVIOUS
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or any(dest.is_relative_to(p.resolve()) for p in (args.offline, args.media, ROOT))):
        raise ValueError("Use a new private Mac test directory")
    args.image = trial.IMAGE
    from check_fast_classroom_upgrade import local_docker, verify_grader, grader_for
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT"))
    endpoint = local_docker()
    assert args.image == grader_for("macos-arm64")
    trial.RunnerImageAvailabilityChecker().check(trial.normalize_runner_image(args.image))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        # Run the verified updater from the private tree. The two installers
        # have identical basenames, but distinct digest and manifest pins.
        args.updater = stage / updater.name
        payload = _read(updater, 2 << 20)
        assert sha256(payload).hexdigest() == proof["updater_sha256"]
        args.updater.write_bytes(payload)
        args.archive, args.target = pins[args.operator, 1], pins[args.operator, 2]
        args.sha256 = release.INSTALLERS[args.operator, 1]
        app = kit.Installation(stage, args, log)
        assert log["source_commit"] == proof["source_commit"]
        assert log["google_available"] is (args.operator == "google")
        log.update(proof, target_sha256=release.INSTALLERS[args.operator, 2])
        app.env["DOCKER_HOST"] = endpoint
        verify_grader("macos-arm64", app.env, stage)
        if args.interrupted:
            import interruptions_course
            log.update(switches=[], comparisons=[])
            interruptions_course.exercise(app, args, replace, recover_copy)
        else:
            classroom(app, args)
        assert log["stopped"] is True and log["replacement_restore"] is True
        assert app.invoke("status")["running"] is False
        assert _read(args.updater, 2 << 20) == payload
        assert material(args.media, args.maintenance) == (updater, pins, proof)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                   bytes=trial._size(stage))
        validate = verify_incident if args.interrupted else verify_class
        # Reject incomplete evidence before the harness can remove its private files.
        validate(dict(log, scratch_removed=True), proof, args.operator)
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        count = summary["retained_empty_directories"]
        assert count in (4, 7) and summary == dict(log, scratch_removed=False, retained_empty_directories=count)
        assert trial._size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    validate(summary, proof, args.operator)
    print("Verified", args.operator, "29 → 29 with rollback and restore", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--maintenance", type=_cli_path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Also check saved installation records")
    mode.add_argument("--check", action="store_true", help="Verify both archived pairs and the update kit only")
    cli.add_argument("--interrupted", action="store_true", help="Check a single interrupted submission")
    cli.add_argument("--operator", choices=("standard", "google"))
    cli.add_argument("--offline", type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    live = (args.operator, args.offline, args.output)
    readonly = args.check or args.verify
    if (args.verify and args.maintenance) or (readonly and (any(live) or args.interrupted)) or (not readonly and not all(live)):
        cli.error("Use --check, --verify or --operator, --offline and --output together")
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB on the dedicated Apple Silicon test host")
    os.umask(0o077)
    try:
        run(args)
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
