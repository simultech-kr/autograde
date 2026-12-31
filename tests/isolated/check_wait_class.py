"""Check the reviewed portal's 40-seat course, deadline, results and complete same-host restore."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
import secrets
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT), str(ROOT / "src")]

import check_history_class as course
import check_operations_live as live
import classroom_wave as wave
from check_fast_classroom_upgrade import local_docker, verify_grader, grader_for
from check_interruptions_update import IMAGE, material
from test_python_institution_install import _installed_workers
from scripts.qa_files import _read, _cli_path

kit, ops, ide, web = course.kit, course.ops, course.ide, course.web


def _publish(demo):
    def timed(teacher, base, key, admin):
        due = datetime.now(timezone.utc) + timedelta(seconds=100)
        return demo["publish"](teacher, base, key, admin, due_at=due.isoformat())
    return dict(demo, publish=timed)


def _report_access(demo, teacher, base, task, pins, seats, common):
    """Only the two report authors can continue to edit after the common deadline."""
    time.sleep(max(0, (common - datetime.now(timezone.utc)).total_seconds() + 0.2))
    assert datetime.now(timezone.utc) > common
    path = base + "/assignments/" + task.assignment + "/student-deadlines"
    extension = datetime.now(timezone(timedelta(hours=9))) + timedelta(minutes=15)
    for index in (1, 20):
        key = list(pins)[index]
        form = dict(csrf=demo["field"](teacher.request(path), "csrf"), student_key=key,
                    reason="합성 수업 보고서 작성 연장", confirm="yes", due_at=extension.strftime("%Y-%m-%dT%H:%M"))
        assert teacher.request(path, form=form, expected=(303,)) == path + "#deadline-history"
    endpoint = "/student/api/course/" + task.course + "/assignments/" + task.assignment
    for index in (0, 1, 20, 21):
        portal = seats[index].portal
        record = portal.request(endpoint)["result"]
        report = ops.progress._report(portal, record["csrf"], endpoint + "/report", "load")
        assert report["student_key"] == list(pins)[index] and report["editable"] is (index in (1, 20))


def _workers(app, count):
    """Change only the private input profile before installation. Never edit an installed CSV."""
    assert count in (2, 4) and not os.path.lexists(app.root) and app.profile == app.stage / "test.json"
    settings = json.loads(_read(app.profile, 1 << 16))
    assert settings["worker_count"] == app.log["worker_count"] == 2
    if count == 4:
        path = app.source / "config/deployment/institution-macos.example.json"
        defaults = json.loads(_read(path, 1 << 16))
        assert defaults["worker_count"] == count
        settings["worker_count"] = count
        app.profile.write_text(json.dumps(settings))
        app.log["worker_count"] = count


def _live_workers(app):
    count = _installed_workers(app.root, app.web, app.api, app.log["worker_count"])
    if count == 4:
        rows = []
        with (app.root / "logs/portal.log").open(encoding="utf-8") as log:
            for line in log:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (isinstance(row, dict) and row.get("ok") is True and row.get("grading") == "docker"
                        and row.get("web") == app.web.public_base_url and row.get("api") == app.api.public_base_url):
                    rows.append(row["grading_limit"])
        assert rows == [count] and type(rows[0]) is int
        app.log["grading_limit"] = rows[0]
    return count


def exercise(app, demo, *, downloads=None):
    app.install()
    course.classroom._guard(app)
    if app.log["google_available"]:
        app.log["google_connection"] = ops.installed_google_connection.exercise(app)
    owner, password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, password)
    with app.serving():
        workers = _live_workers(app)
        section = ops.lesson._section(app, demo, owner, password)
        manager, teacher, base, key = section
        kit._check_results_settings(manager, base, key, demo["field"])
        ops.lesson._check(app, demo, manager, teacher, base)
        ops._history(app, manager, teacher, 1)
        admin, task, pins, seats, users = course._sessions(app, _publish(demo), teacher, base, key)
        roster = {k: [] for k in pins}
        detail = base + "/assignments/" + task.assignment
        practice = teacher.request(detail + "/downloads/practice.zip")
        if downloads:
            seats = list(seats)
            app.log["attachment_check"] = downloads(app, demo, task, pins, seats, practice, manager, teacher)
        app.log["practice_seconds"] = wave.practice([s for s in seats if isinstance(s, web.WebSeat)], practice)
        reports = course.history_class_reports.Reports(demo, teacher, base, task, roster, seats)
        print("Forty students connected, web and IDE starter files verified", flush=True)
        args = admin, task, seats, roster, wave.attempts(app)
        deadline = wave.load._deadline(admin, key, task.assignment, final=False)
        app.log["first"] = wave.run(*args, deadline, False)
        reports.linked(teacher, 1)
        print("First wave published and linked", flush=True)
        last = course.prior._ready(manager)
        deadline = wave.load._deadline(admin, key, task.assignment, final=True)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(wave.run, *args, deadline, True)
            stop = time.monotonic() + 35
            while course.prior._ungraded(admin.state, task)[0] != 80:
                if future.done():
                    future.result()
                    raise ValueError("missing submissions")
                assert time.monotonic() < stop
                time.sleep(.05)
            live.board(app, manager, teacher, base, key, next(iter(roster.values()))[0][0], 0)
            active = course.prior._ungraded(admin.state, task)[1]
            assert 0 < active <= 40
            app.log["pending_on_board"] = active
            app.log["second"] = course.prior._observe(app, demo, section, admin.state, task, future, last)
        course._history(app, section)
        assert not course.classroom.mixed._pending(admin.state, task)
        ide._reconcile(admin.state, task, roster, web_users=users)
        live.board(app, manager, teacher, base, key, next(iter(roster.values()))[1][0], 0)
        print("No interruption alert while queued or after drain", flush=True)
        _report_access(demo, teacher, base, task, pins, seats, deadline)
        reports.linked(teacher, 2)
        reports.review(teacher)
        reports.peer_check()
        course.classroom.verify_exports(teacher, key, task.assignment, roster)
        course.classroom._workbook(demo, teacher, base, key, seats, roster)
        publications = {k: s.portal.request("/student/api/course/" + key)["result"]["gradebook"]
                        for k, s in zip(pins, seats, strict=True)}
        assert len({v["publication_id"] for v in publications.values()}) == 1
        print("Personal deadlines, gradebook, reports and exports verified", flush=True)
    course.history_class_restore.replace(app, demo, task, pins, roster, seats, teacher, password, reports, publications)
    assert app.log["replacement_restore"] is True and not app.invoke("status")["running"]
    app.log.update(stopped=True, submissions=80, published=80, replays=8, gradebook_students=40,
                   gradebook_roundtrip=True, exports=["latest", "best"], verified_backup_receipts=80,
                   personal_deadlines=2, deadline_checks=4, live_workers=workers, report_revisions=6,
                   restored=dict(receipts=80, source_downloads=80, other_downloads_denied=40, totals=40,
                                 report_revisions=6, exports=["latest", "best"], web_sessions_rejected=40,
                                 ide_sessions_rejected=20, instructor_session_rejected=True, repeat_backup=True))


def run(args):
    downloads = None
    if args.attachment_release:
        from practice_delivery import verified_release, downloads
        args.archive, args.sha256, revision = verified_release(args.media, args.operator)
    else:
        _, pins, proof = material(args.media)
        args.archive = pins[args.operator, 2]
        args.sha256 = live.profile.INSTALLERS[args.operator, 3]
        revision = live.profile.RELEASE
        assert proof["target_commit"] == revision
    assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
    args.image = IMAGE
    assert IMAGE == grader_for("macos-arm64") and not any(os.getenv(k) for k in
                                                         ("DOCKER_HOST", "DOCKER_CONFIG", "DOCKER_CONTEXT"))
    assert not os.path.lexists(args.output)
    endpoint = local_docker()
    with course.lab._lab(args), course.lab._interruptible(), kit.exclusive_rehearsal():
        course.RunnerImageAvailabilityChecker().check(course.normalize_runner_image(args.image))
        demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
        with kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            app = kit.Installation(work, args, log)
            assert log["source_commit"] == revision
            assert log["google_available"] is (args.operator == "google")
            app.env["DOCKER_HOST"] = endpoint
            verify_grader("macos-arm64", app.env, work)
            _workers(app, args.workers)
            exercise(app, demo, downloads=downloads)
            kit.check_ports()
            if args.attachment_release:
                assert verified_release(args.media, args.operator) == (args.archive, args.sha256, revision)
            else:
                assert material(args.media)[1:] == (pins, proof)
            for stage in ("first", "second"):
                samples = log[stage]["samples"]
                assert len(samples) == 40 and sum(x["slow"] for x in samples) == 10
                assert sum(x["replay"] for x in samples) == (8 if stage == "first" else 0)
            assert all(0 < row["margin"] <= 25_100_000 for row in log["second"]["samples"])
            log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                       bytes=ops.lesson._size(work))
        row = json.loads(_read(args.output / "summary.json", 65536))
        assert {k:v for k,v in row.items() if k not in ("scratch_removed", "retained_empty_directories")} == log
        if row["scratch_removed"]:
            assert not os.path.lexists(work)
        else:
            assert row["retained_empty_directories"] in (4, 7) and ops.lesson._size(work) == 0
            assert all(p.is_dir() and not p.is_symlink() for p in work.rglob("*"))
        print("Verified course and restore", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--workers", type=int, choices=(2, 4), default=2)
    cli.add_argument("--attachment-release", action="store_true", help="Use the reviewed attachment release and actual Chrome.")
    for name in ("media", "offline", "output"):
        cli.add_argument("--" + name, type=_cli_path, required=True)
    args = cli.parse_args()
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
        sys.exit(1)
