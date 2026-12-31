"""Synthetic course for the installed 29 → 29 classwork switch.

Only the host harness installs, starts, stops, backs up and restores the servers.
Keep the context in memory. Only the small dictionaries returned by stopped,
after, finish and restored may be copied to the public test record.
"""
from base64 import urlsafe_b64encode
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
import time
from types import SimpleNamespace

import check_installed_deadlines as previous
from autograde.domain import utc_iso

kit, trial, classroom = previous.kit, previous.trial, previous.classroom
STUDENTS = previous.STUDENTS
AUTHOR, PEER = STUDENTS
NOTE = "합성 장비 점검 시간 추가"
DRAFT = "두 번째 학생의 첫 제출에서 발생한 요금 차이를 기록했다."


def _guard(app):
    if (not __debug__ or not app.stage.is_absolute() or app.root != app.stage / "server"
            or not all(re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", srv.public_base_url)
                       for srv in (app.web, app.api))):
        raise ValueError("Use the isolated synthetic classroom over loopback HTTPS")


def before(demo, app, args):
    """Seed two public grades, two private report revisions and an individual extension."""
    _guard(app)
    teacher, base, course, seed = trial._owner_enrollment(app, demo, args.owner, args.faculty)
    mfa = SimpleNamespace(owner=args.owner, seed=seed, counter=int(time.time()) // 30, course=course)
    pins = {s: kit.enroll_one(demo, teacher, course, s) for s in STUDENTS}
    common = datetime.now(timezone.utc).replace(second=0, microsecond=0) + timedelta(days=1)
    personal = common + timedelta(minutes=45)
    task = demo["publish"](teacher, base, course, kit._assignment_admin(app.root, args.image),
                           due_at=common.isoformat())
    trial.seat_publications.publish(app, demo, teacher, base, course, task, STUDENTS)
    book = trial.grades._views(app, demo, course, pins, 1)
    bundles = kit.BundleStore(app.stage / "client")
    attempts = {s: [] for s in STUDENTS}
    classroom._submissions(demo, app, course, task, pins, attempts, bundles)
    state = trial.records.create(demo, app, course, task, AUTHOR, pins[AUTHOR], attempts[AUTHOR][0][0])
    classroom._assignment(teacher, base, task)
    previous._extend(demo, teacher, base, task, personal)
    previous._deadlines(demo, app, course, task, pins, common, personal)
    stale, _ = trial.ide._login(demo, app.web, AUTHOR, pins[AUTHOR])
    return SimpleNamespace(course=course, task=task, detail=base + "/assignments/" + task,
                           base=base, pins=pins, mfa=mfa, faculty=args.faculty, bundles=bundles,
                           common=common, extensions=[(personal, previous.NOTE)], attempts=attempts,
                           revisions={}, migration=None, peer=None, author=state, book=book, stale=stale)


def _peer(demo, app, ctx, *, save=False):
    """Link the peer's first 60-point attempt, even when a later attempt scores 100."""
    student, csrf = trial.ide._login(demo, app.web, PEER, ctx.pins[PEER])
    path = f"/student/api/course/{ctx.course}/assignments/{ctx.task}/report"
    sid = ctx.attempts[PEER][0][0]
    try:
        def report(action, **fields):
            return classroom.reports._report(student, csrf, path, action, **fields)

        current = report("load")
        assert current["student_key"] == PEER and current["assignment_id"] == ctx.task
        if save:
            assert ctx.peer is None and not current["history"] and not current["head"] and current["editable"]
            block, = current["blocks"]
            assert block["title"] == trial.seat_publications.REPORT_TITLE and not block["markdown"]
            block.update(markdown=DRAFT, evidence=dict(kind="submission", submission_id=sid))
            raw = json.dumps([block], ensure_ascii=False).encode()
            saved = report("save", base="", template_version=str(current["template_version"]),
                           blocks=urlsafe_b64encode(raw).decode().rstrip("="))
            current = report("load")
            assert current["head"] == saved["head"] == saved["commit"]
        head, = current["history"]
        assert head["version"] == 1 and head["commit"] == current["commit"] == current["head"]
        block, = current["blocks"]
        link = block["evidence"]
        assert block["markdown"] == DRAFT and link["submission_id"] == sid and link["score"] == 60
        assert report("source", submission_id=sid)["evidence"] == link
        other = student.request(path, expected=(404,), form=dict(
            csrf=csrf, action="source", submission_id=ctx.attempts[AUTHOR][0][0]))
        assert other["error"]["code"] == "report_not_found"
        record = current["head"], trial.records._fingerprint([current["history"], current["blocks"]])
        if save:
            ctx.peer = record
        assert record == ctx.peer
    finally:
        student.request("/student/api/logout", form={"csrf": csrf})


def _instructor(teacher, ctx):
    history = teacher.request(ctx.detail + "/student-deadlines")
    assert all(note.encode() in history for _, note in ctx.extensions)
    if ctx.peer is None:
        classroom._assignment(teacher, ctx.base, ctx.task)
        return
    path = ctx.detail + "/reports"
    rows = classroom.reports._roster(teacher, path, "submitted", set(STUDENTS), saved=2, submitted=2)
    links = re.findall(r'href="(' + re.escape(path) + r'/[1-9]\d*\?progress=submitted)"', rows)
    assert len(set(links)) == len(links) == 2 and DRAFT not in rows
    pages = [teacher.request(link).decode() for link in links]
    for version, text, score in ((2, "경계값은 첫 제출 코드에서 확인했다.", 100), (1, DRAFT, 60)):
        page, = [p for p in pages if text in p]
        assert f"작성본 버전 {version}" in page and f"공식 제출본 · 버전 1 · {score} / 100점" in page


def _verify(demo, app, teacher, ctx, *, submit=False):
    classroom._submissions(demo, app, ctx.course, ctx.task, ctx.pins, ctx.attempts,
                           ctx.bundles if submit else None)
    _instructor(teacher, ctx)
    assert trial.grades._views(app, demo, ctx.course, ctx.pins, 1) == ctx.book
    trial.records.verify(demo, app, ctx.course, ctx.task, AUTHOR, ctx.pins[AUTHOR], ctx.author)
    if ctx.peer:
        _peer(demo, app, ctx)
    if len(ctx.attempts[AUTHOR]) == 2:
        trial.update.verify_exports(teacher, ctx.course, ctx.task, ctx.attempts)
    return dict(receipts=sum(map(len, ctx.attempts.values())), report_revisions=2 + int(bool(ctx.peer)),
                deadline_grants=len(ctx.extensions), gradebook_preserved=True, withdrawn_consent_preserved=True,
                personal_material_verified=True, report_evidence_preserved=True, other_downloads_denied=True)


def _monitor(admin, *, changed):
    """Wait through the operations cache. No submission or publication may explain the alert."""
    label = "백업 이후 실습 보고서 양식·저장 이력 · " + ("변경 있음" if changed else "변경 없음")
    until = time.monotonic() + 40
    while True:
        report = admin.request(trial.readiness.STATUS + "/status")
        card, = [c for c in report["checks"] if c["id"] == "backup"]
        if label in card["details"]:
            break
        assert time.monotonic() < until, "Timed out waiting for the backup report comparison"
        time.sleep(1)
    assert "백업 이후 정식 제출 기록 · 접수 0건 · 채점 0건 · 공개 0건" in card["details"]
    assert "백업 이후 성적표·개인 자료·시험지·과제 마감 · 변경 없음" in card["details"]
    assert card["state"] == ("warning" if changed else "ok")
    if changed:
        assert "실습 보고서" in card["summary"] and card["actions"]
    assert all(t not in json.dumps(card, ensure_ascii=False) for t in (DRAFT, previous.NOTE, NOTE, *STUDENTS))


def after(demo, app, ctx, *, split=False):
    """Start with a fresh target backup. Optionally pause after changing only the report."""
    _guard(app)
    assert ctx.stale.request("/student/api/session", expected=(401,))["error"]["code"] == "login_required"
    admin, _ = trial._teacher(demo, ctx.mfa, app.web)
    teacher, _ = kit._login(demo, app.web, "faculty", ctx.faculty)
    trial.readiness._check(app, demo, admin, teacher, ctx.base)
    preserved = _verify(demo, app, teacher, ctx)
    _monitor(admin, changed=False)
    _peer(demo, app, ctx, save=True)
    _monitor(admin, changed=True)
    _instructor(teacher, ctx)
    result = dict(preserved=preserved, previous_student_cookies_rejected=True, readiness_checked=True,
                  report_only_warning=True, submission_delta=0, report_revisions=3, receipts=2)
    if split:
        return result
    return {**result, **_finish(demo, app, teacher, ctx)}


def _finish(demo, app, teacher, ctx):
    assert ctx.peer and len(ctx.extensions) == 1 and all(len(v) == 1 for v in ctx.attempts.values())
    detail = teacher.request(ctx.detail)
    assert "개인 마감 남음 · 1명".encode() in detail and b'name="confirm_extensions"' in detail
    assert previous.NOTE.encode() not in detail
    form = dict(csrf=demo["field"](detail, "csrf"), confirm="yes", confirm_extensions="yes",
                extension_review=demo["field"](detail, "extension_review"))
    path = ctx.detail + "/student-deadlines"
    personal = ctx.common + timedelta(minutes=75)
    fields = dict(csrf=demo["field"](teacher.request(path), "csrf"), student_key=AUTHOR,
                  reason=NOTE, confirm="yes", due_at=personal.astimezone(previous.KST).strftime("%Y-%m-%dT%H:%M"))
    assert teacher.request(path, form=fields, expected=(303,)) == path + "#deadline-history"
    ctx.extensions.append((personal, NOTE))
    teacher.request(ctx.detail + "/archive", form=form, expected=(409,))
    previous._deadlines(demo, app, ctx.course, ctx.task, ctx.pins, ctx.common, personal)
    result = _verify(demo, app, teacher, ctx, submit=True)
    return dict(result, stale_archive_rejected=True, deadline_students_checked=2, previous_best=[100, 60],
                latest=[60, 100], checked_exports=["latest", "best"])


def finish(demo, app, ctx):
    """Complete the split exercise, even after a stop/restore between the two phases."""
    _guard(app)
    teacher, _ = kit._login(demo, app.web, "faculty", ctx.faculty)
    return _finish(demo, app, teacher, ctx)


def restored(demo, app, ctx):
    """Read course data after restore or rollback without issuing new claims, grades or saves."""
    _guard(app)
    teacher, _ = kit._login(demo, app.web, "faculty", ctx.faculty)
    return _verify(demo, app, teacher, ctx)


def stopped(app, ctx):
    """Verify immutable migration, deadline, receipt and report rows across switches."""
    _guard(app)
    trial.update._fingerprint(app.root)
    file = app.root / "data/state.sqlite3"
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        versions = db.execute("SELECT version FROM platform_schema_migrations ORDER BY version")
        assert [v for v, in versions] == list(range(1, 30))
        migration = db.execute("SELECT * FROM platform_schema_migrations WHERE version=29").fetchone()
        if ctx.migration is None:
            ctx.migration = migration
        assert migration == ctx.migration
        assert db.execute("SELECT due_at FROM bundle_assignment_releases WHERE assignment_id=?",
                          (ctx.task,)).fetchall() == [(utc_iso(ctx.common),)]
        grants = db.execute("""SELECT s.student_key,d.assignment_id,d.old_due_at,d.new_due_at,d.reason
                               FROM bundle_student_deadline_changes d
                               JOIN platform_students s ON s.id=d.student_id ORDER BY d.id""").fetchall()
        prior = ctx.common
        for (personal, note), row in zip(ctx.extensions, grants, strict=True):
            assert row == (AUTHOR, ctx.task, utc_iso(prior), utc_iso(personal), note)
            prior = personal
        rows = db.execute("""SELECT s.student_key,r.submission_id,r.due_at
                             FROM bundle_submission_receipts r JOIN platform_students s ON s.id=r.student_id
                             WHERE r.assignment_id=?""", (ctx.task,)).fetchall()
        expected = [(student, row[0], utc_iso(prior if i and student == AUTHOR else ctx.common))
                    for student in STUDENTS for i, row in enumerate(ctx.attempts[student])]
        assert sorted(rows) == sorted(expected)
        revisions = db.execute("""SELECT s.student_key,r.version,r.commit_id,r.content_id,r.saved_at
                                  FROM lab_report_revisions r JOIN platform_students s ON s.id=r.student_id
                                  WHERE r.assignment_id=?""", (ctx.task,)).fetchall()
        current = {(s, v): (commit, content, saved) for s, v, commit, content, saved in revisions}
        assert len(revisions) == len(current) == 2 + int(bool(ctx.peer))
        assert (AUTHOR, 1) in current and (AUTHOR, 2) in current
        if ctx.peer:
            assert current[PEER, 1][0] == ctx.peer[0]
        assert ctx.revisions.items() <= current.items()
        ctx.revisions = current
    return dict(schema=29, migration_verified=True, integrity_checked=True, receipts=len(rows),
                report_revisions=len(revisions), deadline_grants=len(grants))
