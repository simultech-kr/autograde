"""Overlap the live administrative readiness check with a local 40-seat Python resubmission."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import re
import sys
import time
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(ROOT), str(ROOT / "src")]

import check_course_readiness_install as fresh
import check_gradebook_class as previous
import check_readiness_field as field
import gradebook_site_trial as trial
import readiness_ubuntu as reference
from scripts.build_gradebook_delivery import _private
from scripts.delivery_signature.verify import _unique
from scripts.maintenance.stable_run import _encoded
from scripts.qa_files import _cli_path, _read, _require

EDITION = ("standard", "google")
ERROR = "수업 준비 점검판의 두 설치 ZIP과 40명 수업 기록을 확인하세요."
OVERLAP = "재제출 채점 중에 관리자 점검이 실제 진행 중인지 확인하지 못했습니다."


def checked(media):
    """Verify source, wheels and both full ZIPs before Docker or a rehearsal can start."""
    source = field._check(media)
    _require(source["source_commit"] == fresh.REVISION == field.PAIR.COMMITS[2]
             and set(source["editions"]) == set(EDITION), ERROR)
    for name in EDITION:
        pin = reference._mac(name, True)["archive_sha256"]
        _require(pin == source["editions"][name]["installer_sha256"] == field.PAIR.INSTALLERS[name, 2], ERROR)
    return source


def _ungraded(state, task):
    # Only this synthetic course and assignment. A graded but unpublished result
    # is not work still waiting for the grader.
    with state._connection() as db:
        row = db.execute("""
            SELECT count(*), count(*) - count(g.result_id)
              FROM bundle_submission_receipts t
              LEFT JOIN bundle_submission_results g USING(submission_id, student_id)
             WHERE t.course_key=? AND t.assignment_id=?
        """, (task.course, task.assignment)).fetchone()
    return tuple(row)


def _ready(owner):
    """Respect the server's cooldown outside either student's timed submission."""
    status = fresh.STATUS + "/status"
    report = owner.request(status)
    wait = report["retry_after_seconds"]
    _require(type(wait) is int and 0 <= wait <= 30 and report["checking"] is False, ERROR)
    if wait:
        time.sleep(wait + .1)
        report = owner.request(status)
        _require(report["retry_after_seconds"] == 0 and report["checking"] is False, ERROR)
    return report["checked_at"]


def _probe(demo, section, last, sample=None):
    owner, teacher, base, _ = section
    page = owner.request("/instructor/operations")
    form = dict(csrf=demo["field"](page, "csrf"), python_check="yes")
    _require(owner.request(fresh.STATUS, expected=(303,), form=form)
             == "/instructor/operations#classroom-readiness", ERROR)
    deadline = time.monotonic() + 100
    report = owner.request(fresh.STATUS + "/status")
    # Some checks finish before the first poll. In either case, the same
    # cohort must still have ungraded work after the first status response.
    if sample:
        sample(report["checking"])
    while report["checking"]:
        _require(time.monotonic() < deadline, ERROR)
        time.sleep(.3)
        report = owner.request(fresh.STATUS + "/status")
    _require(report["checking"] is False and report["checked_at"] and report["checked_at"] != last
             and report["stale"] is False, ERROR)
    cards = {c["id"]: c for c in report["checks"]}
    _require(all(cards[k]["state"] == "ok" for k in ("workers", "next", "portal", "exports"))
             and cards["external"]["state"] == "warning" and "14일 이내" in cards["external"]["summary"], ERROR)
    card = cards["validation"]
    notice = fresh._notice(teacher, base)
    _require("확인 필요" in notice and "외부 접속·제출 경로" in notice
             and not any(x in notice for x in ("점검 통과", "/instructor/operations", "127.0.0.1",
                                               "GiB", "https://", "14일 이내")), ERROR)
    if card["state"] == "ok":
        _require("정답 100점, 오답 0점" in card["summary"], ERROR)
        return "passed"
    # A busy slot must never count as a successful Python check. A retry
    # after the submissions complete is mandatory in precisely this case.
    _require(card["state"] == "warning" and card["summary"] ==
             "채점이나 과제 검증이 진행 중이어서 Python 예제 점검을 시작하지 못했습니다."
             and card["actions"] == ["동시 채점에 여유가 생기면 ‘Python 3.12 예제 채점 포함’을 선택해 다시 시도하세요."],
             ERROR)
    return "busy"


def _observe(app, demo, section, state, task, wave, last):
    deadline = time.monotonic() + 60
    while True:
        receipts, remaining = _ungraded(state, task)
        if receipts == 80:
            break
        if wave.done():
            wave.result()
            raise ValueError(OVERLAP)
        _require(40 <= receipts < 80 and time.monotonic() < deadline, OVERLAP)
        time.sleep(.1)
    _require(0 < remaining <= 40 and not wave.done() and section[-1] == task.course, OVERLAP)
    overlap = {}

    def sample(checking):
        total, pending = _ungraded(state, task)
        _require(type(checking) is bool and total == 80 and 0 < pending <= remaining and not wave.done(), OVERLAP)
        overlap.update(wave="second", checking_at_first_poll=checking, receipts=total, ungraded=pending)

    outcome = _probe(demo, section, last, sample)
    _require(overlap, OVERLAP)
    result = wave.result()
    _require(_ungraded(state, task) == (80, 0), ERROR)
    if outcome == "busy":
        _require(_probe(demo, section, _ready(section[0])) == "passed", ERROR)
    app.log["overlap"] = dict(overlap, validation=outcome, passed_after_drain=outcome == "busy")
    return result


def _exercise(app, demo, owner, password):
    load = _private(previous.gradebook_class_load,
                    "13f103f6c3d56bf09b935b1b231adfb3e9e8666f9e90dc281ff2628b9cafee48")
    wave = load._wave
    section = None

    def course(*args):
        nonlocal section
        section = fresh._section(*args)
        admin, teacher, base, key = section
        previous.kit._check_results_settings(admin, base, key, demo["field"])
        fresh._check(app, demo, admin, teacher, base)
        return teacher, base, key

    def submit(admin, task, *args, second):
        if not second:
            return wave(admin, task, *args, second=False)
        # Student clients stay in the original 40-party barrier. Each staff
        # browser remains on the main thread. Always join before stopping.
        last = _ready(section[0])
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(wave, admin, task, *args, second=True)
            return _observe(app, demo, section, admin.state, task, future, last)

    load._course, load._wave = course, submit
    load.exercise(app, demo, owner, password)


def _seconds(pair):
    _require(type(pair) is dict and set(pair) == {"p95", "max"}
             and all(type(v) in (int, float) and math.isfinite(v) for v in pair.values())
             and 0 < pair["p95"] <= pair["max"], ERROR)


def validate(row, edition):
    """Allow aggregated data only. Match the prior clean installation of this exact edition."""
    _require(type(row) is dict and edition in EDITION, ERROR)
    expected = reference._mac(edition, True).copy()
    for key in ("backup_receipts", "latest", "previous_best", "stopped", "retained_empty_directories"):
        del expected[key]
    _require(row.get("scratch_removed") is True or row.get("scratch_removed") is False, ERROR)
    if not row["scratch_removed"]:
        expected["retained_empty_directories"] = 4
    expected.update(scratch_removed=row["scratch_removed"], students=40, web=20, ide=20, hardware_seats=0,
                    submissions=80, published=80, replays=8, gradebook_students=40, gradebook_roundtrip=True,
                    exports=["latest", "best"], verified_backup_receipts=80)
    for key in ("bytes", "first", "second", "setup_seconds", "overlap", "trial_sha256"):
        expected[key] = row.get(key)
    _require(_encoded(row) == _encoded(expected) and type(row["bytes"]) is int and row["bytes"] > 0
             and isinstance(row["trial_sha256"], str) and re.fullmatch("[a-f0-9]{64}", row["trial_sha256"]), ERROR)
    _seconds(row["setup_seconds"])
    for key, retries in (("first", 8), ("second", 0)):
        wave = row[key]
        _require(type(wave) is dict and set(wave) == {"receipt_seconds", "visible_seconds", "replays"}
                 and type(wave["replays"]) is int and wave["replays"] == retries, ERROR)
        received, visible = wave["receipt_seconds"], wave["visible_seconds"]
        _seconds(received)
        _seconds(visible)
        _require(all(received[k] <= visible[k] for k in received), ERROR)
    sample = row["overlap"]
    _require(type(sample) is dict, OVERLAP)
    pending, outcome, checking = (sample.get(k) for k in ("ungraded", "validation", "checking_at_first_poll"))
    _require(type(pending) is int and 0 < pending <= 40 and type(checking) is bool
             and outcome in ("busy", "passed") and _encoded(sample) == _encoded(
                 dict(wave="second", checking_at_first_poll=checking, receipts=80, ungraded=pending,
                      validation=outcome, passed_after_drain=outcome == "busy")), OVERLAP)
    return row


def _stamp(args):
    files = [Path(__file__).resolve(), ROOT / "scripts/demo_python_class.py"]
    files.extend(HERE / (name + ".py") for name in (
        "check_gradebook_class", "gradebook_class_load", "check_rubric_installation", "check_readiness_field",
        "check_course_readiness_install", "institution_capacity", "institution_web_capacity",
        "institution_capacity_export", "mixed_class", "python_class_load", "seat_publications"))
    data = dict(source=checked(args.media), edition=args.operator, image=previous.IMAGE,
                harness={f.name: sha256(_read(f, 512 << 10)).hexdigest() for f in files},
                offline=[trial._tree(args.offline / name) for name in ("wheels", "npm/_cacache")])
    return sha256(_encoded(data)).hexdigest()


def _receipt(folder, edition, stamp):
    trial._private(folder)
    summary = _read(folder / "summary.json", 65536)
    row = validate(json.loads(summary, object_pairs_hook=_unique), edition)
    _require(row["trial_sha256"] == stamp and summary == _encoded(row), ERROR)
    original = {k: v for k, v in row.items() if k not in ("scratch_removed", "retained_empty_directories")}
    _require(_read(folder / "verified.json", 65536) == _encoded(original), ERROR)
    extra = set(os.listdir(folder)) - {"summary.json", "verified.json"}
    if row["scratch_removed"]:
        _require(not extra, ERROR)
    else:
        _require(len(extra) == 1 and re.fullmatch("work-[a-z0-9_]{8}", next(iter(extra))), ERROR)
        path = folder / next(iter(extra))
        for name in ("server", "data", "workspaces", None):
            _require(not path.is_symlink() and path.is_dir() and set(os.listdir(path)) == ({name} if name else set()),
                     ERROR)
            if name:
                path = path / name
    return row


def run(args):
    _require(args.operator in EDITION and __debug__, ERROR)
    with trial._lab(args):
        stamp = _stamp(args)
        if os.path.lexists(args.output):
            _receipt(args.output, args.operator, stamp)
            print("Reused verified class", args.operator, flush=True)
            return

        def exercise(app, *rest):
            _exercise(app, *rest)
            _require(_stamp(args) == stamp, ERROR)
            app.log["trial_sha256"] = stamp

        before = sys.path[:]
        try:
            runner = _private(previous, "113dc3364d169f4ecb7db2f2ff22c61a61409005e81d5ad72ea5419baedea8d1")
        finally:
            sys.path[:] = before
        runner.release = SimpleNamespace(check=checked, location=field.location)
        runner.gradebook_class_load = SimpleNamespace(exercise=exercise)
        with trial._interruptible():
            runner.run(args)
        _receipt(args.output, args.operator, stamp)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--operator", choices=EDITION)
    for key in ("output", "offline", "records"):
        parser.add_argument("--" + key, type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -IB with a regular account.")
    os.umask(0o077)
    try:
        if not any((args.operator, args.offline, args.output)):
            checked(args.media)
            if args.records:
                for edition in EDITION:
                    validate(json.loads(_read(args.records / (edition + ".json"), 65536),
                                        object_pairs_hook=_unique), edition)
                print("Verified both aggregate class records")
            print("Verified both installers", fresh.REVISION[:12])
        elif (all((args.operator, args.offline, args.output)) and not args.records
              and sys.platform == "darwin" and platform.machine() == "arm64"):
            run(args)
        else:
            parser.error("For installation use Apple Silicon and --operator, --output and --offline.")
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__)[-8:]:
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
