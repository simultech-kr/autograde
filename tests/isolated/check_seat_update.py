"""Replace only the application on a private Mac fixture. Check both directions under HTTPS."""
import argparse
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_progress_upgrade as update
import check_rubric_installation as kit
from check_installed_shared_seat import IMAGE, STUDENTS
from check_mac_pair import _size
import institution_capacity as ide
import seat_publications
import seat_transfer_records
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.build_seat_update import package, seat_release
from scripts.qa_files import _cli_path, _read


def fingerprint(root):
    # No private values or file names leave the fixture. Compare reports,
    # gradebook, materials, all databases, secrets and operator proxy config.
    files = update._fingerprint(root)
    for folder in ("config", "data"):
        for path in (root / folder).rglob("*"):
            assert not path.is_symlink()
            if path.is_file() and not path.name.endswith("-shm"):
                files[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).digest()
    return files


def transition(app, args, expected, *, rollback=False):
    op = "rollback" if rollback else "upgrade"
    count = 4 if rollback else 2
    print(op, "backup", flush=True)
    old = app.backup(0, receipts=count)
    backup = app.backup(0, receipts=count)
    assert old[-1] != backup[-1]
    assert app.invoke("rehearse-restore", *backup, "--compare-data-root", app.root / "data",
                      ops=True)["checks"]["submission_receipts"] == count
    saved = fingerprint(app.root)
    record = app.root / "installation.json"
    original = record.read_bytes()
    plan = update._invoke(app, args, op + "-plan")
    print(op, plan["status"], flush=True)
    assert plan["status"] == op + "-available" and not plan["will_change"]
    assert plan["proxy_changed"] is False and plan["edition"] == args.operator
    assert plan["compatibility"]["migration_required"] is False
    assert fingerprint(app.root) == saved and record.read_bytes() == original
    update._invoke(app, args, op, old, stale=True)
    assert fingerprint(app.root) == saved and record.read_bytes() == original
    print(op, "stale backup rejected", flush=True)
    result = update._invoke(app, args, op, backup)
    assert result["status"] == ("rolled-back" if rollback else "upgraded")
    assert not result["data_restored"] and not result["proxy_changed"] and not result["started"]
    assert result["backup_checks"] == 2 and result["production_approved"] is False
    kept = result["preservation"]
    assert kept["submission_receipts"] == count and kept["material_objects"] == 0
    assert kept["individual_material_files"] == 2 and kept["exam_paper_files"] == 0
    assert kept["report_templates"] == 1 and kept["report_revisions"] == 2
    assert record.read_bytes() != original and fingerprint(app.root) == saved
    update._use_installed(app, expected)
    if not rollback:
        for verb in ("upgrade-plan", "upgrade"):
            assert update._invoke(app, args, verb)["status"] == "up-to-date"
    assert update._invoke(app, args, "recover-upgrade")["status"] == "no-pending-upgrade"
    assert fingerprint(app.root) == saved and sha256(backup[0].read_bytes()).hexdigest() == backup[-1]
    renewed = app.backup(0, receipts=count)
    assert renewed[-1] != backup[-1]
    proof = app.invoke("rehearse-restore", *renewed, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    assert proof["checks"]["report_revisions"] == 2 and proof["checks"]["submission_receipts"] == count
    print(result["status"], "data, config and installed files checked", flush=True)
    return dict(status=result["status"], before=result["inspected_version"], after=result["installed_version"],
                unchanged_files=len(saved), proxy_changed=False, backup_checks=result["backup_checks"],
                preservation=kept, stale_backup_rejected=True, restore_rehearsal=True,
                fresh_backup_rehearsed_before_restart=True, stopped=True)


def exercise(app, args):
    expected = update._manifest(args.target, args.operator, installers=seat_release.INSTALLERS)
    original = app.manifest
    assert original != expected and app.log["source_commit"] == seat_release.COMMITS[1]
    demo = runpy.run_path(str(kit.ROOT / "scripts/demo_python_class.py"))
    owner, faculty = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, faculty)
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    samples = [(work / "instructor" / f).read_bytes() for f in ("solution.py", "partial.py")]
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    student = STUDENTS[0]

    def submit(index, key):
        seat = ide._connect(demo, starter, app.web, app.api, course, key, pins[key], assignment)
        prior = attempts[key][0] if attempts[key] else None
        source = samples[index]
        sid, result = demo["submit"](seat.client, assignment, bundles, source)
        score, digest = (100, 60)[index], result["source_sha256"]
        ide._verify(seat, course, assignment, sid, digest, score, prior, result, key)
        attempts[key].append((sid, score, digest, source))
        ide._logout(seat)

    def verify_records():
        seat_transfer_records.verify(demo, app, course, assignment, student, pins[student], state)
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

    def exports():
        teacher, _ = kit._login(demo, app.web, "faculty", faculty)
        update.verify_exports(teacher, course, assignment, attempts)

    with app.serving():
        teacher, base, course = update._course(app, demo, owner, faculty)
        pins = {s: kit.enroll_one(demo, teacher, course, s) for s in STUDENTS}
        assignment = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, IMAGE))
        trial = SimpleNamespace(course=course, assignment=assignment)
        seat_publications.publish(app, demo, teacher, base, course, assignment, STUDENTS)
        for i, key in enumerate(STUDENTS):
            submit(i, key)
        print("original submissions and publications", flush=True)
        state = seat_transfer_records.create(demo, app, course, assignment, student, pins[student],
                                             attempts[student][0][0])
        verify_records()
        print("original grades, consent, source links, report and PDF", flush=True)
        preview = update._invoke(app, args, "upgrade-plan")
        assert preview["status"] == "upgrade-available" and not preview["will_change"]
        assert app.invoke("status")["running"] is True
        old_login, _ = ide._login(demo, app.web, student, pins[student])
    app.log["upgrade"] = transition(app, args, expected)
    with app.serving():
        assert old_login.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
        verify_records()
        for i, key in enumerate(STUDENTS):
            submit(1-i, key)
        verify_records()
        exports()
        print("resubmitted, checked latest/best and own downloads", flush=True)
        new_login, _ = ide._login(demo, app.web, student, pins[student])
    app.log["rollback"] = transition(app, args, original, rollback=True)
    with app.serving():
        assert new_login.request("/student/api/bootstrap")["result"]["authenticated"] is False
        verify_records()
        exports()
        print("rollback preserved new and prior attempts", flush=True)
    final = app.backup(0, receipts=4)
    app.invoke("rehearse-restore", *final, "--compare-data-root", app.root / "data", ops=True)
    assert app.invoke("status")["running"] is False
    kit.check_ports()
    app.log.update(checked_views=4, current=[60, 100], previous_best=[100, 60], own_source_downloads=12,
                   denied_peer_downloads=8, consent_withdrawal=True, report_revisions=2,
                   original_evidence=True, private_column_hidden=True, distinct_material=True,
                   checked_exports=["latest", "best"], final_backup_receipts=4, stopped=True,
                   online_preview=True, previous_student_cookies_rejected=True)


def run(args):
    args.image = IMAGE
    args.archive, args.target = [args.media / ("Autograde-Portal-Review-" + seat_release.COMMITS[n][:12])
                                 / "candidate/portal" / ("Autograde-Portal-" + args.operator + ".zip")
                                 for n in (1, 2)]
    args.sha256 = seat_release.INSTALLERS[args.operator, 1]
    expected = package()

    def check_media():
        assert _read(args.updater, 1 << 20) == expected
        for i, path in enumerate((args.archive, args.target), 1):
            assert sha256(_read(path, 34 << 20)).hexdigest() == seat_release.INSTALLERS[args.operator, i]

    check_media()
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (folder, log):
        app = kit.Installation(folder, args, log)
        exercise(app, args)
        check_media()
        log.update(passed=True, synthetic=True, production_approved=False, local_https=True,
                   target_sha256=seat_release.INSTALLERS[args.operator, 2],
                   updater_sha256=sha256(expected).hexdigest(), bytes=_size(folder))
    summary = json.loads(_read(args.output / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(folder)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert _size(folder) == 0 and len(list(folder.rglob("*"))) == 3
    print("verified and cleaned up", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("updater", "media", "offline", "output"):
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
