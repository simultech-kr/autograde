"""The installed application validates a backup without restoring over live state."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import runpy
import sqlite3

import pytest

from autograde.course_admin import CourseAdminService
from autograde.deployment_backup import create_snapshot
from autograde.operations import SeatRegistry
from autograde.platform_auth import create_or_load_auth_secret
from autograde.platform_bundle import BundleStore
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/deploy/upgrade_backup.py"
check = runpy.run_path(str(SCRIPT))["main"]
RELEASE = "internal-release-A"


@pytest.fixture
def site(tmp_path):
    root = tmp_path.resolve() / "school"
    paths = AppPaths(root / "data").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    (root / "pilot.csv").write_text("key,value\ndata_root,data\ninstructor_next_course_keys,come2201\n")
    source = tmp_path / "work"
    source.mkdir()
    (source / "main.py").write_text("print('제출')\n")
    bundle = BundleStore(paths.bundles).create_from_directory(source, kind="submission")
    # Additional SQLite database with a different journal mode and no special
    # handling by restore. A change here must still invalidate the backup.
    with closing(sqlite3.connect(paths.root / "results.db")) as db, db:
        db.execute("CREATE TABLE results(score INTEGER)")
        db.execute("INSERT INTO results VALUES(60)")
    dest = tmp_path / "backups"
    dest.mkdir()

    def backup():
        return create_snapshot(paths, dest, config=root / "pilot.csv", release_id=RELEASE)

    return root, courses, bundle.path, backup


def _inventory(root):
    return {path.relative_to(root): (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).digest())
            if path.is_file() else None for path in root.rglob("*")}


def _run(root, receipt, capsys, *, release=RELEASE, error=None):
    before = _inventory(root)
    result = check(["--root", str(root), "--backup", receipt["archive"], "--backup-sha256", receipt["sha256"],
                    "--release-id", release])
    output = capsys.readouterr()
    assert _inventory(root) == before
    assert not output.err and all(value not in output.out for value in
                                  (str(root), receipt["archive"], release, "come2201", "results.db"))
    reply = json.loads(output.out)
    if error:
        assert result != 0 and not reply["verified"] and reply["code"] == error, reply
    else:
        assert result == 0, reply
        assert reply == {"verified": True, "snapshot_id": receipt["snapshot_id"],
                         "files": receipt["files"], "databases": receipt["databases"]}


def test_only_latest_verified_archive_for_current_release_and_absolute_root(site, capsys):
    root, _, _, backup = site
    first = backup()
    _run(root, first, capsys)
    _run(root, first, capsys, release="other-release", error="backup_installation_mismatch")
    _run(root, dict(first, sha256="a" * 64), capsys, error="backup_digest_mismatch")
    second = backup()
    _run(root, first, capsys, error="backup_not_latest")
    _run(root, second, capsys)
    moved = root.rename(root.with_name("different-installation"))
    _run(moved, second, capsys, error="backup_installation_mismatch")


@pytest.mark.parametrize("change", ["bundle", "mode", "grade", "config", "additional", "missing", "empty-directory"])
def test_verified_marker_cannot_override_a_changed_snapshot(site, change, capsys):
    root, _, artifact, backup = site
    receipt = backup()
    if change == "bundle":
        before = artifact.stat()
        original = artifact.read_bytes()
        artifact.chmod(0o600)
        artifact.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
        artifact.chmod(before.st_mode & 0o777)
        os.utime(artifact, ns=(before.st_atime_ns, before.st_mtime_ns))
    elif change == "mode":
        artifact.chmod(0o700)
    elif change == "grade":
        with closing(sqlite3.connect(root / "data/results.db")) as db, db:
            db.execute("UPDATE results SET score=80")
    elif change == "config":
        (root / "pilot.csv").write_text("key,value\ndata_root,data\ninstructor_next_course_keys,come9999\n")
    elif change == "additional":
        (root / "data/new.py").write_text("print(1)")
    elif change == "missing":
        artifact.parent.chmod(0o700)
        artifact.unlink()
    else:
        (root / "data/workspaces/new").mkdir()
    _run(root, receipt, capsys, error="backup_not_current")


def test_no_recovery_of_archived_data_or_superseded_seat_keys(site, capsys):
    root, courses, _, backup = site
    receipt = backup()
    courses.set_status("come2201", "archived")
    _run(root, receipt, capsys, error="restore_would_revive_data")
    seats = SeatRegistry(root / "data")
    seats.register("synthetic-seat", "실습 좌석")
    latest = backup()
    _run(root, latest, capsys)
    seats.revoke("synthetic-seat")
    _run(root, latest, capsys, error="seat_authority_mismatch")


def test_failed_attempt_and_unsafe_references_stop_upgrade_without_printing_paths(site, capsys):
    root, _, artifact, backup = site
    receipt = backup()
    status = root / "data/.operations/backup-status.json"
    status.write_text(json.dumps({"status": "failed", "snapshot_id": receipt["snapshot_id"]}))
    _run(root, receipt, capsys, error="backup_not_latest")
    status.write_text(json.dumps({"status": "verified", "snapshot_id": receipt["snapshot_id"]}))
    os.link(artifact, root.parent / "link")
    _run(root, receipt, capsys, error="backup_check_failed")


def test_uncheckpointed_database_never_passes_an_immutable_read(site, capsys):
    root, _, _, backup = site
    receipt = backup()
    (root / "data/results.db-wal").write_bytes(b"uncheckpointed")
    _run(root, receipt, capsys, error="offline_database_required")
