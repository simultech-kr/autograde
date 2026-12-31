"""One private Mac course with an interrupted receipt across both directions and restore.

The caller owns the rehearsal lease, the fresh installation and its cleanup.
Keep all session, receipt and course identifiers in memory.
"""
from contextlib import closing
from hashlib import sha256
import os
import re
import runpy
import secrets
import sqlite3
import time
from types import SimpleNamespace

import check_grading_live as live
from check_fast_classroom_upgrade import verify_grader
from check_installed_classwork import refuse, trial
from check_operations_live import board
from classwork_course import _guard
from field_recovery_session import interrupted, verify_history
from scripts.portal_update import interruptions_release as release


def _submit(app, endpoint, api, task, artifact):
    """Drop only the disposable portal's private socket alias after validating the exercise."""
    link, socket, stamp = endpoint
    assert link == app.stage / "check.sock" and link.is_symlink() and link.readlink() == socket
    body = artifact.path.read_bytes()
    assert artifact.digest == "sha256:" + sha256(body).hexdigest()
    link.unlink()
    try:
        reply = api.request(f"/v1/assignments/{task}/submissions", archive=body,
                            idempotency_key=secrets.token_hex(16), expected=(202,))
        accepted = reply["submission"]
        sid = accepted["submission_id"]
        assert not reply["replayed"] and re.fullmatch(r"bsub_[A-Za-z0-9_-]{24}", sid)
        assert accepted["assignment_id"] == task and accepted["source_sha256"] == artifact.digest
        failure = interrupted(api, sid)
    finally:
        assert os.path.samestat(socket.stat(), stamp) and not os.path.lexists(link)
        link.symlink_to(socket)
    verify_grader("macos-arm64", app.env, app.stage)
    assert accepted["received_at"] == failure["received_at"] and failure["updated_at"]
    return sid, failure["received_at"], failure["updated_at"]


def _database(app, ctx, *, published=False):
    """Compare the complete immutable receipt and the retry audit only while stopped."""
    _guard(app)
    assert app.invoke("status")["running"] is False
    trial.update._fingerprint(app.root)
    database = app.root / "data/state.sqlite3"
    assert database.resolve(strict=True) == database
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT MAX(version) FROM platform_schema_migrations").fetchone() == (29,)
        receipt, = db.execute("SELECT * FROM bundle_submission_receipts")
        bound, = db.execute("""
            SELECT t.receipt_id,t.submission_id,t.course_key,t.assignment_id,t.source_digest,t.received_at
              FROM bundle_submission_receipts t
              JOIN bundle_submission_requests r
                USING (submission_id,student_id,assignment_id,source_digest,received_at,source_size_bytes)
        """)
        assert bound[0] and bound[1:] == (ctx.sid, ctx.course, ctx.task, ctx.digest, ctx.received)
        if ctx.receipt is None:
            assert not published
            ctx.receipt = receipt
        assert receipt == ctx.receipt
        request, = db.execute("SELECT state,failure_code,updated_at FROM bundle_submission_requests")
        retries = db.execute("SELECT * FROM bundle_grading_retries").fetchall()
        results = db.execute("SELECT * FROM bundle_submission_results").fetchall()
        if not published:
            assert request == ("infra_failed", "sandbox_execution_failed", ctx.failed)
            assert not retries and not results
            return
        assert len(retries) == len(results) == 1
        assert db.execute("SELECT failure_at FROM bundle_grading_retries").fetchone() == (ctx.failed,)
        if ctx.published is None:
            ctx.published = (request, retries, results)
        assert ctx.published == (request, retries, results)
    live.audit(app, ctx.course, ctx.task, ctx.sid, ctx.digest, stopped=True)


def _snapshot(app, ctx, *, published=False):
    _database(app, ctx, published=published)
    archive = app.backup(0, receipts=1)
    proof = app.invoke("rehearse-restore", *archive, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    checks = proof["checks"]
    assert checks["submission_receipts"] == 1 and checks["submission_history_compared"] is True
    assert not {"report_templates", "report_revisions", "report_history_compared"}.intersection(checks)
    for key in ("receipts", "results", "published"):
        n = int(key == "receipts" or published)
        assert proof["submission_comparison"][key] == dict(backup=n, reference=n, missing=0, extra=0, changed=0)
    app.log["comparisons"].append(dict(receipts=1, offline_match=True, report_assigned=False, restored=False))
    return archive


def _waiting(demo, ctx, seat, teacher):
    api = seat.client
    request = api.request(f"/v1/submissions/{ctx.sid}")["submission"]
    assert request["state"] == "infra_failed" and request["failure"]["code"] == "sandbox_execution_failed"
    assert request["received_at"] == ctx.received and request["updated_at"] == ctx.failed
    assert request["submission_id"] == ctx.sid and request["source_sha256"] == ctx.digest
    assert "result" not in api.request(f"/v1/submissions/{ctx.sid}/result", expected=(404,))
    body = api.request(f"/v1/submissions/{ctx.sid}/source")
    assert "sha256:" + sha256(body).hexdigest() == ctx.digest
    view = seat.portal.request(f"/student/api/course/{ctx.course}/assignments/{ctx.task}")["result"]
    latest, = view["overview"]["latest"]
    assert latest["submission_id"] == ctx.sid and latest["code_version"] == ctx.digest
    assert latest["grading_interrupted"] is True and latest["score"] is latest["published_at"] is None
    assert ctx.detail.encode() in teacher.request(ctx.base + "/submissions/interrupted")
    page = teacher.request(ctx.detail)
    assert "0점으로 처리되지 않았습니다".encode() in page and "이 접수로 채점 복구".encode() in page
    assert demo["field"](page, "failure_at") == ctx.failed
    return dict(csrf=demo["field"](page, "csrf"), failure_at=ctx.failed, confirm="yes")


def _open(app, demo, ctx):
    return trial.ide._connect(demo, ctx.starter, app.web, app.api, ctx.course, ctx.student, ctx.pin, ctx.task)


def _revisit(app, ctx, demo, action):
    """Use new sessions on every boot. Only the second upgrade may authorize a retry."""
    _guard(app)
    assert action in ("upgrade", "rollback", "retry", "restored")
    with app.serving():
        teacher, _ = trial.kit._login(demo, app.web, "faculty", ctx.faculty)
        if action != "rollback":
            admin, _ = trial._teacher(demo, ctx.mfa, app.web)
            ctx.mfa.counter = int(time.time()) // 30
            board(app, admin, teacher, ctx.base, ctx.course, ctx.sid, int(action != "restored"))
        seat = _open(app, demo, ctx)
        try:
            if action != "restored":
                form = _waiting(demo, ctx, seat, teacher)
                if action != "retry":
                    return
                verify_grader("macos-arm64", app.env, app.stage)
                assert teacher.request(ctx.detail + "/retry", form=form, expected=(303,)) == ctx.detail
                teacher.request(ctx.detail + "/retry", form=form, expected=(409,))
                result = trial.ide._wait(seat.client, ctx.sid, 0)
                board(app, admin, teacher, ctx.base, ctx.course, ctx.sid, 0)
            else:
                result = seat.client.request(f"/v1/submissions/{ctx.sid}/result")["result"]
            assert ctx.detail.encode() not in teacher.request(ctx.base + "/submissions/interrupted")
            trial.ide._verify(seat, ctx.course, ctx.task, ctx.sid, ctx.digest, 100, None, result, ctx.student)
            verify_history(seat.client, ctx.task, [(ctx.sid, 100, ctx.digest)])
        finally:
            trial.ide._logout(seat)


def exercise(app, args, replace, restore):
    """Keep the failed receipt through a forward, reverse and second forward switch."""
    _guard(app)
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test/work-[a-z0-9_]{8}", str(app.stage))
    assert app.stage.resolve(strict=True) == app.stage and not os.path.lexists(app.root)
    assert app.log["source_commit"] == release.COMMITS[1] and app.log["image"] == args.image == trial.IMAGE
    assert app.log["archive_sha256"] == release.INSTALLERS[args.operator, 1]
    assert not app.log["switches"] and not app.log["comparisons"]
    old = app.manifest
    new = trial.update._manifest(args.target, args.operator, installers=release.INSTALLERS)
    assert old != new
    demo = runpy.run_path(str(trial.ROOT / "scripts/demo_python_class.py"))
    app.install()
    owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
    app.accounts(owner, faculty)
    work = app.source / "src/autograde/workshops/python_bicycle"
    ctx = SimpleNamespace(student=trial.STUDENTS[0], faculty=faculty, receipt=None, published=None,
                          starter={"main.py": (work / "starter/main.py").read_bytes()})
    with live.temporary_endpoint(app) as endpoint, app.serving():
        teacher, ctx.base, ctx.course, seed = trial._owner_enrollment(app, demo, owner, faculty)
        ctx.mfa = SimpleNamespace(owner=owner, seed=seed, counter=int(time.time()) // 30, course=ctx.course)
        ctx.pin = trial.kit.enroll_one(demo, teacher, ctx.course, ctx.student)
        admin = trial.kit._assignment_admin(app.root, args.image)
        ctx.task = demo["publish"](teacher, ctx.base, ctx.course, admin)
        seat = _open(app, demo, ctx)
        try:
            bundles = trial.kit.BundleStore(app.stage / "client")
            bundle = demo["_submission_bundle"](bundles, (work / "instructor/solution.py").read_bytes())
            ctx.digest = bundle.digest
            ctx.sid, ctx.received, ctx.failed = _submit(app, endpoint, seat.client, ctx.task, bundle)
            ctx.detail = f"{ctx.base}/submissions/{ctx.sid}"
            _waiting(demo, ctx, seat, teacher)
        finally:
            trial.ide._logout(seat)

    current = _snapshot(app, ctx)
    for action, manifest in (("upgrade", new), ("rollback", old), ("retry", new)):
        replace(app, args, manifest, current, rollback=action == "rollback", interrupted=1)
        _database(app, ctx)
        if action == "retry":
            stale = _snapshot(app, ctx)
        _revisit(app, ctx, demo, action)
        if action != "retry":
            current = _snapshot(app, ctx)

    _database(app, ctx, published=True)
    app.invoke("rehearse-restore", *stale, "--compare-data-root", app.root / "data",
               ops=True, denied="submission_history_mismatch")
    refuse(app, args, "rollback", stale)
    # Retire the original failed workspace only inside this isolated drill.
    # Do so before the replacement backup, which inventories the entire data tree.
    _database(app, ctx, published=True)
    live.stage_retained_copy(app.stage)
    final = _snapshot(app, ctx, published=True)
    restore(app, args, final, receipts=1)
    _database(app, ctx, published=True)
    _revisit(app, ctx, demo, "restored")
    _snapshot(app, ctx, published=True)
    assert app.log["unresolved"] == [1, 1, 0, 0] and len(app.log["comparisons"]) == 6
    assert app.invoke("status")["running"] is False
    app.log.update(recovery=dict(same_receipt=True, same_failure=True, earlier_score_absent=True,
                                retry_count=1, duplicate_status=409, teacher_denied=403,
                                stale_backup_rejected=True, restored_score=100, source_verified=True),
                   receipts=1, published=1, retries=1, restored_to_new_install=True, stopped=True,
                   synthetic_result=100)
