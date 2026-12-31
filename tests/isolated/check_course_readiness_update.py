"""Upgrade and revert a real two-student course with a private restoration draft."""
from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace
import json
import os
import platform
import re
import runpy
import secrets
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_course_readiness_install as readiness
from check_gradebook_install import _private_snapshot
from check_installed_shared_seat import IMAGE, STUDENTS
from check_mac_pair import _size
import check_progress_upgrade as update
import check_rubric_installation as kit
from check_seat_update import transition
import connection_update_ide as device
import installed_google_connection
import installed_gradebook as grades
import institution_capacity as ide
from recovered_python_class import _teacher
from relocation_class import _owner_enrollment
import seat_publications
import seat_transfer_records as records
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts import build_readiness_update as tool
from scripts.qa_files import _cli_path, _read


def verify_pair(media):
    target, proof = readiness.checked(media)
    release = tool.release
    assert release.COMMITS == {1: readiness.baseline.release.PROFILE.revision, 2: readiness.REVISION}
    archive, _ = tool.pack(media / tool.FOLDER, check=True)
    assert all(row["zip_sha256"] == release.INSTALLERS[name, 2] for name, row in proof["editions"].items())
    return target, archive


def exercise(app, args):
    old = app.manifest
    new = update._manifest(args.target, args.operator, installers=tool.release.INSTALLERS)
    assert old != new
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.install()
    app.accounts(owner, faculty)
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    samples = [(work / "instructor" / name).read_bytes() for name in ("solution.py", "partial.py")]
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    first = STUDENTS[0]

    def teacher():
        return kit._login(demo, app.web, "faculty", faculty)[0]

    def submit():
        for i, key in enumerate(STUDENTS):
            seat = ide._connect(demo, starter, app.web, app.api, course, key, pins[key], assignment)
            rows = attempts[key]
            index = 1 - i if rows else i
            source = samples[index]
            sid, result = demo["submit"](seat.client, assignment, bundles, source)
            score, digest = (100, 60)[index], result["source_sha256"]
            ide._verify(seat, course, assignment, sid, digest, score, rows[0] if rows else None, result, key)
            rows.append((sid, score, digest, source))
            ide._logout(seat)

    def verify_students():
        for index, key in enumerate(STUDENTS):
            client, csrf = ide._login(demo, app.web, key, pins[key])
            scope = f"/student/api/course/{course}/assignments/{assignment}"
            seat = update.WebSeat(client, csrf, scope, "", "")
            rows = attempts[key]
            update._result(trial, seat, key, index, rows[-1], rows[0] if len(rows) == 2 else None)
            for row in rows:
                update._download(seat, trial, row)
            for row in attempts[STUDENTS[1-index]]:
                update._download(seat, trial, row, denied=True)
            if key == first:
                course_url = "/student/api/course/" + course
                token = client.request(course_url)["result"]["csrf"]
                report = client.request(scope + "/report", form={"action": "load", "csrf": token})["result"]
                assert report["blocks"][0]["evidence"]["submission_id"] == rows[0][0]
                assert len(report["history"]) == 2
                history.append(report["head"])
            ide._logout_portal(seat)

    history = []
    with app.serving():
        instructor, base, course, seed = _owner_enrollment(app, demo, owner, faculty)
        mfa = SimpleNamespace(owner=owner, seed=seed, counter=int(time.time()) // 30, course=course)
        pins = {s: kit.enroll_one(demo, instructor, course, s) for s in STUDENTS}
        assignment = demo["publish"](instructor, base, course, kit._assignment_admin(app.root, IMAGE))
        trial = SimpleNamespace(course=course, assignment=assignment)
        seat_publications.publish(app, demo, instructor, base, course, assignment, STUDENTS)
        prior = grades.original(app, demo, instructor, course, pins)
        submit()
        context = demo, app, course, assignment, first, pins[first]
        records.create(*context, attempts[first][0][0])
        verify_students()
        draft = grades.stage(app, demo, instructor, course, pins, prior)
        stale, _ = ide._login(demo, app.web, first, pins[first])
    expected = _private_snapshot(app.root, draft)
    app.log["upgrade"] = transition(app, args, new)
    assert _private_snapshot(app.root, draft) == expected
    if args.operator == "google":
        app.log["google_connection"] = installed_google_connection.exercise(app)
    with app.serving():
        assert stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
        admin, _ = _teacher(demo, mfa, app.web)
        instructor = teacher()
        readiness._check(app, demo, admin, instructor, base)
        assert grades._views(app, demo, course, pins, 2) == draft[1]
        grades._review(demo, instructor, draft[0], restoring=True)
        verify_students()
        submit()
        verify_students()
        update.verify_exports(teacher(), course, assignment, attempts)
        disconnected = device.revoke(app, demo, course, assignment, first, pins[first], attempts[first][-1][0])
        session, _ = ide._login(demo, app.web, first, pins[first])
    assert _private_snapshot(app.root, draft) == expected
    app.log["rollback"] = transition(app, args, old, rollback=True)
    assert _private_snapshot(app.root, draft) == expected
    with app.serving():
        assert session.request("/student/api/bootstrap")["result"]["authenticated"] is False
        device.verify_rollback(app, demo, disconnected)
        verify_students()
        assert len(history) == 4 and len(set(history)) == 1
        # Both releases understand the pending draft. Only an explicit review
        # by the instructor on the reverted installation may publish it.
        restored = grades.publish(app, demo, teacher(), course, pins, draft)
        result = grades.rollback(app, demo, teacher(), course, pins, restored)
        result["republished_after_rollback"] = result.pop("unchanged_after_rollback")
        records._records(*context)
        update.verify_exports(teacher(), course, assignment, attempts)
    final = app.backup(0, receipts=4)
    check = app.invoke("rehearse-restore", *final, "--compare-data-root", app.root / "data", ops=True)
    assert check["offline_checks_passed"] and not check["restored"] and not check["services_started"]
    assert check["checks"]["submission_receipts"] == 4 and check["checks"]["report_revisions"] == 2
    assert not app.invoke("status")["running"]
    kit.check_ports()
    app.log.update(gradebook=result, draft_identical_both_switches=True, previous_student_cookies_rejected=True,
                   latest=[60, 100], previous_best=[100, 60], original_report_link=True, same_report_head=True,
                   checked_exports=["latest", "best"], other_downloads_denied=True, final_backup_receipts=4,
                   ide_revocation_preserved=True, stopped=True)


def run(args):
    dest = args.output
    if (not re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
            or dest.parent.resolve(strict=True) != dest.parent or os.path.lexists(dest)
            or dest.parent.stat().st_uid != os.getuid() or dest.parent.stat().st_mode & 0o077
            or dest.is_relative_to(args.offline.resolve())):
        raise ValueError("새 전용 모의 수업 경로가 필요합니다.")
    target, archive = verify_pair(args.media)
    name = "Autograde-Portal-" + args.operator + ".zip"
    args.archive = readiness.baseline.release.location(args.media) / "portal" / name
    args.target = target / "portal" / name
    args.updater = args.media / tool.FOLDER / tool.NAME
    args.sha256 = tool.release.INSTALLERS[args.operator, 1]
    args.image = IMAGE
    RunnerImageAvailabilityChecker().check(normalize_runner_image(IMAGE))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        app = kit.Installation(stage, args, log)
        assert log["source_commit"] == tool.release.COMMITS[1]
        assert log["google_available"] is (args.operator == "google")
        exercise(app, args)
        assert verify_pair(args.media) == (target, archive)
        log.update(passed=True, synthetic=True, production_approved=False, local_https=True,
                   target_commit=readiness.REVISION, target_sha256=tool.release.INSTALLERS[args.operator, 2],
                   updater_sha256=tool.PIN, maintenance_sha256=archive, bytes=_size(stage))
    summary = json.loads(_read(dest / "summary.json", 65536))
    if summary["scratch_removed"]:
        assert summary == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert summary == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified upgrade and rollback", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "offline"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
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
