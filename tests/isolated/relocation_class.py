"""A two-host, 40-seat synthetic class. Only target() returns public information.

The caller transports source()'s private JSON separately from public receipts.
Never print it or add it to a verification report. The two local HTTPS proxies
are independent. They need neither a shared CA nor a shared port number.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from pathlib import Path
import secrets
import sqlite3
import time
from types import SimpleNamespace

import check_rubric_installation as kit
from check_installed_class import _course, _reject_duplicate
import institution_capacity as ide
import institution_web_capacity as web
from institution_capacity_export import verify_exports
import mixed_class as mixed
import python_class_load as load
from restore_artifacts import verify_sources
from restore_class import _confirm_students


N = 40


def _session_counts(root):
    # Session expiry during transit could otherwise look like revocation. Inspect
    # the stopped copy before starting a service or issuing any new sessions.
    def query(name, sql):
        path = root / "data" / name
        assert path.resolve(strict=True) == path and path.stat().st_nlink == 1
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            return db.execute(sql).fetchone()

    total, live = query("state.sqlite3",
                        "SELECT count(*), count(*) FILTER (WHERE revoked_at IS NULL) FROM platform_sessions")
    sessions, = query("instructor-identities.sqlite3", "SELECT count(*) FROM instructor_browser_sessions")
    counter, = query("instructor-identities.sqlite3",
                     "SELECT last_counter FROM instructor_mfa WHERE secret IS NOT NULL")
    assert type(counter) is int and counter > 0
    return total, live, sessions, counter


def _owner_enrollment(app, demo, owner, password):
    # Retain the same synthetic user's enrollment response while using the
    # existing MFA, scoped course creation and faculty grant exercise.
    seeds = []

    class EnrollingBrowser(demo["Browser"]):
        def request(self, path, **options):
            response = super().request(path, **options)
            if path == "/instructor/account/mfa" and options.get("form"):
                seeds.append(re.search(rb"<code>([A-Z2-7]{32})</code>", response)[1].decode())
            return response

    teacher, base, course = _course(app, dict(demo, Browser=EnrollingBrowser), owner, password)
    seed, = seeds
    return teacher, base, course, seed


def _check_owner(app, demo, state):
    owner = demo["Browser"](app.web)
    login = owner.request("/instructor/login")
    # Generate a fresh factor on the new machine. Never transfer a previously
    # valid code or roll the guest clock back to the source VM's time.
    counter = int(time.time()) // 30
    if counter <= state["mfa_counter"]:
        raise RuntimeError("Check the replacement guest's UTC clock before MFA")
    path = owner.request("/instructor/login", expected=(303,), form=dict(
        csrf=demo["field"](login, "csrf"), username="owner", password=state["owner_password"],
        factor=kit.totp(state["owner_factor"], counter)))
    assert path == "/instructor"
    owner.request("/instructor/admin")


def _starter(app):
    return {"main.py": (app.source / "src/autograde/workshops/python_bicycle/starter/main.py").read_bytes()}


def _interrupt_class(app, demo, owner, password):
    # Use the two production submission paths and the real supervised service.
    # Keep the payload of the earlier, pinned single-machine check unchanged.
    with mixed._controlled(app) as child:
        teacher, base, course, seed = _owner_enrollment(app, demo, owner, password)
        admin = kit._assignment_admin(app.root, app.log["image"])
        pins = ide._roster(N, None)
        ide._enroll(demo, teacher, app.web, course, pins)
        due = datetime.now(timezone.utc) + timedelta(seconds=90)
        assignment = demo["publish"](teacher, base, course, admin, due_at=due.isoformat())
        trial = SimpleNamespace(course=course, assignment=assignment)
        for action in ("practice-sharing", "web-submission"):
            web._grant(demo, teacher, base + "/assignments/" + assignment, action)
        starter = _starter(app)
        roster = {student: [] for student in pins}
        web_users = set(list(pins)[N // 2:])

        def connect(website, api, key, student, pin, task):
            if student in web_users:
                return web._connect(demo, website, api, key, student, pin, task)
            return ide._connect(demo, starter, website, api, key, student, pin, task)

        seats, setup = load._setup_seats(connect, app.web, app.api, course, assignment, pins, True)
        app.log.update(setup_seconds=setup, students=N, web=len(web_users), ide=N-len(web_users))
        sources = load._answers(N + 1)
        mixed._wave(app, admin, trial, seats, roster, sources, second=False)
        assert not _reject_duplicate(app.root, seats[0], assignment, sources[0][0], sources[0][-1])
        mixed._wave(app, admin, trial, seats, roster, sources, second=True)
        start = time.monotonic()
        child.kill()
        assert child.wait(timeout=10) < 0
        pending = mixed._pending(admin.state, trial)
        assert 0 < pending <= N
    for name in ("web.log", "portal.log"):
        assert b'"event":"supervisor_lost"' in (app.root / "logs" / name).read_bytes()
    leftover = mixed._pending(admin.state, trial)
    assert 0 < leftover <= pending
    app.log.update(unpublished_on_stop=pending, unpublished_on_restart=leftover,
                   drain_seconds=round(time.monotonic() - start, 3))
    return admin, trial, pins, web_users, roster, seats, sources, seed


def _backup(app, receipts):
    if app.log["rubric_enabled"]:
        return app.backup(0, receipts=receipts)
    assert not (app.root / "data/rubric-catalog.sqlite3").exists()
    result = app.invoke("backup", "--destination", app.vault)
    file, pin = Path(result["archive"]), result["sha256"]
    assert file.parent == app.vault and sha256(file.read_bytes()).hexdigest() == pin
    args = [file, "--sha256", pin]
    info = app.invoke("verify-backup", *args, ops=True)
    assert info["snapshot_id"] == result["snapshot_id"]
    assert not any(key.startswith("rubric_") for key in info["checks"])
    assert info["checks"]["submission_receipts"] == receipts
    return args


def source(app, demo):
    """Run host A, quiesce it and return a PRIVATE JSON-compatible transfer."""
    ide._guard(app.web, app.api, app.root / "data", N)
    assert N == mixed.N and not app.root.exists()
    if app.log["rubric_enabled"]:
        app.install()
    else:
        check = app.invoke("preflight")
        assert check["digest_verified"] and not check["grader_executed"]
        assert app.invoke("install")["status"] == "installed"
        assert app.invoke("install")["status"] == "already-installed"
        kit._check_release(app.root, app.source, app.release, app.env)
        assert "instructor_rubric_web_enabled,true" not in (app.root / "pilot.csv").read_text().splitlines()
        print("installed with default rubric setting", flush=True)
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.accounts(owner, password)
    admin, trial, pins, web_users, roster, seats, sources, seed = _interrupt_class(app, demo, owner, password)
    with app.serving():
        due = load._timestamp(admin.state.get_bundle_assignment(trial.assignment).due_at)
        remaining = (due - datetime.now(timezone.utc)).total_seconds()
        assert remaining <= 26
        time.sleep(max(0, remaining + .1))
        active = mixed._resume(app, demo, trial, pins, roster, seats, sources)
        assert not mixed._pending(admin.state, trial)
        ide._reconcile(admin.state, trial, roster, web_users=web_users)
        teacher, _ = kit._login(demo, app.web, "faculty", password)
        verify_exports(teacher, trial.course, trial.assignment, roster)
        teacher.request("/instructor/api/v1/bootstrap")
        assert teacher.cookie and all(seat.portal.cookie for seat in active)
        assert len({seat.portal.cookie for seat in active}) == N
    assert not app.invoke("status")["running"]
    before = verify_sources(admin, trial, roster)
    assert before["receipts"] == before["archives"] == 2 * N
    total, live, sessions, counter = _session_counts(app.root)
    assert total >= live >= N // 2 and sessions > 0
    archive, _, pin = _backup(app, 2 * N)
    assert not list((app.root / "data/bundles").glob(".incoming-*"))
    app.log.update(submissions=2*N, published=2*N, receipt_lookups=2*N, replays=N//5,
                   rejected_upload_persisted=False, admission_check_passed=True,
                   verified_backup_receipts=2*N, lookup_after_deadline=True,
                   exports=["latest", "best"], original=before)
    students = []
    for student, seat in zip(pins, active, strict=True):
        auth = seat.client.authorization if isinstance(seat, ide.Seat) else None
        assert (auth is None) == (student in web_users)
        records = [[sid, score, digest, code.decode("utf-8")] for sid, score, digest, code in roster[student]]
        students.append(dict(student=student, pin=pins[student], cookie=seat.portal.cookie,
                             authorization=auth, attempts=records))
    return dict(backup_file=archive.name, backup_sha256=pin, course=trial.course, assignment=trial.assignment,
                students=students, original=before, faculty_cookie=teacher.cookie, faculty_password=password,
                owner_password=owner, owner_factor=seed, mfa_counter=counter, session_total=total)


def _prior_clients(app, demo, students):
    pins, roster, active = {}, {}, []
    assert len(students) == N
    for index, row in enumerate(students):
        student = row["student"]
        assert student == f"998{index:03d}" and row["cookie"]
        pins[student] = row["pin"]
        roster[student] = [(sid, score, digest, code.encode("utf-8"))
                           for sid, score, digest, code in row["attempts"]]
        portal = demo["Browser"](app.web)
        portal.cookie = row["cookie"]
        if index < N // 2:
            assert row["authorization"].startswith("Bearer ")
            active.append(ide.Seat(portal, demo["Browser"](app.api, row["authorization"]), ""))
        else:
            assert row["authorization"] is None
            active.append(web.WebSeat(portal, "", "", "", ""))
    return pins, roster, active


def target(app, demo, state):
    """Run host B after deploy restore. Return only observed, public aggregate results."""
    ide._guard(app.web, app.api, app.root / "data", N)
    status = app.invoke("status")
    assert not status["running"] and not status.get("restore_pending")
    assert re.fullmatch(r"autograde-backup-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}\.tar\.gz", state["backup_file"])
    original = app.vault / state["backup_file"]
    assert sha256(original.read_bytes()).hexdigest() == state["backup_sha256"]
    total, live, sessions, counter = _session_counts(app.root)
    assert total == state["session_total"] and live == sessions == 0 and counter == state["mfa_counter"]
    pins, roster, active = _prior_clients(app, demo, state["students"])
    trial = SimpleNamespace(course=state["course"], assignment=state["assignment"])
    admin = kit._assignment_admin(app.root, app.log["image"])
    before = verify_sources(admin, trial, roster)
    assert before == state["original"] and before["receipts"] == before["archives"] == 2 * N
    due = load._timestamp(admin.state.get_bundle_assignment(trial.assignment).due_at)
    assert due < datetime.now(timezone.utc)
    with app.serving():
        old_teacher = demo["Browser"](app.web)
        old_teacher.cookie = state["faculty_cookie"]
        assert old_teacher.cookie
        old_teacher.request("/instructor/api/v1/bootstrap", expected=(401,))
        _check_owner(app, demo, state)
        _confirm_students(app, demo, trial, pins, roster, active)
        teacher, _ = kit._login(demo, app.web, "faculty", state["faculty_password"])
        web_users = {s for s, seat in zip(pins, active, strict=True) if isinstance(seat, web.WebSeat)}
        ide._reconcile(admin.state, trial, roster, web_users=web_users)
        verify_exports(teacher, trial.course, trial.assignment, roster)
        print("Restored class and closed-attempt histories verified", flush=True)
        admin.extend_deadline(trial.course, trial.assignment, datetime.now(timezone.utc) + timedelta(minutes=10),
                              "별도 모의 서버에서 학생 재제출 검증")
        student = next(iter(pins))
        seat = ide._connect(demo, _starter(app), app.web, app.api, trial.course, student,
                            pins[student], trial.assignment)
        prior, best = roster[student]
        assert prior[1] == 60 and best[1] == 100
        answer = prior[3] + b"\n# after replacement\n"
        sid, result = demo["submit"](seat.client, trial.assignment, kit.BundleStore(app.stage / "post"), answer)
        assert sid not in {r[0] for pair in roster.values() for r in pair}
        ide._verify(seat, trial.course, trial.assignment, sid, result["source_sha256"], 60, best, result, student)
        rows = admin.state.list_bundle_dashboard_rows(course_key=trial.course, assignment_id=trial.assignment)
        changed, = [r for r in rows if r.student_key == student]
        assert (changed.latest_submission_id, changed.latest_score, changed.submission_count) == (sid, 60, 3)
        assert sum(r.submission_count for r in rows) == 2 * N + 1
    new = _backup(app, 2 * N + 1)
    assert new[0] != original and sha256(original.read_bytes()).hexdigest() == state["backup_sha256"]
    return dict(original_and_restored_match=True, original=before, source_downloads=2 * N,
                foreign_source_denials=N, student_sessions_denied=len(active),
                ide_tokens_denied=N-len(web_users), instructor_session_denied=True,
                sessions_revoked_before_start=True, restored_owner_mfa_login=True,
                restored_stopped=True, after_deadline=True, exports=["latest", "best"],
                resubmission_score=60, previous_best=100, replacement_backup_receipts=2 * N + 1)
