"""A published record can change with no new submission and no new file count."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from autograde import backup_health as health, backup_publication_health as live, deployment_backup as vault
from autograde.course_gradebook import CourseGradebook
from autograde.exam_papers import ExamPaperService
from autograde.operations import OperationsService
from autograde.student_materials import StudentMaterialService
from test_restore_students_publications import (  # noqa: F401
    COURSE, LATER, NOW, OTHER, PDF, STUDENT, _grades, _release, excel, portal,
)


def observe(paths, expected, *, monitor=None):
    monitor = monitor or health.SubmissionMonitor()
    before = monitor.snapshot_key(paths.root)
    with closing(sqlite3.connect(paths.database.as_uri() + "?mode=ro", uri=True)) as db:
        result = health.observe(paths.root, db, datetime.now(timezone.utc), monitor=monitor, before=before)
    assert result["coverage"] == expected
    assert health.recent(result) is (expected == "current")
    if expected.startswith("publication_"):
        assert result["publication_changes"] == expected.removeprefix("publication_")
    return result


def private(*values):
    output = json.dumps(values, ensure_ascii=False)
    for value in (COURSE, STUDENT, OTHER, "Synthetic title", "Private instructions", "synthetic.xlsx", "기말"):
        assert value not in output


def test_grade_publication_and_withdrawal_including_between_two_observations(portal, monkeypatch):
    paths, state, _, backups = portal
    staged = []
    stamp = vault.publication_stamp

    def check(db, *args):
        path = Path(db.execute("PRAGMA database_list").fetchone()[2])
        assert path != paths.database and path.is_relative_to(backups.resolve())
        staged.append(path)
        return stamp(db, *args)

    monkeypatch.setattr(vault, "publication_stamp", check)
    vault.create_snapshot(paths, backups)
    books = CourseGradebook(state)
    draft = books.import_workbook(COURSE, excel([["학번", "기말"], [STUDENT, 65]]), "synthetic.xlsx")
    assert "publication_changes" not in observe(paths, "current")
    book = books.publish(COURSE, draft["draft_id"], draft["revision"])
    observe(paths, "publication_changed")
    books.hide(COURSE, book["draft_id"], book["revision"])
    observe(paths, "publication_changed")
    vault.create_snapshot(paths, backups)
    assert observe(paths, "current")["publication_changes"] == "same"
    current = _grades(books, 73)
    observe(paths, "publication_changed")
    vault.create_snapshot(paths, backups)
    books.hide(COURSE, current["draft_id"], current["revision"])
    ops = OperationsService(paths)
    report = ops.snapshot(force=True)
    assert "backup_attention" in report["alerts"]
    assert report["backup"]["coverage"] == "publication_changed"
    assert len(staged) == 3 and all(not path.exists() for path in staged)
    private(report["backup"], ops.diagnostics()["backup"], health.read_marker(paths.root), health.ISSUES)


@pytest.mark.parametrize("sql", [
    "UPDATE course_gradebook_rows SET values_json='{}'",
    "UPDATE course_gradebook_rows SET student_id=NULL",
    "UPDATE course_gradebooks SET selected_json='[]'",
    "UPDATE course_gradebook_state SET publication_id=NULL",
    "UPDATE platform_enrollments SET active=0",
])
def test_gradebook_same_cardinality_is_not_an_unchanged_publication(portal, sql):
    paths, state, _, backups = portal
    _grades(CourseGradebook(state), 74)
    vault.create_snapshot(paths, backups)
    assert observe(paths, "current")["publication_changes"] == "same"
    with state._write() as db:
        db.execute(sql)
    observe(paths, "publication_changed")


@pytest.mark.parametrize("change", ["replace", "add", "remove", "edit", "archive", "edition"])
def test_personal_distributions_ignore_downloads_but_cover_payload_and_recipients(portal, change):
    paths, state, student, backups = portal
    materials = StudentMaterialService(state, paths.root / "student-materials", clock=lambda: NOW)
    vault.create_snapshot(paths, backups)
    release = _release(materials)
    key = release["material_id"]
    options = dict(revision=release["revision"], actor="teacher")
    observe(paths, "publication_changed")
    vault.create_snapshot(paths, backups)
    assert materials.download(COURSE, key, student.student_id).read_bytes() == PDF
    assert observe(paths, "current")["publication_changes"] == "same"
    if change == "archive":
        materials.archive(COURSE, key, **options)
    elif change == "remove":
        materials.remove_recipient(COURSE, key, student.student_id, **options)
    elif change == "replace":
        materials.upload(COURSE, key, data=PDF.replace(b"private", b"changed"), filename=STUDENT + ".pdf", **options)
    elif change == "add":
        materials.upload(COURSE, key, data=PDF, filename=OTHER + ".pdf", **options)
    elif change == "edit":
        materials.update(COURSE, key, title=release["title"], instructions="changed", opens_at=NOW,
                         closes_at=LATER, **options)
    else:
        draft = materials.create_revision(COURSE, key, change_note="replacement", **options)
        materials.publish(COURSE, draft["material_id"], revision=draft["revision"], actor="teacher")
    private(observe(paths, "publication_changed"), health.read_marker(paths.root))
    vault.create_snapshot(paths, backups)
    assert observe(paths, "current")["publication_changes"] == "same"


@pytest.mark.parametrize("change", ["archive", "roster"])
def test_exam_approval_withdrawal_and_effective_roster(portal, change):
    paths, state, student, backups = portal
    service = ExamPaperService(state, paths.root / "exam-papers", clock=lambda: NOW)
    vault.create_snapshot(paths, backups)
    paper = _release(service, exam=True)
    observe(paths, "publication_changed")
    vault.create_snapshot(paths, backups)
    service.create(COURSE, title="Unpublished", opens_at=NOW, closes_at=LATER, actor="teacher")
    assert service.download(COURSE, paper["paper_id"], student.student_id).read_bytes() == PDF
    assert observe(paths, "current")["publication_changes"] == "same"
    if change == "archive":
        service.archive(COURSE, paper["paper_id"], revision=paper["revision"], actor="teacher")
    else:
        with state._write() as db:
            db.execute("UPDATE platform_students SET active=0 WHERE id=?", (student.student_id,))
    private(observe(paths, "publication_changed"), health.read_marker(paths.root))


def test_legacy_empty_tampered_and_unreadable_markers(portal):
    paths, state, _, backups = portal
    marker = paths.root / ".operations/backup-status.json"
    vault.create_snapshot(paths, backups)
    old = health.read_marker(paths.root)
    old.pop("publication_stamp")
    marker.write_text(json.dumps(old))
    assert "publication_changes" not in observe(paths, "current")
    _grades(CourseGradebook(state), 84)
    observe(paths, "publication_unknown")
    vault.create_snapshot(paths, backups)
    saved = health.read_marker(paths.root)
    reader = health.SubmissionMonitor()
    observe(paths, "current", monitor=reader)
    private(vars(reader))
    for bad in (None, {}, "synthetic.xlsx", saved["publication_stamp"][:1], ["empty", "0" * 64]):
        marker.write_text(json.dumps(saved | dict(publication_stamp=bad)))
        private(observe(paths, "publication_unknown", monitor=reader))
    with state._connection() as db:
        for field, replacement in (("snapshot_id", "different"), ("last_success_at", "now")):
            assert live.changes(db, saved | {field: replacement}, reader.snapshot_key(paths.root)[0][:2]) == "unknown"
        assert live.changes(db, saved, (1, 2)) == "unknown"
    marker.write_text(json.dumps(saved))
    with state._write() as db:
        db.execute("DROP TABLE course_gradebook_rows")
    observe(paths, "publication_unknown", monitor=reader)


@pytest.mark.parametrize("budget", ["MAX_ROWS", "MAX_BYTES", "MAX_RECORD_BYTES", "SCAN_SECONDS"])
def test_bounded_incomplete_scan_cannot_invalidate_archive_or_claim_currency(portal, monkeypatch, budget):
    paths, state, _, backups = portal
    _grades(CourseGradebook(state), 85)
    vault.create_snapshot(paths, backups)
    with monkeypatch.context() as limits:
        limits.setattr(live, budget, -1 if budget == "SCAN_SECONDS" else 0)
        observe(paths, "publication_unknown")
        snapshot = vault.create_snapshot(paths, backups)
        assert vault.verify_snapshot(snapshot["archive"], sha256=snapshot["sha256"])
    observe(paths, "publication_unknown")
    vault.create_snapshot(paths, backups)
    observe(paths, "current")


def test_wal_read_snapshot_and_cached_digest_do_not_cross_commits(portal, monkeypatch):
    paths, state, _, backups = portal
    book = _grades(CourseGradebook(state), 85)
    vault.create_snapshot(paths, backups)
    monitor = health.SubmissionMonitor()
    with closing(sqlite3.connect(paths.database)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        observe(paths, "current", monitor=monitor)
        with monkeypatch.context() as cached:
            cached.setattr(live, "_digest", lambda *_: pytest.fail("unchanged DB was rescanned"))
            observe(paths, "current", monitor=monitor)
        before = monitor.snapshot_key(paths.root)
        db.execute("BEGIN")
        db.execute("SELECT COUNT(*) FROM course_gradebooks").fetchone()
        CourseGradebook(state).hide(COURSE, book["draft_id"], book["revision"])
        prior = health.observe(paths.root, db, datetime.now(timezone.utc), monitor=monitor, before=before)
        assert prior["publication_changes"] == "same" and db.in_transaction
        db.rollback()
        observe(paths, "publication_changed", monitor=monitor)


def test_oversized_record_is_unknown_and_does_not_change_other_db_reads(portal):
    paths, state, _, backups = portal
    _grades(CourseGradebook(state), 83)
    vault.create_snapshot(paths, backups)
    with state._write() as db:
        db.execute("UPDATE course_gradebook_rows SET values_json=?", ("x" * (live.MAX_RECORD_BYTES + 1),))
    with state._connection() as db:
        limit = db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) if hasattr(db, "getlimit") else None
        result = health.observe(paths.root, db, datetime.now(timezone.utc))
        assert result["coverage"] == "publication_unknown"
        if limit is not None:
            assert db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) == limit
        assert len(db.execute("SELECT values_json FROM course_gradebook_rows").fetchone()[0]) > live.MAX_RECORD_BYTES


def test_existing_alert_precedence(portal, monkeypatch):
    paths, state, _, backups = portal
    vault.create_snapshot(paths, backups)
    _grades(CourseGradebook(state), 41)
    monkeypatch.setattr(health, "rubric_changes", lambda *_: "changed")
    assert observe(paths, "rubric_changed")["publication_changes"] == "changed"
    monkeypatch.setattr(health, "ide_changes", lambda *_: {"extensions": "unknown"})
    assert observe(paths, "ide_unknown")["publication_changes"] == "changed"
    with state._connection() as db:
        expired = health.observe(paths.root, db, datetime.now(timezone.utc) + timedelta(days=2))
        assert expired["coverage"] == "expired"
