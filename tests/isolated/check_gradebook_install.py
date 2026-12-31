"""Check anonymized gradebook results on a fresh Mac recovery or an in-place portal update."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import sqlite3
import subprocess
import sys
import traceback
from contextlib import closing
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_first_class_install as setup
import check_gradebook_release as release
import check_progress_upgrade as update
import check_rubric_installation as kit
from check_installed_shared_seat import IMAGE, STUDENTS
from check_mac_pair import _size
from check_seat_update import fingerprint, transition
import connection_update_ide as device
import installed_gradebook as grades
import installed_google_connection
import institution_capacity as ide
import seat_publications
import seat_transfer_records as records
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.qa_files import _cli_path, _read


def _private_snapshot(root, draft):
    """Compare all grade rows including non-public drafts in the stopped installation."""
    database = root / "data/state.sqlite3"
    _readable = update._fingerprint(root)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.row_factory = sqlite3.Row
        result = {}
        for table in ("course_gradebooks", "course_gradebook_state", "course_gradebook_rows"):
            rows = [dict(r) for r in db.execute("SELECT * FROM " + table + " ORDER BY rowid")]
            assert rows
            result[table] = rows
        active, = result["course_gradebook_state"]
        assert active["publication_id"] == draft[1][0] and active["version"] == 2
        pending, = [r for r in result["course_gradebooks"] if r["status"] == "draft"]
        assert pending["draft_id"] == draft[0].rsplit("/", 1)[1] and pending["base_revision"] < 0
        assert len(result["course_gradebook_rows"]) == 6
    assert update._fingerprint(root) == _readable
    return sha256(json.dumps(result, sort_keys=True).encode()).digest()


def _replacement(app, draft):
    """Retain the previous synthetic root until both copies and the live views agree."""
    original = _private_snapshot(app.root, draft)
    backup = app.backup(0, receipts=2)
    old = app.stage / "previous"
    app.root.rename(old)
    app.install()
    compare = ["--compare-data-root", old / "data"]
    proof = app.invoke("rehearse-restore", *backup, *compare, ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    assert proof["checks"]["submission_receipts"] == 2 and proof["checks"]["report_revisions"] == 2
    restored = app.invoke("restore", "--archive", *backup, *compare)
    assert restored["started"] is False
    assert _private_snapshot(old, draft) == _private_snapshot(app.root, draft) == original
    assert sha256(backup[0].read_bytes()).hexdigest() == backup[-1]
    app.log.update(replacement_restore=True, full_gradebook_compared=True)
    print("Fresh replacement restored the two publications and pending draft", flush=True)


def _refuse_rollback(app, args, draft):
    """Check both entry points with a valid backup and a pending restored draft."""
    backup = app.backup(0, receipts=4)
    signature = _private_snapshot(app.root, draft)
    saved = fingerprint(app.root)
    metadata = (app.root / "installation.json").read_bytes()
    rejected = []
    for operation in ("rollback-plan", "rollback"):
        cmd = [sys.executable, "-ISB", args.updater, "--root", app.root, "--installer", args.target, operation]
        if operation == "rollback":
            cmd.extend(["--backup", backup[0], "--backup-sha256", backup[-1]])
        proc = subprocess.run(cmd, env=app.env, cwd=app.stage, capture_output=True, timeout=240)
        assert proc.returncode == 1 and not proc.stdout
        row = json.loads(proc.stderr)
        assert row["ok"] is False and row["code"] == "UPD-GRADEBOOK-DRAFT" and row["operation"] == operation
        assert fingerprint(app.root) == saved and (app.root / "installation.json").read_bytes() == metadata
        assert _private_snapshot(app.root, draft) == signature
        rejected.append(operation)
    app.log["pending_draft_refusals"] = rejected
    print("Pending restore blocked rollback plan and rollback without changing data", flush=True)


def classroom(app, args):
    migrate = args.mode == "upgrade"
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, faculty = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    setup.verify_status(app, "create")
    setup.premature_start(app)
    app.accounts(owner, faculty)
    setup.verify_status(app, "ready")
    if args.operator == "google" and not migrate:
        app.log["google_connection"] = installed_google_connection.exercise(app)
    workshop = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (workshop / "starter/main.py").read_bytes()}
    samples = [(workshop / "instructor" / f).read_bytes() for f in ("solution.py", "partial.py")]
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    first = STUDENTS[0]

    def teacher():
        return kit._login(demo, app.web, "faculty", faculty)[0]

    def submit(second=False):
        for i, key in enumerate(STUDENTS):
            seat = ide._connect(demo, starter, app.web, app.api, course, key, pins[key], assignment)
            index = 1 - i if second else i
            source = samples[index]
            sid, result = demo["submit"](seat.client, assignment, bundles, source)
            score, digest = (100, 60)[index], result["source_sha256"]
            prior = attempts[key][0] if second else None
            ide._verify(seat, course, assignment, sid, digest, score, prior, result, key)
            attempts[key].append((sid, score, digest, source))
            ide._logout(seat)

    def check_scores():
        for i, key in enumerate(STUDENTS):
            client, csrf = ide._login(demo, app.web, key, pins[key])
            scope = f"/student/api/course/{course}/assignments/{assignment}"
            seat = update.WebSeat(client, csrf, scope, "", "")
            rows = attempts[key]
            update._result(trial, seat, key, i, rows[-1], rows[0] if len(rows) == 2 else None)
            for row in rows:
                update._download(seat, trial, row)
            update._download(seat, trial, attempts[STUDENTS[1-i]][0], denied=True)
            ide._logout_portal(seat)

    with app.serving():
        setup.verify_status(app, "service-active")
        instructor, base, course = update._course(app, demo, owner, faculty)
        pins = {s: kit.enroll_one(demo, instructor, course, s) for s in STUDENTS}
        assignment = demo["publish"](instructor, base, course, kit._assignment_admin(app.root, IMAGE))
        trial = SimpleNamespace(course=course, assignment=assignment)
        seat_publications.publish(app, demo, instructor, base, course, assignment, STUDENTS)
        prior = grades.original(app, demo, instructor, course, pins)
        submit()
        context = demo, app, course, assignment, first, pins[first]
        original = records.create(*context, attempts[first][0][0])
        check_scores()
        if not migrate:
            draft = grades.stage(app, demo, teacher(), course, pins, prior)
        else:
            plan = update._invoke(app, args, "upgrade-plan")
            assert plan["status"] == "upgrade-available" and not plan["will_change"]
        stale, _ = ide._login(demo, app.web, first, pins[first])
    if migrate:
        from scripts.portal_update import gradebook_release
        earlier = app.manifest
        target = update._manifest(args.target, args.operator, installers=gradebook_release.INSTALLERS)
        assert earlier != target
        app.log["upgrade"] = transition(app, args, target)
        if args.operator == "google":
            app.log["google_connection"] = installed_google_connection.exercise(app)
        with app.serving():
            assert stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
            records.verify(*context, original)
            submit(True)
            check_scores()
            draft = grades.stage(app, demo, teacher(), course, pins, prior)
        _refuse_rollback(app, args, draft)
    else:
        _replacement(app, draft)

    with app.serving():
        if not migrate:
            assert stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
        restored = grades.publish(app, demo, teacher(), course, pins, draft)
        if not migrate:
            submit(True)
        check_scores()
        update.verify_exports(teacher(), course, assignment, attempts)
        # v3 has a new public ID and timestamp. Re-read the existing report and
        # withdrawal history without replaying first-time consent or report writes.
        current = records._records(*context)
        assert current != original
        disconnected = device.revoke(app, demo, course, assignment, first, pins[first], attempts[first][-1][0])
        session, _ = ide._login(demo, app.web, first, pins[first])
    if migrate:
        app.log["rollback"] = transition(app, args, earlier, rollback=True)
    with app.serving():
        if migrate:
            assert session.request("/student/api/bootstrap")["result"]["authenticated"] is False
        device.verify_rollback(app, demo, disconnected)
        delivery = grades.rollback(app, demo, teacher(), course, pins, restored)
        if not migrate:
            delivery["unchanged_after_restart"] = delivery.pop("unchanged_after_rollback")
        records.verify(*context, current)
        check_scores()
        update.verify_exports(teacher(), course, assignment, attempts)
    final = app.backup(0, receipts=4)
    proof = app.invoke("rehearse-restore", *final, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and proof["checks"]["submission_receipts"] == 4
    assert proof["checks"]["report_revisions"] == 2
    assert not app.invoke("status")["running"]
    kit.check_ports()
    app.log.update(gradebook_recovery=delivery, current=[60, 100], previous_best=[100, 60],
                   previous_student_cookies_rejected=True, final_backup_receipts=4, stopped=True,
                   ide_revocation_preserved=True, original_report_link=True, checked_exports=["latest", "best"])


def run(args):
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(args.output))
            or args.output.parent.resolve(strict=True) != args.output.parent or os.path.lexists(args.output)
            or args.output.parent.stat().st_uid != os.getuid() or args.output.parent.stat().st_mode & 0o077
            or args.output.is_relative_to(args.offline.resolve())):
        raise ValueError("새 전용 모의 수업 경로가 필요합니다.")
    checked = release.check(args.media)
    record = checked["editions"][args.operator]
    new = release.location(args.media) / "portal" / ("Autograde-Portal-" + args.operator + ".zip")
    args.archive, args.sha256, args.image = new, record["installer_sha256"], IMAGE
    if args.mode == "upgrade":
        from scripts import build_gradebook_update as tool
        from scripts.portal_update import gradebook_release
        assert gradebook_release.COMMITS == {1: checked["previous"], 2: checked["source_commit"]}
        args.target = new
        args.archive = release.location(args.media, release.snapshot.REVIEW) / "portal" / new.name
        args.sha256 = gradebook_release.INSTALLERS[args.operator, 1]
        args.updater = args.media / tool.FOLDER / tool.NAME
        tool.build(args.updater.parent, check=True)
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
        app = kit.Installation(work, args, log)
        assert log["source_commit"] == checked["previous" if args.mode == "upgrade" else "source_commit"]
        assert log["google_available"] is (args.operator == "google")
        classroom(app, args)
        if args.mode == "upgrade":
            tool.build(args.updater.parent, check=True)
            log["updater_sha256"] = tool.PIN
        assert release.check(args.media) == checked
        log.update(passed=True, synthetic=True, production_approved=False, local_https=True, mode=args.mode,
                   target_sha256=record["installer_sha256"], candidate_sha256=release.PROFILE.candidate,
                   bytes=_size(work))
    data = json.loads(_read(args.output / "summary.json", 65536))
    if data["scratch_removed"]:
        assert data == dict(log, scratch_removed=True) and not os.path.lexists(work)
    else:
        assert data["retained_empty_directories"] in (4, 7) and _size(work) == 0
        assert all(p.is_dir() and not p.is_symlink() for p in work.rglob("*"))
    print("Verified", args.mode, args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "offline"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--mode", choices=("replace", "upgrade"), required=True)
    cli.add_argument("--operator", choices=release.EDITIONS, required=True)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Apple Silicon 개발 Mac에서 일반 계정으로 Python 3.12 -IB를 사용하세요.")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
