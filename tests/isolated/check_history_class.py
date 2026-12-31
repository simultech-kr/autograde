"""Rehearse a synthetic 40-seat course through two submissions and a clean backup restore."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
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
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT), str(ROOT / "src")]

import check_installed_operations as ops
import check_readiness_class as prior
import gradebook_class_load as classroom
import gradebook_site_trial as lab
import history_ubuntu as installation
import history_class_reports
import history_class_restore
from autograde.platform_runner_image import RunnerImageAvailabilityChecker, normalize_runner_image
from scripts.delivery_signature.verify import _unique
from scripts.maintenance.stable_run import _encoded
from scripts.qa_files import _cli_path, _read, _require

kit, web, ide = ops.kit, classroom.web, classroom.ide
EDITION = installation.EDITIONS
ERROR = "두 설치 ZIP, 점검 이력, 수업 백업과 복원 후 대조 결과를 확인하세요."
BUSY = "[validation.python_busy]"


def _history(app, section):
    admin, teacher, _, _ = section
    busy = app.log["overlap"]["validation"] == "busy"
    labels = [ops.EXAMPLE, BUSY, ops.EXAMPLE] if busy else [ops.EXAMPLE, ops.EXAMPLE]
    view = admin.request(ops.HISTORY).decode()
    text = admin.request(ops.HISTORY + ".txt").decode()
    assert f"최근 점검 {len(labels)}건" in view and "직전 점검과 비교" in view
    assert "점검 범위 변경" not in view and (not busy or "정상으로 변경" in view)
    assert re.findall(r"\[validation\.[a-z_]+\]", text) == labels
    assert text.count(ops.EXPIRY) == len(labels) and text.count("Python 예제 채점 요청") == len(labels)
    assert all(hidden not in text for hidden in (
        str(app.stage), "127.0.0.1", "://", admin.cookie, teacher.cookie, ops.progress.DRAFT, ops.progress.TITLE))
    teacher.request(ops.HISTORY + ".txt", expected=(403,))
    assert admin.request(ops.HISTORY + ".txt").decode() == text
    app.log.update(history_count=len(labels), validation_sequence=labels)
    print("Readiness history verified", len(labels), flush=True)


def _sessions(app, demo, teacher, base, course):
    admin = kit._assignment_admin(app.root, app.log["image"])
    assert admin.paths.root == app.root / "data" and admin.grading_runtime == "docker"
    pins = ide._roster(40, None)
    ide._enroll(demo, teacher, app.web, course, pins)
    task = SimpleNamespace(course=course, assignment=demo["publish"](teacher, base, course, admin))
    for action in ("practice-sharing", "web-submission"):
        web._grant(demo, teacher, base + "/assignments/" + task.assignment, action)
    starter = {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}
    web_users = set(list(pins)[20:])

    def connect(website, api, key, student, pin, assignment):
        if student in web_users:
            return web._connect(demo, website, api, key, student, pin, assignment)
        return ide._connect(demo, starter, website, api, key, student, pin, assignment)

    seats, setup = classroom.load._setup_seats(connect, app.web, app.api, course, task.assignment, pins, True)
    assert len(seats) == len(pins) == classroom.mixed.N == 40
    assert {k for k, s in zip(pins, seats, strict=True) if isinstance(s, web.WebSeat)} == web_users
    app.log.update(setup_seconds=setup, students=40, web=20, ide=20, hardware_seats=0)
    return admin, task, pins, seats, web_users


def exercise(app, demo):
    app.install()
    classroom._guard(app)
    if app.log["google_available"]:
        app.log["google_connection"] = ops.installed_google_connection.exercise(app)
    owner, password = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, password)
    with app.serving():
        section = ops.lesson._section(app, demo, owner, password)
        manager, teacher, base, course = section
        kit._check_results_settings(manager, base, course, demo["field"])
        assert "최근 점검 0건" in manager.request(ops.HISTORY).decode()
        ops.lesson._check(app, demo, manager, teacher, base)
        ops._history(app, manager, teacher, 1)
        admin, task, pins, seats, web_users = _sessions(app, demo, teacher, base, course)
        roster = {key: [] for key in pins}
        reports = history_class_reports.Reports(demo, teacher, base, task, roster, seats)
        print("Forty sessions and two drafts verified", flush=True)
        waves = admin, task, seats, roster, classroom.load._answers(40)
        app.log["first"] = classroom._wave(*waves, second=False)
        reports.linked(teacher, 1)
        print("First wave published and linked", flush=True)
        last = prior._ready(manager)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(classroom._wave, *waves, second=True)
            app.log["second"] = prior._observe(app, demo, section, admin.state, task, future, last)
        _history(app, section)
        assert not classroom.mixed._pending(admin.state, task)
        ide._reconcile(admin.state, task, roster, web_users=web_users)
        reports.linked(teacher, 2)
        reports.review(teacher)
        reports.peer_check()
        assert app.log["first"]["replays"] == 8 and app.log["second"]["replays"] == 0
        classroom.verify_exports(teacher, course, task.assignment, roster)
        classroom._workbook(demo, teacher, base, course, seats, roster)
        publications = {k: s.portal.request("/student/api/course/" + course)["result"]["gradebook"]
                        for k, s in zip(pins, seats, strict=True)}
        assert len({v["publication_id"] for v in publications.values()}) == 1
        print("Both waves, workbook, reports and exports verified", flush=True)

    # Leave the old clients signed in until the replacement rejects their sessions.
    history_class_restore.replace(app, demo, task, pins, roster, seats, teacher, password, reports, publications)
    assert app.log["replacement_restore"] is True and not app.invoke("status")["running"]
    app.log.update(stopped=True, submissions=80, published=80, replays=8, gradebook_students=40,
                   gradebook_roundtrip=True, exports=["latest", "best"], verified_backup_receipts=80,
                   report_progress=dict(saved=2, unsaved=38, submitted=40, revisions=6, peer_isolated=True,
                                        web_scores=[60, 100], ide_scores=[100, 60]),
                   restored=dict(receipts=80, source_downloads=80, other_downloads_denied=40, totals=40,
                                 report_revisions=6, exports=["latest", "best"], web_sessions_rejected=40,
                                 ide_sessions_rejected=20, instructor_session_rejected=True, repeat_backup=True))


def validate(row, edition):
    """Rebuild the allowed aggregate receipt. No paths, credentials or learner data."""
    _require(type(row) is dict and edition in EDITION, ERROR)
    expected = installation._mac(edition, True)
    for key in ("backup_receipts", "latest", "previous_best", "retained_empty_directories", "history_scope_change"):
        del expected[key]
    expected["routes"] *= 2
    removed = row.get("scratch_removed")
    _require(type(removed) is bool, ERROR)
    if not removed:
        _require(row.get("retained_empty_directories") in (4, 7)
                 and type(row["retained_empty_directories"]) is int, ERROR)
        expected["retained_empty_directories"] = row["retained_empty_directories"]
    sample = row.get("overlap")
    _require(type(sample) is dict, ERROR)
    pending, outcome, checking = (sample.get(k) for k in ("ungraded", "validation", "checking_at_first_poll"))
    _require(type(pending) is int and 0 < pending <= 40 and type(checking) is bool
             and outcome in ("busy", "passed"), ERROR)
    labels = [ops.EXAMPLE, BUSY, ops.EXAMPLE] if outcome == "busy" else [ops.EXAMPLE, ops.EXAMPLE]
    expected.update(history_count=len(labels), validation_sequence=labels, scratch_removed=removed,
                    students=40, web=20, ide=20, hardware_seats=0, submissions=80, published=80, replays=8,
                    gradebook_students=40, gradebook_roundtrip=True, exports=["latest", "best"],
                    verified_backup_receipts=80, replacement_restore=True,
                    overlap=dict(wave="second", checking_at_first_poll=checking, receipts=80, ungraded=pending,
                                 validation=outcome, passed_after_drain=outcome == "busy"),
                    report_progress=dict(saved=2, unsaved=38, submitted=40, revisions=6, peer_isolated=True,
                                         web_scores=[60, 100], ide_scores=[100, 60]),
                    restored=dict(receipts=80, source_downloads=80, other_downloads_denied=40, totals=40,
                                  report_revisions=6, exports=["latest", "best"], web_sessions_rejected=40,
                                  ide_sessions_rejected=20, instructor_session_rejected=True, repeat_backup=True))
    for key in ("bytes", "first", "second", "setup_seconds", "trial_sha256"):
        expected[key] = row.get(key)
    _require(_encoded(row) == _encoded(expected) and type(row["bytes"]) is int and row["bytes"] > 0
             and isinstance(row["trial_sha256"], str) and re.fullmatch("[a-f0-9]{64}", row["trial_sha256"]), ERROR)
    prior._seconds(row["setup_seconds"])
    for key, retries in (("first", 8), ("second", 0)):
        wave = row[key]
        _require(type(wave) is dict and set(wave) == {"receipt_seconds", "visible_seconds", "replays"}
                 and type(wave["replays"]) is int and wave["replays"] == retries, ERROR)
        received, visible = wave["receipt_seconds"], wave["visible_seconds"]
        prior._seconds(received)
        prior._seconds(visible)
        _require(all(received[k] <= visible[k] for k in received), ERROR)
    return row


def _harness():
    names = (
        "check_history_class", "history_class_reports", "history_class_restore", "check_readiness_class",
        "check_installed_operations", "check_course_readiness_install", "gradebook_site_trial",
        "gradebook_class_load", "check_rubric_installation", "installed_report_progress",
        "institution_capacity", "institution_web_capacity", "institution_capacity_export",
        "mixed_class", "python_class_load", "seat_publications", "restore_class", "installed_google_connection",
    )
    files = [HERE / (name + ".py") for name in names] + [ROOT / "scripts/demo_python_class.py"]
    return {f.name: sha256(_read(f, 512 << 10)).hexdigest() for f in files}


def _stamp(args):
    root, package = ops.release.checked(args.media, current=True)
    args.archive = root / "portal" / f"Autograde-Portal-{args.operator}.zip"
    args.sha256 = package["editions"][args.operator]["zip_sha256"]
    assert args.sha256 == installation._mac(args.operator, True)["archive_sha256"]
    args.image = installation.IMAGE
    return sha256(_encoded(dict(edition=args.operator, source=package, image=args.image, harness=_harness(),
                                offline=[lab._tree(args.offline / name)
                                         for name in ("wheels", "npm/_cacache")]))).hexdigest()


def _read_record(path, edition):
    raw = _read(path, 65536)
    row = validate(json.loads(raw, object_pairs_hook=_unique), edition)
    _require(raw == _encoded(row), ERROR)
    return row


def _receipt(folder, edition, stamp):
    """The previous and restored grading mounts may each still be held by Docker Desktop."""
    lab._private(folder)
    row = _read_record(folder / "summary.json", edition)
    original = {k: v for k, v in row.items() if k not in ("scratch_removed", "retained_empty_directories")}
    _require(row["trial_sha256"] == stamp and _read(folder / "verified.json", 65536) == _encoded(original), ERROR)
    extra = set(os.listdir(folder)) - lab.COMPLETE
    if row["scratch_removed"]:
        _require(not extra, ERROR)
    else:
        _require(len(extra) == 1 and re.fullmatch(r"work-[a-z0-9_]{8}", next(iter(extra))), ERROR)
        work = folder / next(iter(extra))
        lab._private(work)
        branches = set(os.listdir(work))
        _require(branches and branches <= {"server", "previous"}
                 and row["retained_empty_directories"] == 1 + 3 * len(branches), ERROR)
        for branch in branches:
            path = work / branch
            for entry in ("data", "workspaces", None):
                _require(path.is_dir() and not path.is_symlink() and path.resolve(strict=True) == path
                         and set(os.listdir(path)) == ({entry} if entry else set()), ERROR)
                if entry:
                    path = path / entry
    return row


def run(args):
    _require(__debug__ and sys.platform == "darwin" and platform.machine() == "arm64"
             and args.operator in EDITION, ERROR)
    with lab._lab(args), lab._interruptible():
        stamp = _stamp(args)
        if os.path.lexists(args.output):
            _receipt(args.output, args.operator, stamp)
            print("Reused verified class", args.operator, flush=True)
            return
        RunnerImageAvailabilityChecker().check(normalize_runner_image(args.image))
        demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
        with kit.exclusive_rehearsal(), kit.qa_run.attempt(args.output, args.media, mac_grading=True) as (work, log):
            app = kit.Installation(work, args, log)
            _require(log["source_commit"] == installation.COMMITS[2]
                     and log["google_available"] is (args.operator == "google"), ERROR)
            exercise(app, demo)
            kit.check_ports()
            _require(stamp == _stamp(args), ERROR)
            log.update(passed=True, synthetic=True, local_https=True, production_approved=False,
                       trial_sha256=stamp, bytes=prior.previous._size(work))
            # Validate the entire aggregate record before allowing any scratch files to retire.
            validate(dict(log, scratch_removed=True), args.operator)
        _receipt(args.output, args.operator, stamp)
        print("Verified class and replacement", args.operator, flush=True)


def check(media, records, *, current=False):
    root, package = ops.release.checked(media, current=current)
    result = {}
    for edition in EDITION:
        row = _read_record(records / (edition + ".json"), edition)
        _require(row["archive_sha256"] == package["editions"][edition]["zip_sha256"], ERROR)
        result[edition] = row["trial_sha256"]
    _require(len(set(result.values())) == len(EDITION), ERROR)
    return dict(passed=True, production_approved=False, current_checked=current, installed_now=False,
                release=package["source_commit"][:12], trials=result, hardware_seats=0,
                restored_receipts_per_trial=80, gradebook_views_per_trial=40, report_revisions_per_trial=6)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=EDITION)
    cli.add_argument("--current", action="store_true")
    for key in ("output", "offline", "records"):
        cli.add_argument("--" + key, type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular account.")
    os.umask(0o077)
    try:
        if args.records and not any((args.operator, args.offline, args.output)):
            print(json.dumps(check(args.media, args.records, current=args.current), sort_keys=True, indent=2))
        elif all((args.operator, args.offline, args.output)) and not args.records and not args.current:
            run(args)
        else:
            cli.error("Use --records [--current] or --operator, --output and --offline.")
    except Exception as error:
        print(type(error).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(error.__traceback__)[-10:]:
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
