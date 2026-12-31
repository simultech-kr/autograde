"""Rehearse a clean replacement of a disposable, fully graded classroom."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import BytesIO
import os
import subprocess
from zipfile import ZipFile

import check_rubric_installation as kit
import institution_capacity as ide
import institution_web_capacity as web
from institution_capacity_export import verify_exports
from mixed_class import _result
from restore_artifacts import verify_sources


def _pending(app):
    state = app.invoke("status")
    assert state["running"] is False and state["restore_pending"] is True
    assert not any((app.root / "data").iterdir())
    assert not os.path.lexists(app.root / "run/supervisor.lock")


def _replace(app, archive, count):
    previous = app.stage / "offline"
    assert not previous.exists() and not app.invoke("status")["running"]
    original = (app.root / "data/state.sqlite3").stat()
    app.root.rename(previous)
    ref = previous / "data"
    compare = ["--compare-data-root", ref]
    assert app.invoke("preflight")["digest_verified"] and not app.root.exists()
    for status, extra in (("installed", ("--for-restore",)), ("already-installed", ())):
        result = app.invoke("install", *extra)
        assert result["status"] == status and result["restore_pending"] and not result["started"]
        assert result["next_steps"] == ["verify-backup", "rehearse-restore", "restore"]
    for args in (("init-admin", "--username", "blocked", "--name", "시험 관리자"),
                 ("start",), ("proxy-start",), ("backup", "--destination", app.vault)):
        app.invoke(*args, denied="restore_pending")
    direct = subprocess.run([app.python, "-B", app.root / "source/scripts/deploy/supervisor.py",
                             "--root", app.root], cwd=app.root, env=app.env,
                            capture_output=True, stdin=subprocess.DEVNULL, timeout=10)
    assert direct.returncode != 0 and b"restore_pending" in direct.stderr
    _pending(app)
    print("Replacement waiting, setup and startup refused", flush=True)
    bad = "0" * 64 if archive[-1] != "0" * 64 else "1" * 64
    app.invoke("restore", "--archive", archive[0], "--sha256", bad, *compare, denied="backup_digest_mismatch")
    _pending(app)
    verified = app.invoke("verify-backup", *archive, ops=True)
    assert verified["source_root"] == str(app.root / "data") and verified["release_id"] == app.release
    report = app.stage / "rehearsal.html"
    replay = app.invoke("rehearse-restore", *archive, *compare, "--report", report, ops=True)
    assert replay["offline_checks_passed"] and not replay["services_started"] and not replay["restored"]
    assert replay["snapshot_id"] == verified["snapshot_id"]
    for key in ("submission_history_compared", "identity_history_compared", "closure_history_compared",
                "rubric_history_compared"):
        assert replay["checks"][key] is True
    expected = dict(backup=count, reference=count, missing=0, extra=0, changed=0)
    assert replay["submission_comparison"] == dict.fromkeys(("receipts", "results", "published"), expected)
    assert report.read_text().count(f">{count}건</dd>") >= 6
    _pending(app)
    result = app.invoke("restore", "--archive", *archive, *compare)
    assert result["restored"] and result["started"] is False and result["snapshot_id"] == verified["snapshot_id"]
    assert not app.invoke("status")["running"] and not app.invoke("status").get("restore_pending")
    kit._check_release(app.root, app.source, app.release, app.env)
    assert os.path.samestat(original, (ref / "state.sqlite3").stat())
    assert not os.path.samefile(ref / "state.sqlite3", app.root / "data/state.sqlite3")
    print("Restored new installation, offline counts matched", flush=True)


def _download(seat, trial, record, *, denied=False):
    sid, _, digest, code = record
    path = f"/student/api/course/{trial.course}/submissions/{sid}/source"
    body = seat.portal.request(path, form=dict(csrf=seat.course_csrf, assignment_id=trial.assignment,
                                               code_version=digest), expected=(404,) if denied else (200,))
    if denied:
        assert "result" not in body
        return
    with ZipFile(BytesIO(body)) as archive:
        assert archive.namelist() == ["main.py"] and archive.read("main.py") == code


def _confirm_students(app, demo, trial, pins, roster, active):
    scope = f"/student/api/course/{trial.course}/assignments/{trial.assignment}"
    keys = list(pins)

    def confirm(i, student, old):
        invalid = old.portal.request(scope, expected=(401, 403))
        assert "result" not in invalid
        if isinstance(old, ide.Seat):
            old.client.request("/v1/accepted-assignments", expected=(401,))
        portal, csrf = ide._login(demo, app.web, student, pins[student])
        seat = web.WebSeat(portal, csrf, scope, "", "")
        prior, latest = roster[student]
        _result(trial, seat, student, i, latest, prior)
        _download(seat, trial, prior)
        _download(seat, trial, latest)
        _download(seat, trial, roster[keys[(i+1) % len(keys)]][0], denied=True)

    # The production source endpoint admits only two simultaneous ZIP builders.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(confirm, range(len(roster)), pins, active))


def replace_and_check(app, demo, admin, trial, pins, roster, active, teacher, password, archive):
    before = verify_sources(admin, trial, roster)
    assert before["receipts"] == before["archives"] == 2 * len(roster)
    print("Verified originals", before["receipts"], flush=True)
    _replace(app, archive, before["receipts"])
    fresh = kit._assignment_admin(app.root, app.log["image"])
    assert verify_sources(fresh, trial, roster) == before
    with app.serving():
        teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
        _confirm_students(app, demo, trial, pins, roster, active)
        instructor, _ = kit._login(demo, app.web, "faculty", password)
        web_users = {s for s, seat in zip(pins, active, strict=True) if isinstance(seat, web.WebSeat)}
        ide._reconcile(fresh.state, trial, roster, web_users=web_users)
        verify_exports(instructor, trial.course, trial.assignment, roster)
        print("Restored student checks, source downloads and instructor exports matched", flush=True)
        # Only after checking the closed assignment, reopen the synthetic exercise.
        fresh.extend_deadline(trial.course, trial.assignment, datetime.now(timezone.utc) + timedelta(minutes=10),
                              "교체 서버에서 모의 학생의 재제출 검증")
        student = next(iter(pins))
        assert student not in web_users
        files = app.source / "src/autograde/workshops/python_bicycle"
        starter = {"main.py": (files / "starter/main.py").read_bytes()}
        seat = ide._connect(demo, starter, app.web, app.api, trial.course, student, pins[student], trial.assignment)
        prior, best = roster[student]
        assert prior[1] == 60 and best[1] == 100
        answer = prior[3] + b"\n# after replacement\n"
        sid, result = demo["submit"](seat.client, trial.assignment, kit.BundleStore(app.stage / "post"), answer)
        assert sid not in {r[0] for pair in roster.values() for r in pair}
        ide._verify(seat, trial.course, trial.assignment, sid, result["source_sha256"], 60, best, result, student)
    new = app.backup(0, receipts=before["receipts"] + 1)
    assert new[0] != archive[0] and sha256(archive[0].read_bytes()).hexdigest() == archive[-1]
    app.log["replacement"] = dict(
        original_and_restored_match=True, original=before, source_downloads=before["receipts"],
        foreign_source_denials=len(pins), student_sessions_denied=len(active),
        ide_tokens_denied=len(pins)-len(web_users), instructor_session_denied=True,
        blocked_bad_digest=True, protected_setup=True, direct_launch_denied=True, report_checked=True,
        restored_stopped=True, after_deadline=True, exports=["latest", "best"],
        resubmission_score=60, previous_best=100, replacement_backup_receipts=before["receipts"]+1,
        separate_database=True, separate_physical_host=False)
    print("Fresh IDE submission and new backup verified", flush=True)
