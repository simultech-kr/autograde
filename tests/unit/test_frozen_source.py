"""Offline .61 issuance must stop on source drift, even changes hidden by a rehearsal."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sqlite3
import tarfile

import pytest

from scripts.portal_setup import frozen_source as frozen

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX operator")
SID = "20210923T021859Z-123456789abc"
MARKER = "data/.operations/backup-status.json"
NAME = "data/instructor-identities.sqlite3"
SECRET = "private-test-login"


@pytest.fixture
def setup(tmp_path):
    root = tmp_path.resolve() / "server"
    for name in (".", "run", "data", "data/.operations", "data/ide", "data/ide/archives"):
        (root / name).mkdir(mode=0o700)
    for name in ("installation.json", "deployment.json", "pilot.csv", "run/supervisor.lock", MARKER):
        (root / name).touch(mode=0o600)
    (root / MARKER).write_text(json.dumps(dict(
        snapshot_id=SID, status="verified", error_code=None, closure_stamp="empty",
        attempted_at="2021-09-23T02:19:00Z", last_success_at="2021-09-23T02:18:59Z")))
    (root / "data/state.sqlite3").write_bytes(b"test")
    (root / "data/ide/archives/answer.zip").write_bytes(b"unchanged")
    with closing(sqlite3.connect(root / NAME)) as db, db:
        db.executescript("""
            PRAGMA application_id=0x41474944;
            PRAGMA user_version=1;
            CREATE TABLE instructor_mfa(user_id TEXT PRIMARY KEY, last_counter INTEGER);
            INSERT INTO instructor_mfa VALUES ('first',-1);
        """)
        db.execute("INSERT INTO instructor_mfa VALUES (?,?)", (SECRET, 17))
    archive = root.parent / "backup.tar.gz"
    with tarfile.open(archive, "w:gz") as package:
        package.add(root / NAME, arcname=NAME)
    archive.chmod(0o600)
    return root, archive, sha256(archive.read_bytes()).hexdigest()


def test_unmodified_evidence_under_real_supervisor_lock(setup):
    import fcntl

    root, archive, digest = setup
    with (root / "run/supervisor.lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = frozen.capture(root, SID, digest)
        # A sqlite3 read-only connection can leave these artifacts behind.
        (root / "data/state.sqlite3-wal").touch()
        (root / "data/state.sqlite3-shm").write_bytes(b"read-only index")
        frozen.compare_counters(root, archive, digest)
        assert frozen.capture(root, SID, digest) == before
        assert str(root) not in repr(before) and SECRET not in repr(before)


@pytest.mark.parametrize("name", ["pilot.csv", "installation.json", "run/supervisor.lock",
                                  "data/state.sqlite3", NAME, "data/ide/archives/answer.zip",
                                  "data/ide/archives/state.sqlite3-shm", "data/ide/index.json"])
def test_source_replacement_changes_stamp(setup, name):
    root, _, digest = setup
    path = root / name
    before = frozen.capture(root, SID, digest)
    candidate = root / "temporary"
    candidate.write_bytes(path.read_bytes() if path.exists() else b"changed")
    candidate.chmod(0o600)
    candidate.replace(path)
    assert frozen.capture(root, SID, digest) != before


@pytest.mark.parametrize("changed", [dict(status="running"), dict(status="failed"),
                                     dict(snapshot_id="20260923T021859Z-aaaaaaaaaaaa"),
                                     dict(error_code="io_error"), dict(closure_stamp=""),
                                     dict(attempted_at="2020-01-01T00:00:00Z")])
def test_incomplete_or_different_backup_does_not_issue(setup, changed):
    root, _, digest = setup
    path = root / MARKER
    path.write_text(json.dumps(json.loads(path.read_bytes()) | changed))
    with pytest.raises(ValueError):
        frozen.capture(root, SID, digest)


@pytest.mark.parametrize("bad", ["link", "directory-link", "hardlink", "fifo", "run/control.sock",
                                 "run/upgrade.json", "data/state.sqlite3-wal", NAME + "-journal"])
def test_link_sidecar_writer_or_service_is_refused(setup, bad):
    root, archive, digest = setup
    path = root / "data/ide" / SECRET
    if bad == "link":
        path.symlink_to(archive)
    elif bad == "directory-link":
        path.symlink_to(root.parent, target_is_directory=True)
    elif bad == "hardlink":
        path.hardlink_to(archive)
    elif bad == "fifo":
        os.mkfifo(path)
    else:
        (root / bad).write_bytes(b"pending")
    with pytest.raises(ValueError) as exc:
        frozen.capture(root, SID, digest)
    assert SECRET not in str(exc.value) and str(root) not in str(exc.value)


def test_live_direct_worker_blocks_issuance(setup):
    import fcntl

    root, _, digest = setup
    path = root / "data" / (".autograde-platform-service-" + "a"*32 + ".lock")
    with path.open("xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(ValueError):
            frozen.capture(root, SID, digest)
    frozen.capture(root, SID, digest)


@pytest.mark.parametrize("change", ["UPDATE instructor_mfa SET last_counter=18",
                                    "UPDATE instructor_mfa SET last_counter=-2",
                                    "DELETE FROM instructor_mfa",
                                    "INSERT INTO instructor_mfa VALUES('new',1)",
                                    "DROP TABLE instructor_mfa", "PRAGMA application_id=0"])
def test_disallow_mfa_replay_or_partial_identity_store(setup, change):
    root, archive, digest = setup
    with closing(sqlite3.connect(root / NAME)) as db, db:
        db.execute(change)
    with pytest.raises(ValueError) as exc:
        frozen.compare_counters(root, archive, digest)
    assert SECRET not in str(exc.value) and str(root) not in str(exc.value)


def test_counter_check_revalidates_archive_digest_and_rejects_missing_table(setup):
    root, archive, digest = setup
    with pytest.raises(ValueError):
        frozen.compare_counters(root, archive, "0" * 64)
    with tarfile.open(archive, "w:gz") as package:
        package.add(root / NAME, arcname="other")
    with pytest.raises(ValueError):
        frozen.compare_counters(root, archive, sha256(archive.read_bytes()).hexdigest())


def test_actual_rehearsal_merges_newer_counter_but_archive_is_not_safe_to_seal(setup):
    from autograde.closure_history import issue_history
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import create_snapshot, rehearse_restore
    from autograde.instructor_identity import InstructorIdentityStore
    from autograde.instructor_sessions import totp
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root, _, _ = setup
    paths = AppPaths(root / "data").ensure()
    paths.database.unlink()
    (root / NAME).unlink()
    create_or_load_auth_secret(paths.platform_auth_secret)
    CourseAdminService(PlatformStateStore(paths.database))
    store = InstructorIdentityStore(root / NAME, browser_auth=True)
    store.initialize()
    password = secrets.token_hex(18)
    store.create("owner", "관리자", "admin", password)
    store.check_ready()
    auth = store.browser
    auth.clock = lambda: 1800000000
    token, _ = auth.login("owner", password)
    seed = auth.begin_enrollment(token)
    auth.finish_enrollment(token, totp(seed, 60000000))

    selected = create_snapshot(paths, root.parent)
    archive, digest, sid = Path(selected["archive"]), selected["sha256"], selected["snapshot_id"]
    before = frozen.capture(root, sid, digest)
    issue_history(paths)
    assert rehearse_restore(archive, sha256=digest, compare_data_root=paths.root)["offline_checks_passed"]
    frozen.compare_counters(root, archive, digest)
    assert frozen.capture(root, sid, digest) == before

    auth.clock = lambda: 1800000030
    auth.login("owner", password, totp(seed, 60000001))
    assert rehearse_restore(archive, sha256=digest, compare_data_root=paths.root)["offline_checks_passed"]
    with pytest.raises(ValueError):
        frozen.compare_counters(root, archive, digest)
