"""Rehearse a one-way 28 → 29 upgrade on a disposable Apple Silicon classroom.

--check verifies the archived pair and update kit only. A live run requires
the pinned local grader, an offline dependency directory and a fresh path.
Never point this test at an existing installation.
"""
from argparse import ArgumentParser
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sqlite3
import sys
import time
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_installed_operations as operations
import installed_operations_switch as classroom
from check_seat_update import fingerprint
from autograde.domain import utc_iso
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _read

trial, kit, history = classroom.trial, classroom.kit, classroom.reviewed
STUDENTS = classroom.STUDENTS
TARGET = history.snapshot.Snapshot(
    "3d1ca87cd4bab7af79e563882b7354489ce38dfb",
    "5389cd63cc491a5b2773a1c916b90c2c19ba3113b25bc10a94cc1870939b9c9e", 486,
    "3b43aa59560d9988d792988849eba406474aa143440c1a1aead4c8559600763a")
KST = timezone(timedelta(hours=9))
NOTE = "합성 실습 장비 점검 보충"
MIGRATION = dict(verified=True, from_schema=28, to_schema=29, data_changed=False)


def _media(media):
    from scripts import build_deadlines_update as tool

    # Compare to the *archived* inputs of each generation. The development
    # checkout is not a valid stand-in for either installed source tree.
    assert release.COMMITS == {1: history.PROFILE.revision, 2: TARGET.revision}
    for number, profile in enumerate((history.PROFILE, TARGET), 1):
        _, _, editions = history._candidate(media, profile)
        for edition in ("standard", "google"):
            assert editions[edition]["zip_sha256"] == release.INSTALLERS[edition, number]
    folder = media / tool.FOLDER
    package, _ = tool.pack(folder, check=True)
    updater = folder / tool.NAME
    assert sha256(_read(updater, 2 << 20)).hexdigest() == tool.PIN
    return updater, dict(source_commit=history.REVISION, target_commit=TARGET.revision,
                         updater_sha256=tool.PIN, maintenance_sha256=package)


def _database(app, version, task, attempts, common, personal=None):
    """Check the stopped DB, including the cutoff frozen on each receipt."""
    file = app.root / "data/state.sqlite3"
    trial.update._fingerprint(app.root)  # refuse uncheckpointed writes
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        versions = db.execute("SELECT version FROM platform_schema_migrations ORDER BY version")
        assert [v for v, in versions] == list(range(1, version + 1))
        assert db.execute("SELECT due_at FROM bundle_assignment_releases WHERE assignment_id=?",
                          (task,)).fetchall() == [(utc_iso(common),)]
        rows = db.execute("""SELECT s.student_key,r.submission_id,r.due_at
                             FROM bundle_submission_receipts r JOIN platform_students s ON s.id=r.student_id
                             WHERE r.assignment_id=?""", (task,)).fetchall()
        expected = [(student, row[0], utc_iso(personal if i and student == STUDENTS[0] else common))
                    for student in STUDENTS for i, row in enumerate(attempts[student])]
        assert sorted(rows) == sorted(expected)
        if version == 28:
            assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='bundle_student_deadline_changes'").fetchone()
            return
        changes = db.execute("""SELECT s.student_key,d.assignment_id,d.old_due_at,d.new_due_at,d.reason
                                FROM bundle_student_deadline_changes d JOIN platform_students s
                                ON s.id=d.student_id""").fetchall()
        assert changes == [(STUDENTS[0], task, utc_iso(common), utc_iso(personal), NOTE)]
        return db.execute("SELECT * FROM platform_schema_migrations WHERE version=29").fetchone()


def _backup(app, count):
    backup = app.backup(0, receipts=count)
    proof = app.invoke("rehearse-restore", *backup, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    assert proof["checks"]["submission_receipts"] == count and proof["checks"]["report_revisions"] == 2
    return backup


def _upgrade(app, args):
    expected = trial.update._manifest(args.target, args.operator, installers=release.INSTALLERS)
    assert expected != app.manifest
    old = app.backup(0, receipts=2)
    backup = _backup(app, 2)
    assert old[-1] != backup[-1]
    saved = fingerprint(app.root)
    record = app.root / "installation.json"
    original = record.read_bytes()
    plan = trial.update._invoke(app, args, "upgrade-plan")
    assert plan["status"] == "upgrade-available" and plan["will_change"] is False
    assert plan["edition"] == args.operator and plan["proxy_changed"] is False
    info = plan["compatibility"]
    assert info["source_platform_schema"] == 28 and info["platform_schema"] == 29
    assert info["migration_required"] and info["migration_time"] == "first-start"
    assert info["rollback_supported"] is False
    assert fingerprint(app.root) == saved and record.read_bytes() == original
    trial.update._invoke(app, args, "upgrade", old, stale=True)
    assert fingerprint(app.root) == saved and record.read_bytes() == original
    print("Verified plan and refused outdated backup", flush=True)
    result = trial.update._invoke(app, args, "upgrade", backup)
    assert result["status"] == "upgraded" and result["rollback_supported"] is False
    assert result["migration_rehearsal"] == MIGRATION
    assert result["backup_checks"] == 2 and result["proxy_changed"] is False
    assert result["started"] is result["data_restored"] is result["production_approved"] is False
    assert record.read_bytes() != original and fingerprint(app.root) == saved
    trial.update._use_installed(app, expected)
    assert trial.update._invoke(app, args, "upgrade-plan")["status"] == "up-to-date"
    assert trial.update._invoke(app, args, "recover-upgrade")["status"] == "no-pending-upgrade"
    assert fingerprint(app.root) == saved and sha256(backup[0].read_bytes()).hexdigest() == backup[-1]
    print("Program replaced, DB still at 28", flush=True)
    return dict(status=result["status"], migration_rehearsal=MIGRATION, rollback_supported=False,
                unchanged_files_before_start=len(saved), stale_backup_rejected=True, proxy_changed=False,
                backup_checks=result["backup_checks"], restore_rehearsal=True, no_pending_upgrade=True)


def _extend(demo, teacher, base, task, personal):
    detail = base + "/assignments/" + task
    path = detail + "/student-deadlines"
    assert path.encode() in teacher.request(detail)
    page = teacher.request(path)
    assert all(s.encode() in page for s in STUDENTS) and NOTE.encode() not in page
    fields = dict(csrf=demo["field"](page, "csrf"), student_key=STUDENTS[0], reason=NOTE,
                  confirm="yes", due_at=personal.astimezone(KST).strftime("%Y-%m-%dT%H:%M"))
    assert teacher.request(path, form=fields, expected=(303,)) == path + "#deadline-history"
    assert NOTE.encode() in teacher.request(path)


def _deadlines(demo, app, course, task, pins, common, personal):
    starter = app.source / "src/autograde/workshops/python_bicycle/starter/main.py"
    for student, due in zip(STUDENTS, (personal, common), strict=True):
        seat = trial.ide._connect(demo, {"main.py": starter.read_bytes()}, app.web, app.api,
                                  course, student, pins[student], task)
        try:
            detail = seat.portal.request(f"/student/api/course/{course}/assignments/{task}")["result"]
            choices = seat.client.request("/v1/assignments")
            for rows in (detail["overview"]["assignments"], choices["assignments"]):
                item, = [row for row in rows if row["assignment_id"] == task]
                assert item["due_at"] == utc_iso(due)
            assert NOTE not in json.dumps([detail, choices], ensure_ascii=False)
        finally:
            trial.ide._logout(seat)


def _classroom(app, args):
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.install()
    app.accounts(owner, faculty)
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    common = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(days=1)
    personal = common + timedelta(minutes=45)
    with app.serving():
        teacher, base, course, seed = trial._owner_enrollment(app, demo, owner, faculty)
        mfa = SimpleNamespace(owner=owner, seed=seed, counter=int(time.time()) // 30, course=course)
        pins = {s: kit.enroll_one(demo, teacher, course, s) for s in STUDENTS}
        task = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, args.image),
                               due_at=common.isoformat())
        trial.seat_publications.publish(app, demo, teacher, base, course, task, STUDENTS)
        prior = trial.grades.original(app, demo, teacher, course, pins)
        context = demo, app, course, task, pins, attempts
        classroom._submissions(*context, bundles)
        first = STUDENTS[0]
        student = demo, app, course, task, first, pins[first]
        trial.records.create(*student, attempts[first][0][0])
        draft = trial.grades.stage(app, demo, teacher, course, pins, prior)
        stale, _ = trial.ide._login(demo, app.web, first, pins[first])
    expected = trial._private_snapshot(app.root, draft)
    _database(app, 28, task, attempts, common)
    app.log["upgrade"] = _upgrade(app, args)
    _database(app, 28, task, attempts, common)
    assert trial._private_snapshot(app.root, draft) == expected
    if args.operator == "google":
        app.log["google_connection"] = trial.installed_google_connection.exercise(app)
    with app.serving():
        assert stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
        admin, _ = trial._teacher(demo, mfa, app.web)
        teacher, _ = kit._login(demo, app.web, "faculty", faculty)
        trial.readiness._check(app, demo, admin, teacher, base)
        operations._history(app, admin, teacher, 1)
        assert trial.grades._views(app, demo, course, pins, 2) == draft[1]
        trial.grades._review(demo, teacher, draft[0], restoring=True)
        classroom._assignment(teacher, base, task)
        _extend(demo, teacher, base, task, personal)
        classroom._submissions(*context, bundles)
        classroom._assignment(teacher, base, task)
        trial.update.verify_exports(teacher, course, task, attempts)
        print("Migrated, extended one student and graded resubmissions", flush=True)
    assert trial._private_snapshot(app.root, draft) == expected
    migrated = _database(app, 29, task, attempts, common, personal)
    _backup(app, 4)
    with app.serving():
        teacher, _ = kit._login(demo, app.web, "faculty", faculty)
        assert NOTE.encode() in teacher.request(base + "/assignments/" + task + "/student-deadlines")
        _deadlines(demo, app, course, task, pins, common, personal)
        classroom._submissions(*context)
        trial.grades.publish(app, demo, teacher, course, pins, draft)
        trial.records._records(*student)
        trial.update.verify_exports(teacher, course, task, attempts)
    assert _database(app, 29, task, attempts, common, personal) == migrated
    _backup(app, 4)
    assert not app.invoke("status")["running"]
    app.log.update(backup_receipts=4, stopped=True, latest=[60, 100], previous_best=[100, 60],
                   report_score_after_resubmission=100, submitted=2, reports_saved=1,
                   other_downloads_denied=True, previous_student_cookies_rejected=True,
                   draft_preserved_and_published=True, checked_exports=["latest", "best"],
                   deadline_grants=1, deadline_students_checked=2, deadline_receipts_checked=4,
                   deadline_private_reason=True, restart_schema=29, restart_preserved_migration=True,
                   restore_rehearsed_after_restart=True)


def _historical_desk(media):
    """Check the old desk against its own deployment policy, without changing the checkout."""
    from io import BytesIO
    from tempfile import TemporaryDirectory
    from scripts.portal_installer.prepare import verified_server
    from scripts.portal_update import operations_history_release as previous

    # build_portal_inspect reads deploy.py as text and verifies all original
    # input pins itself. Run its trusted builder in an isolated, temporary tree.
    # Only the archived deployment input differs, and it is never imported.
    kit = media / f"Autograde-Portal-Review-{history.REVISION[:12]}/candidate/portal"
    archive = _read(kit / "Autograde-Portal-standard.zip", 34 << 20)
    assert sha256(archive).hexdigest() == release.INSTALLERS["standard", 1]
    deploy = verified_server(BytesIO(archive), "standard", previous.ARCHIVES["standard"])[
        "source/scripts/deploy/deploy.py"]
    assert sha256(deploy).hexdigest() == "544214552d9d3ee8c468730e228215f75a46df3393f9fdcb8440668c0f6d8074"
    with TemporaryDirectory(prefix="ag-policy-") as work:
        tree = Path(work).resolve()
        for name in ("scripts/build_portal_inspect.py", "scripts/deploy/deploy.py",
                     "scripts/deploy/deployment_config.py", "scripts/deploy/installation_profile.py",
                     "scripts/check_gradebook_site.py", "scripts/portal_installer/install_diagnosis.py",
                     "scripts/portal_installer/portal_failure.py", "scripts/portal_installer/portal_inspect.py",
                     "docs/operations/portal-install-help.md"):
            target = tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(deploy if name == "scripts/deploy/deploy.py" else _read(ROOT / name, 256 << 10))
        inspector = tree / "scripts/build_portal_inspect.py"
        assert sha256(inspector.read_bytes()).hexdigest() == (
            "3fd34281af4ba77aade68fed45c3d1c5fc31b13e9aeccdb1eea9f5b9537e49b3")
        # Separate process keeps module loading independent of import order.
        import subprocess
        check = """import sys
from pathlib import Path
sys.path[:0] = sys.argv[1:4]
from scripts import build_portal_inspect
assert build_portal_inspect.ROOT == Path(sys.argv[1])
from check_history_release import check
result = check(Path(sys.argv[4]))
assert result['passed'] and result['media_checked'] and not result['current_checked']
assert result['release'] == '3405e7cc80d5' and result['live_installations'] == 0
print(result['desk_sha256'])
"""
        value = subprocess.check_output([sys.executable, "-ISB", "-c", check, tree, ROOT, HERE, media],
                                        text=True, timeout=120).strip()
        assert value == "3bc4da7be1553831a0ef920849d322ea86767a3716020b1ac2d75465229202f1"
    return value


def _records(media, proof):
    """Verify the two real Mac runs independently from today's source or an operator's DB."""
    root = ROOT / "docs/testing/assets/grade209"
    hashes = {
        "standard": "68c0b075a1d5edea56acd26944a68614665085dd5c9e7f1b63823dd53eef77f0",
        "google": "a1867050a8c82be096a575887426f95472ad45c1fb997ed0ca5a27f129a6da97",
        "tests": "fc15aaca0b5af7df2b1c150a454aeec3ca6ca31832b6cbaf51077a491dce0beb",
    }

    def receipt(name):
        raw = _read(root / (name + ".json"), 65536)
        assert sha256(raw).hexdigest() == hashes[name]
        row = json.loads(raw)
        assert row["passed"] and not row["production_approved"] and row["updater_sha256"] == proof["updater_sha256"]
        return row

    tests = receipt("tests")
    assert tests["tests"] == 191 and tests["skipped"] == 0 and tests["scratch_removed"]
    for edition in ("standard", "google"):
        row = receipt(edition)
        assert row.items() >= proof.items() and row["operator_zip"] == edition
        assert row["archive_sha256"] == release.INSTALLERS[edition, 1]
        assert row["target_sha256"] == release.INSTALLERS[edition, 2]
        assert row["platform"] == "macos" and row["stopped"] and row["local_https"] and row["synthetic"]
        assert row["google_available"] is (edition == "google")
        if edition == "google":
            assert row["google_connection"]["synthetic_provider"] and all(row["google_connection"].values())
        assert len(row["routes"]) == 3
        for routes in row["routes"]:
            assert set(routes) == {"https", "internal"}
            assert all(len(section) == 8 and all(section.values()) for section in routes.values())
        change = row["upgrade"]
        assert change["migration_rehearsal"] == MIGRATION and change["status"] == "upgraded"
        assert change["backup_checks"] == 2 and change["stale_backup_rejected"] and change["restore_rehearsal"]
        assert not change["rollback_supported"] and not change["proxy_changed"] and change["no_pending_upgrade"]
        assert row["restart_schema"] == 29 and row["restart_preserved_migration"] and row["restore_rehearsed_after_restart"]
        assert row["deadline_receipts_checked"] == row["backup_receipts"] == 4
        assert row["deadline_grants"] == 1 and row["deadline_students_checked"] == 2 and row["deadline_private_reason"]
        assert row["previous_best"] == [100, 60] and row["latest"] == [60, 100]
        assert row["draft_preserved_and_published"] and row["report_score_after_resubmission"] == 100
        assert row["previous_student_cookies_rejected"] and row["other_downloads_denied"]
    return dict(records_verified=True, tests=tests["tests"], previous_desk_sha256=_historical_desk(media),
                reviewed_editions=["standard", "google"], production_approved=False)


def run(args):
    updater, proof = _media(args.media)
    if args.check or args.verify:
        if args.verify:
            proof.update(_records(args.media, proof))
        print(json.dumps(dict(proof, media_verified=True, installed_now=False), sort_keys=True))
        return
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or dest.is_relative_to(args.offline.resolve())):
        raise ValueError("Use a new private Mac test directory")
    args.image = trial.IMAGE
    trial.RunnerImageAvailabilityChecker().check(trial.normalize_runner_image(args.image))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        # Run the verified updater from the private tree. The two installers
        # have identical basenames, but distinct digest and manifest pins.
        args.updater = stage / updater.name
        payload = _read(updater, 2 << 20)
        assert sha256(payload).hexdigest() == proof["updater_sha256"]
        args.updater.write_bytes(payload)
        name = f"Autograde-Portal-{args.operator}.zip"
        args.archive, args.target = [
            args.media / ("Autograde-Portal-Review-" + release.COMMITS[i][:12]) / "candidate/portal" / name
            for i in (1, 2)]
        args.sha256 = release.INSTALLERS[args.operator, 1]
        app = kit.Installation(stage, args, log)
        assert log["source_commit"] == proof["source_commit"]
        assert log["google_available"] is (args.operator == "google")
        log.update(proof, target_sha256=release.INSTALLERS[args.operator, 2])
        _classroom(app, args)
        assert _media(args.media) == (updater, proof)
        log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                   bytes=trial._size(stage))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert trial._size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified", args.operator, "28 → 29 with restart", flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Also check saved migration and prior handoff records")
    mode.add_argument("--check", action="store_true", help="Verify both archived pairs and the update kit only")
    cli.add_argument("--operator", choices=("standard", "google"))
    cli.add_argument("--offline", type=_cli_path)
    cli.add_argument("--output", type=_cli_path)
    args = cli.parse_args()
    live = (args.operator, args.offline, args.output)
    readonly = args.check or args.verify
    if (readonly and any(live)) or (not readonly and not all(live)):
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
