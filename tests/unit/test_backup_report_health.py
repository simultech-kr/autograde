"""Bounded backup checks for report edits independent of formal receipts."""
from contextlib import closing
import json
import sqlite3

import pytest

from autograde import backup_report_health as health, lab_reports, report_git
from autograde.backup_health import SubmissionMonitor


NOW = "2026-12-30T14:35:14Z"
IDENTITY = (313, 111)
SCOPE = "a" * 64


def marker(db, identity=IDENTITY):
    return dict(snapshot_id="snapshot-1", last_success_at=NOW,
                report_stamp=health.report_stamp(db, identity, "snapshot-1", NOW))


def seed(db):
    lab_reports.initialize(db)
    db.execute("INSERT INTO lab_report_templates VALUES(?,?,?,1,1,?,?,?)",
               ("private-course", "assignment", "release", "private prompt", "private actor", NOW))
    commit = report_git.write(db, SCOPE, {"report.md": b"private body"}, parent=None,
                              timestamp=NOW, message="Save report v1")
    db.execute("INSERT INTO lab_report_revisions VALUES(?,?,?,1,1,1,?,?,?,?)",
               ("private-course", "assignment", "release", SCOPE, commit, NOW, "private content"))
    db.commit()
    return commit


@pytest.fixture
def history():
    with closing(sqlite3.connect(":memory:")) as db:
        seed(db)
        yield db


@pytest.mark.parametrize("query", [
    "UPDATE lab_report_templates SET enabled=0",
    "UPDATE lab_report_templates SET blocks_json='revised prompt'",
    "UPDATE lab_report_revisions SET template_version=2",
    "UPDATE lab_report_revisions SET student_id=2",
    "UPDATE lab_report_revisions SET content_id='changed content'",
    "DELETE FROM lab_report_revisions",
    "DELETE FROM lab_report_templates",
    "DELETE FROM lab_report_objects",
])
def test_edits_and_removals_even_with_no_new_submission(history, query):
    saved = marker(history)
    assert health.changes(history, saved, IDENTITY) == "same"
    history.execute(query)
    assert health.changes(history, saved, IDENTITY) == "changed"
    assert history.in_transaction
    history.rollback()
    assert health.changes(history, saved, IDENTITY) == "same"


def test_real_git_object_body_not_just_oid_or_size(history, monkeypatch):
    saved = marker(history)
    oid, data = history.execute("SELECT oid,compressed FROM lab_report_objects LIMIT 1").fetchone()
    monkeypatch.setattr(report_git.zlib, "decompressobj", lambda *_: pytest.fail("decompressed a student's object"))
    replacement = data[:-1] + bytes([data[-1] ^ 1])
    history.execute("UPDATE lab_report_objects SET compressed=? WHERE oid=?", (replacement, oid))
    assert health.changes(history, saved, IDENTITY) == "changed"
    assert oid not in json.dumps(saved)


def test_legacy_and_absent_tables_never_cover_new_or_lost_work():
    with closing(sqlite3.connect(":memory:")) as db:
        absent = marker(db)
        assert health.changes(db, {}, IDENTITY) is None
        assert health.changes(db, absent, IDENTITY) is None
        lab_reports.initialize(db)
        empty = marker(db)
        assert health.changes(db, absent, IDENTITY) is None
        assert health.changes(db, empty, IDENTITY) is None
        assert health.changes(db, {}, IDENTITY) is None
        assert health.changes(db, {"report_stamp": None}, IDENTITY) == "unknown"
        seed(db)
        saved = marker(db)
        assert health.changes(db, {}, IDENTITY) == "unknown"
        for old in (empty, absent):
            assert health.changes(db, old, IDENTITY) == "changed"
        for table in ("lab_report_templates", "lab_report_revisions", "lab_report_objects"):
            db.execute("DROP TABLE " + table)
            assert health.changes(db, saved, IDENTITY) == "unknown"
            assert health.changes(db, empty, IDENTITY) == "unknown"


@pytest.mark.parametrize("field, replacement", [
    ("snapshot_id", "snapshot-2"), ("last_success_at", "changed"),
    ("report_stamp", None), ("report_stamp", "unavailable"), ("report_stamp", []),
    ("report_stamp", ["empty", "f"*64]), ("report_stamp", [[], "no proof"]),
])
def test_bad_or_unbound_marker_is_never_current(history, field, replacement):
    saved = marker(history)
    assert health.changes(history, saved, (313, 112)) == "unknown"
    assert health.changes(history, saved, None) == "unknown"
    saved[field] = replacement
    assert health.changes(history, saved, IDENTITY) == "unknown"


@pytest.mark.parametrize("limit", ["MAX_ROWS", "MAX_BYTES", "MAX_RECORD_BYTES", "SCAN_SECONDS"])
def test_exhaustion_does_not_turn_into_empty_or_break_the_read_transaction(history, monkeypatch, limit):
    saved = marker(history)
    history.execute("BEGIN")
    with monkeypatch.context() as patch:
        patch.setattr(health, limit, -1 if limit == "SCAN_SECONDS" else 1)
        assert health.changes(history, saved, IDENTITY) == "unknown"
        unavailable = marker(history)
        assert unavailable["report_stamp"] == "unavailable"
    assert history.in_transaction
    assert health.changes(history, saved, IDENTITY) == "same"
    for table in ("lab_report_templates", "lab_report_revisions", "lab_report_objects"):
        history.execute("DELETE FROM " + table)
    assert health.changes(history, unavailable, IDENTITY) == "unknown"
    assert health.changes(history, saved, IDENTITY) == "changed"


@pytest.mark.parametrize("value", ["''", "X''", "zeroblob(2097152+4097)"])
def test_invalid_blob_and_sqlite_length_limit(history, value):
    saved = marker(history)
    history.execute("UPDATE lab_report_objects SET compressed=" + value)
    limit = history.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) if hasattr(history, "getlimit") else None
    assert health.changes(history, saved, IDENTITY) == "unknown"
    if limit:
        assert history.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) == limit
        history.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024)
        assert health.changes(history, saved, IDENTITY) == "unknown"
        assert history.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) == 1024


def test_wal_commit_cannot_reuse_or_poison_digest(tmp_path, monkeypatch):
    path = tmp_path / "state.sqlite3"
    monitor = SubmissionMonitor()
    with closing(sqlite3.connect(path)) as writer, closing(sqlite3.connect(path)) as reader:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        commit = seed(writer)
        key = monitor.snapshot_key(tmp_path)
        identity = key[0][:2]
        saved = marker(writer, identity)

        def observe(before):
            return health.changes(reader, saved, identity, monitor=monitor, root=tmp_path, before=before)

        assert observe(key) == "same"
        assert monitor.reports == (key, saved["report_stamp"][0])
        assert all(word not in json.dumps([vars(monitor), saved]) for word in ("private", SCOPE, commit))
        with monkeypatch.context() as patch:
            patch.setattr(health, "_digest", lambda *_: pytest.fail("stable cache ignored"))
            assert observe(key) == "same"
            saved["snapshot_id"] = "other"
            assert observe(key) == "unknown"
            saved["snapshot_id"] = "snapshot-1"
        reader.execute("BEGIN")
        reader.execute("SELECT enabled FROM lab_report_templates").fetchone()
        writer.execute("UPDATE lab_report_templates SET enabled=0")
        writer.commit()
        assert observe(key) == "same" and reader.in_transaction
        assert monitor.reports[0] == key
        reader.rollback()
        current = monitor.snapshot_key(tmp_path)
        assert current != key and observe(current) == "changed"
        assert monitor.reports[0] == current


def test_commit_during_scan_is_not_cached(history, monkeypatch):
    monitor = SubmissionMonitor()
    first, second = ("old",), ("new",)
    boundaries = iter([first, second])
    monkeypatch.setattr(monitor, "snapshot_key", lambda *_: next(boundaries))
    assert health.changes(history, marker(history), IDENTITY, monitor=monitor, before=first) == "same"
    assert getattr(monitor, "reports", None) is None
