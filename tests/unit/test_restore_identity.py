"""Restore with an offline copy of the latest instructor accounts."""
from contextlib import closing
import hashlib
import secrets
import shutil
import sqlite3

import pytest

from autograde import deployment_backup as backup
from autograde.backup_integrity import SnapshotCheckError
from autograde.course_admin import CourseAdminService
from autograde.instructor_identity import InstructorIdentityStore
from autograde.instructor_sessions import totp
from autograde.platform_auth import create_or_load_auth_secret, create_or_load_instructor_token
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore
from autograde.restore_identity import check_identities, expire_pending
from autograde.settings import AppPaths


@pytest.fixture
def school(tmp_path):
    paths = AppPaths(tmp_path / "school").ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    CourseAdminService(PlatformStateStore(paths.database))
    store = InstructorIdentityStore(paths.root / "instructor-identities.sqlite3", browser_auth=True)
    store.initialize()
    password = secrets.token_hex(18)
    store.create("owner", "관리자", "admin", password)
    store.create("teacher", "교수자", "instructor", password)
    store.set_grant("teacher", "come2201", allowed=True)
    store.check_ready()
    store.browser.clock = lambda: 1800000000
    return paths, store, password


def enrolled(store, password):
    auth = store.browser
    token, _ = auth.login("owner", password)
    seed = auth.begin_enrollment(token)
    _session, codes = auth.finish_enrollment(token, totp(seed, 60000000))
    return seed, codes


def snapshot(paths):
    directory = paths.root.parent / "backups"
    directory.mkdir(mode=0o700)
    return backup.create_snapshot(paths, directory)


def preserve(paths):
    return paths.root.rename(paths.root.with_name("preserved"))


@pytest.mark.parametrize("change", ["disabled", "password", "course", "mfa_reset", "recovery_used"])
def test_authority_rollback_blocked_before_publishing_data(school, change):
    paths, store, password = school
    seed, codes = enrolled(store, password)
    old = snapshot(paths)
    if change == "disabled":
        store.set_active("teacher", False)
    elif change == "password":
        store.set_password("owner", secrets.token_hex(20))
    elif change == "course":
        store.set_grant("teacher", "come2201", allowed=False)
    elif change == "mfa_reset":
        store.browser.revoke("owner", reset_mfa=True)
    else:
        assert store.browser.login("owner", password, codes[0])[1] == "full"
    previous = preserve(paths)
    for call, args in ((backup.rehearse_restore, []), (backup.restore_snapshot, [paths.root])):
        with pytest.raises(SnapshotCheckError) as exc:
            call(old["archive"], *args, sha256=old["sha256"], compare_data_root=previous)
        assert exc.value.code == "instructor_authority_mismatch"
        assert not any(secret in str(exc.value) for secret in (password, seed, codes[0], "teacher", "owner"))
        assert not paths.root.exists()


def test_later_totp_use_preserved_and_pending_setup_discarded(school):
    paths, store, password = school
    seed, _ = enrolled(store, password)
    teacher_session, _ = store.browser.login("teacher", password)
    pending = store.browser.begin_enrollment(teacher_session)
    old = snapshot(paths)
    store.browser.clock = lambda: 1800000030
    used = totp(seed, 60000001)
    assert store.browser.login("owner", password, used)[1] == "full"
    previous = preserve(paths)
    reference = previous / store.path.name
    original = hashlib.sha256(reference.read_bytes()).digest()
    restored = backup.restore_snapshot(old["archive"], paths.root, sha256=old["sha256"], compare_data_root=previous)
    assert hashlib.sha256(reference.read_bytes()).digest() == original
    assert "ins_" not in str(restored["checks"]) and "60000001" not in str(restored["checks"])
    fresh = InstructorIdentityStore(store.path, browser_auth=True)
    fresh.check_ready()
    auth = fresh.browser
    # Exclude the next time step while checking the consumed value. Adjacent
    # TOTP steps can occasionally produce the same six digits.
    auth.clock = lambda: 1800000000
    with pytest.raises(PlatformAPIError):
        auth.login("owner", password, used)
    auth.clock = lambda: 1800000060
    assert auth.login("owner", password, totp(seed, 60000002))[1] == "full"
    session, _ = auth.login("teacher", password)
    assert auth.begin_enrollment(session) != pending


def test_current_snapshot_keeps_unused_recovery_codes_but_not_consumed_one(school):
    paths, store, password = school
    _, codes = enrolled(store, password)
    assert store.browser.login("owner", password, codes[0])[1] == "full"
    current = snapshot(paths)
    previous = preserve(paths)
    backup.restore_snapshot(current["archive"], paths.root, sha256=current["sha256"], compare_data_root=previous)
    restored = InstructorIdentityStore(store.path, browser_auth=True)
    restored.check_ready()
    with pytest.raises(PlatformAPIError):
        restored.browser.login("owner", password, codes[0])
    assert restored.browser.login("owner", password, codes[1])[1] == "full"


def test_read_only_role_change_detected_even_at_same_revision(school):
    paths, store, _ = school
    previous = paths.root.with_name("previous")
    previous.mkdir()
    reference = previous / store.path.name
    shutil.copyfile(store.path, reference)
    with closing(sqlite3.connect(reference)) as db, db:
        db.execute("INSERT INTO instructor_access_roles SELECT user_id, 'assistant' FROM instructors "
                   "WHERE username='teacher'")
    with pytest.raises(SnapshotCheckError) as exc:
        check_identities(paths.root, previous)
    assert exc.value.code == "instructor_authority_mismatch"


def test_counter_never_decreases_or_commits_caller_transaction(school):
    _, store, password = school
    enrolled(store, password)
    with closing(sqlite3.connect(store.path)) as db, db:
        uid = db.execute("SELECT user_id FROM instructor_mfa").fetchone()[0]
        expire_pending(db, {uid: 1})
        assert db.in_transaction
        assert db.execute("SELECT last_counter FROM instructor_mfa").fetchone()[0] == 60000000


@pytest.mark.parametrize("bad", ["missing", "schema", "wrong_app", "malformed"])
def test_incomplete_current_database_cannot_authorize_restoration(school, bad):
    paths, store, _ = school
    previous = paths.root.with_name("copy")
    previous.mkdir()
    db_file = previous / store.path.name
    if bad == "malformed":
        db_file.write_bytes(b"not a database")
    elif bad != "missing":
        shutil.copyfile(store.path, db_file)
        with closing(sqlite3.connect(db_file)) as db, db:
            db.execute("DROP TABLE instructor_recovery_codes" if bad == "schema" else "PRAGMA application_id=0")
    with pytest.raises(SnapshotCheckError) as exc:
        check_identities(paths.root, previous)
    assert exc.value.code == "instructor_reference_incomplete"


def test_shared_token_rotation_and_basic_only_accounts(tmp_path):
    root, previous = tmp_path / "snapshot", tmp_path / "previous"
    for p in (root, previous):
        p.mkdir()
    assert check_identities(root, previous) == {}
    store = InstructorIdentityStore(root / "instructor-identities.sqlite3")
    store.initialize()
    store.create("owner", "관리자", "admin", secrets.token_hex(20))
    shutil.copyfile(store.path, previous / store.path.name)
    assert check_identities(root, previous) == {}
    for path in (root, previous):
        create_or_load_instructor_token(AppPaths(path).platform_instructor_token)
    with pytest.raises(SnapshotCheckError) as exc:
        check_identities(root, previous)
    assert exc.value.code == "instructor_authority_mismatch"
    assert check_identities(root, None) == {}
