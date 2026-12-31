"""A reserve must retain the exact stopped tree and reject pending SQLite transactions."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import shutil
import sqlite3

import pytest

from autograde import closure_history
from autograde.backup_integrity import SnapshotCheckError
from autograde.platform_auth import create_or_load_auth_secret
from autograde.settings import AppPaths
from scripts.portal_installer.stopped_closure import issue


def inventory(folder):
    return {p.relative_to(folder): (p.stat().st_ino, p.stat().st_mtime_ns,
                                   sha256(p.read_bytes()).digest() if p.is_file() else None)
            for p in folder.rglob("*")}


@pytest.fixture
def school(tmp_path):
    paths = AppPaths(tmp_path.resolve() / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    with closing(sqlite3.connect(paths.database)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        db.executescript("""
            CREATE TABLE admin_courses(course_key TEXT);
            CREATE TABLE admin_course_privacy_archives(course_key TEXT, cleanup_status TEXT, job_id TEXT);
            CREATE TABLE admin_course_deletions(course_key TEXT, cleanup_status TEXT, job_id TEXT);
            INSERT INTO admin_course_deletions VALUES ('course-private', 'complete', 'closed-job');
        """)
    return paths


def test_stopped_export_matches_live_format_without_mutating_source(school, tmp_path):
    output = tmp_path / "closure.json"
    twin = AppPaths(tmp_path.resolve() / "twin")
    shutil.copytree(school.root, twin.root)
    expected, info = closure_history.issue_history(twin)
    before = inventory(school.root)
    assert not any(p.name.endswith(("-wal", "-shm")) for p in before)
    assert issue(school, output) == info
    assert output.read_bytes() == expected and info["closures"] == 1
    assert b"closed-job" not in expected and b"course-private" not in expected
    assert output.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        issue(school, output)
    assert inventory(school.root) == before


def test_uncheckpointed_closure_is_never_lost(school, tmp_path):
    with closing(sqlite3.connect(school.database)) as db:
        db.execute("INSERT INTO admin_course_deletions VALUES ('other', 'complete', 'job')")
        db.commit()
        output = tmp_path / "closure.json"
        # The running-server exporter must continue to include committed WAL.
        assert closure_history.issue_history(school)[1]["closures"] == 2
        with pytest.raises(SnapshotCheckError, match="WAL"):
            issue(school, output)
        assert not output.exists()
    assert issue(school, output)["closures"] == 2


@pytest.mark.parametrize("reason", ["pending", "schema", "journal", "alias"])
def test_no_receipt_for_incomplete_or_untrusted_data(school, tmp_path, reason):
    output = tmp_path / "closure.json"
    if reason in ("pending", "schema"):
        with closing(sqlite3.connect(school.database)) as db:
            db.execute("DROP TABLE admin_courses" if reason == "schema"
                       else "UPDATE admin_course_deletions SET cleanup_status='pending'")
            db.commit()
    elif reason == "journal":
        Path(str(school.database) + "-journal").write_bytes(b"active")
    else:
        Path(str(school.database) + "-wal").symlink_to(output)
    with pytest.raises((SnapshotCheckError, ValueError)):
        issue(school, output)
    assert not output.exists()
