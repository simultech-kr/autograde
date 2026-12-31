"""An archived course must also disappear from unused space on live SQLite pages."""
from contextlib import contextmanager
import sqlite3
import tarfile

import pytest

from autograde import course_privacy_archive
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths

ERASE = "synthetic-private-archive-marker"
KEEP = "synthetic-active-course-marker"


@pytest.fixture
def split_page(tmp_path):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database, busy_timeout_ms=100)
    courses = CourseAdminService(state)
    backups = tmp_path / "offline"
    backups.mkdir(mode=0o700)

    # Simulate a previously deployed SQLite build with secure_delete OFF.
    # Each record fits on its own leaf; together they force a root split.
    # The former leaf is repurposed as an interior page, with a stale copy
    # of the first record in the unused area. No raw database edits.
    with state._connection() as db:
        db.execute("PRAGMA secure_delete=OFF")
        size = db.execute("PRAGMA page_size").fetchone()[0]
        db.executemany("""INSERT INTO admin_enrollment_audit
                          (course_key,student_key,action,actor,reason,created_at)
                          VALUES (?,?,'add','teacher',?,'2026-09-01T00:00:00Z')""",
                       [("come2201", ERASE, "A" * (size * 2 // 3)), ("come3105", KEEP, "B" * (size // 2))])
        assert db.execute("SELECT COUNT(*) FROM admin_enrollment_audit WHERE student_key=?", (ERASE,)).fetchone()[0] == 1
    assert paths.database.read_bytes().count(ERASE.encode()) >= 2
    return paths, courses, backups


def assert_clean(school):
    paths, courses, backups = school
    with courses.state._connection() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        rows = db.execute("SELECT id,course_key,student_key FROM admin_enrollment_audit ORDER BY id")
        assert [tuple(row) for row in rows] == [(2, "come3105", KEEP)]
    for file in paths.root.glob("state.sqlite3*"):
        assert ERASE.encode() not in file.read_bytes(), file.name
    snapshot = create_snapshot(paths, backups)
    with tarfile.open(snapshot["archive"], "r:gz") as archive:
        raw = archive.extractfile("data/state.sqlite3").read()
        assert KEEP.encode() in raw and ERASE.encode() not in raw


@pytest.mark.parametrize("operation", ["archive", "delete"])
def test_legacy_leaf_fragment_is_removed_before_backup(split_page, operation):
    _, courses, _ = split_page
    if operation == "archive":
        courses.set_status("come2201", "archived")
        status = courses.archive_status("come2201")
    else:
        review = courses.deletion_preview("come2201")
        status = courses.delete_course("come2201", confirm_course="come2201", expected_state=review["expected_state"])
    assert status["cleanup_status"] == "complete"
    assert_clean(split_page)


def test_failed_rebuild_leaves_durable_cleanup_and_blocks_backup_until_retry(split_page, monkeypatch):
    paths, courses, backups = split_page
    connect = courses.state._connection

    @contextmanager
    def deny_rebuild():
        with connect() as db:
            # VACUUM needs an internal ATTACH. Reject that step, but leave
            # logical deletion, ordinary writes and WAL checkpoints available.
            db.set_authorizer(lambda action, *_: sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_ATTACH
                              else sqlite3.SQLITE_OK)
            try:
                yield db
            finally:
                db.set_authorizer(None)

    with monkeypatch.context() as fault:
        fault.setattr(courses.state, "_connection", deny_rebuild)
        courses.set_status("come2201", "archived")
    status = courses.archive_status("come2201")
    assert status["cleanup_status"] == "pending" and "database_checkpoint" in status["pending_tasks"]
    with connect() as db:
        assert not db.execute("SELECT 1 FROM admin_enrollment_audit WHERE student_key=?", (ERASE,)).fetchone()
        assert db.execute("SELECT 1 FROM admin_enrollment_audit WHERE student_key=?", (KEEP,)).fetchone()
    assert ERASE.encode() in paths.database.read_bytes()
    with pytest.raises(SnapshotCheckError) as error:
        create_snapshot(paths, backups)
    assert error.value.code == "cleanup_pending" and not list(backups.iterdir())
    restarted = CourseAdminService(PlatformStateStore(paths.database))
    assert restarted.archive_status("come2201")["cleanup_status"] == "pending"
    course_privacy_archive.finish_cleanup(restarted, "come2201")
    assert restarted.archive_status("come2201")["cleanup_status"] == "complete"
    assert_clean(split_page)


def test_old_reader_prevents_false_completion_until_wal_is_truncated(split_page):
    _, courses, _ = split_page
    with courses.state._connection() as reader:
        reader.execute("BEGIN")
        old_row = "SELECT 1 FROM admin_enrollment_audit WHERE student_key=?"
        assert reader.execute(old_row, (ERASE,)).fetchone()
        courses.set_status("come2201", "archived")
        assert reader.execute(old_row, (ERASE,)).fetchone()
        assert courses.archive_status("come2201")["cleanup_status"] == "pending"
        reader.rollback()
    course_privacy_archive.finish_cleanup(courses, "come2201")
    assert courses.archive_status("come2201")["cleanup_status"] == "complete"
    assert_clean(split_page)
