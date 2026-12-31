"""One course across two package generations. Observe the same report from both sides."""
from hashlib import sha256
import re
import runpy
import secrets
import time
from types import SimpleNamespace

import check_course_readiness_update as trial
import check_operations_candidate as reviewed
import installed_report_progress as reports
from scripts import build_operations_history_update as tool
from scripts.qa_files import _read

kit, ide, grades = trial.kit, trial.ide, trial.grades
STUDENTS = trial.STUDENTS


def prepare(args, proof):
    """Select only the accepted transition. The old and new installers have identical names."""
    edition = args.operator
    assert tool.release.COMMITS == {1: reviewed.PREVIOUS.revision, 2: reviewed.REVISION}
    archive, _ = tool.pack(args.media / tool.FOLDER, check=True)
    args.target = args.archive
    args.archive = args.media / ("Autograde-Portal-Review-" + reviewed.PREVIOUS.revision[:12]) / "candidate/portal" / args.target.name
    args.sha256 = tool.release.INSTALLERS[edition, 1]
    assert sha256(_read(args.archive, 34 << 20)).hexdigest() == args.sha256
    args.updater = args.media / tool.FOLDER / tool.NAME
    assert sha256(_read(args.updater, 2 << 20)).hexdigest() == tool.PIN
    assert all(row["zip_sha256"] == tool.release.INSTALLERS[key, 2] for key, row in proof["editions"].items())
    return dict(target_commit=reviewed.REVISION, target_sha256=tool.release.INSTALLERS[edition, 2],
                updater_sha256=tool.PIN, maintenance_sha256=archive)


def _assignment(teacher, base, task):
    """Both students submitted, only the first wrote a report, still linked to the first 100."""
    path = base + "/assignments/" + task + "/reports"
    reports._roster(teacher, path, "unsaved", {STUDENTS[1]}, saved=1, submitted=2)
    rows = reports._roster(teacher, path, "submitted", set(STUDENTS), saved=1, submitted=2)
    href, = re.findall(r'href="(' + re.escape(path) + r'/[1-9]\d*\?progress=submitted)"', rows)
    detail = teacher.request(href).decode()
    assert "작성본 버전 2" in detail and "경계값은 첫 제출 코드에서 확인했다." in detail
    assert "공식 제출본 · 버전 1 · 100 / 100점" in detail and "60 / 100점" not in detail


def _submissions(demo, app, course, task, pins, attempts, bundles=None):
    root = app.source / "src/autograde/workshops/python_bicycle"
    context = SimpleNamespace(course=course, assignment=task)
    for index, student in enumerate(STUDENTS):
        rows = attempts[student]
        if bundles is not None:
            starter = {"main.py": (root / "starter/main.py").read_bytes()}
            seat = ide._connect(demo, starter, app.web, app.api, course, student, pins[student], task)
            try:
                filename, score = (("solution.py", 100), ("partial.py", 60))[1 - index if rows else index]
                code = (root / "instructor" / filename).read_bytes()
                sid, result = demo["submit"](seat.client, task, bundles, code)
                pin = result["source_sha256"]
                ide._verify(seat, course, task, sid, pin, score, rows[0] if rows else None, result, student)
                rows.append((sid, score, pin, code))
            finally:
                ide._logout(seat)
    for index, student in enumerate(STUDENTS):
        session, csrf = ide._login(demo, app.web, student, pins[student])
        seat = trial.update.WebSeat(session, csrf, f"/student/api/course/{course}/assignments/{task}", "", "")
        rows = attempts[student]
        try:
            trial.update._result(context, seat, student, index, rows[-1], rows[0] if len(rows) == 2 else None)
            for item in rows:
                trial.update._download(seat, context, item)
            for item in attempts[STUDENTS[1-index]]:
                trial.update._download(seat, context, item, denied=True)
        finally:
            ide._logout_portal(seat)


def run(app, args, log, history):
    before = app.manifest
    after = trial.update._manifest(args.target, args.operator, installers=tool.release.INSTALLERS)
    assert before != after and log["source_commit"] == reviewed.PREVIOUS.revision
    demo = runpy.run_path(str(trial.ROOT / "scripts/demo_python_class.py"))
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.install()
    app.accounts(owner, faculty)
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    first = STUDENTS[0]
    with app.serving():
        instructor, base, course, seed = trial._owner_enrollment(app, demo, owner, faculty)
        mfa = SimpleNamespace(owner=owner, seed=seed, counter=int(time.time()) // 30, course=course)
        pins = {s: kit.enroll_one(demo, instructor, course, s) for s in STUDENTS}
        task = demo["publish"](instructor, base, course, kit._assignment_admin(app.root, args.image))
        trial.seat_publications.publish(app, demo, instructor, base, course, task, STUDENTS)
        prior = grades.original(app, demo, instructor, course, pins)
        context = demo, app, course, task, pins, attempts
        _submissions(*context, bundles)
        student = demo, app, course, task, first, pins[first]
        trial.records.create(*student, attempts[first][0][0])
        draft = grades.stage(app, demo, instructor, course, pins, prior)
        stale, _ = ide._login(demo, app.web, first, pins[first])
    expected = trial._private_snapshot(app.root, draft)
    log["upgrade"] = trial.transition(app, args, after)
    assert trial._private_snapshot(app.root, draft) == expected
    if args.operator == "google":
        log["google_connection"] = trial.installed_google_connection.exercise(app)
    with app.serving():
        assert stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
        admin, _ = trial._teacher(demo, mfa, app.web)
        instructor, _ = kit._login(demo, app.web, "faculty", faculty)
        trial.readiness._check(app, demo, admin, instructor, base)
        history(app, admin, instructor, 1)
        assert grades._views(app, demo, course, pins, 2) == draft[1]
        grades._review(demo, instructor, draft[0], restoring=True)
        _assignment(instructor, base, task)
        _submissions(*context, bundles)
        _assignment(instructor, base, task)
        trial.update.verify_exports(instructor, course, task, attempts)
        disconnected = trial.device.revoke(app, demo, course, task, first, pins[first], attempts[first][-1][0])
        session, _ = ide._login(demo, app.web, first, pins[first])
    assert trial._private_snapshot(app.root, draft) == expected
    log["rollback"] = trial.transition(app, args, before, rollback=True)
    assert trial._private_snapshot(app.root, draft) == expected
    with app.serving():
        assert session.request("/student/api/bootstrap")["result"]["authenticated"] is False
        trial.device.verify_rollback(app, demo, disconnected)
        _submissions(*context)
        instructor, _ = kit._login(demo, app.web, "faculty", faculty)
        restored = grades.publish(app, demo, instructor, course, pins, draft)
        gradebook = grades.rollback(app, demo, instructor, course, pins, restored)
        gradebook["republished_after_rollback"] = gradebook.pop("unchanged_after_rollback")
        trial.records._records(*student)
        trial.update.verify_exports(instructor, course, task, attempts)
    backup = app.backup(0, receipts=4)
    verified = app.invoke("rehearse-restore", *backup, "--compare-data-root", app.root / "data", ops=True)
    assert verified["offline_checks_passed"] and not verified["restored"] and not verified["services_started"]
    assert verified["checks"]["submission_receipts"] == 4 and verified["checks"]["report_revisions"] == 2
    assert not app.invoke("status")["running"]
    log.update(backup_receipts=4, stopped=True, latest=[60, 100], previous_best=[100, 60],
               report_score_after_resubmission=100, submitted=2, reports_saved=1,
               other_downloads_denied=True, previous_student_cookies_rejected=True,
               gradebook=gradebook, draft_identical_both_switches=True, ide_revocation_preserved=True,
               checked_exports=["latest", "best"])
