"""Keep an offline restore from reinstating superseded instructor access."""
from __future__ import annotations

import hmac
import os
from pathlib import Path
import sqlite3
import stat

from .backup_integrity import SnapshotCheckError, _offline, _tables
from .instructor_identity import APPLICATION_ID
from .settings import AppPaths


def _incomplete():
    return SnapshotCheckError("instructor_reference_incomplete",
                              "교수자 인증 자료를 대조할 수 없습니다. 같은 설치의 전체 계정 DB와 인증 키 사본을 확인하세요.")


def _mismatch():
    return SnapshotCheckError("instructor_authority_mismatch",
                              "교수자 계정·권한 또는 인증 수단이 변경되었습니다. 변경을 반영한 백업을 사용하세요.")


def _secret(path, minimum, maximum):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not minimum <= info.st_size <= maximum:
        raise _incomplete()
    return path.read_bytes()


def _authority(path):
    # Browser tables are optional on older Basic-only installations. If browser
    # auth was set up, an incomplete copy cannot prove that a code is unused.
    with _offline(path) as db:
        tables = _tables(db)
        browser = {"instructor_mfa", "instructor_recovery_codes", "instructor_browser_sessions",
                   "instructor_factor_failures"}
        if (db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or db.execute("PRAGMA user_version").fetchone()[0] != 1
                or not {"instructors", "instructor_grants"} <= tables
                or (browser & tables and not browser <= tables)
                or db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()):
            raise _incomplete()
        # Session traffic and audit rows do not change access. A recovery code
        # can be consumed without advancing the instructor's revision.
        rows = tuple(tuple(row) for row in db.execute(
            "SELECT user_id,username,password_hash,active,role,revision FROM instructors ORDER BY user_id"))
        grants = tuple(tuple(row) for row in db.execute(
            "SELECT user_id,course_key FROM instructor_grants ORDER BY user_id,course_key"))
        roles = ()
        if "instructor_access_roles" in tables:
            roles = tuple(tuple(row) for row in db.execute(
                "SELECT user_id,role FROM instructor_access_roles ORDER BY user_id"))
        factors, counters, codes = {}, {}, ()
        if "instructor_mfa" in tables:
            for user, secret, last in db.execute(
                    "SELECT user_id,secret,last_counter FROM instructor_mfa WHERE secret IS NOT NULL"):
                if not isinstance(last, int) or last < -1:
                    raise _incomplete()
                factors[user], counters[user] = secret, last
            codes = tuple(tuple(row) for row in db.execute(
                "SELECT user_id,digest FROM instructor_recovery_codes ORDER BY user_id,digest"))
        return (rows, grants, roles, factors, codes), counters


def check_identities(root: Path, previous: Path | None) -> dict[str, int]:
    """Compare an offline reference with the staged backup. Never serialize the counters."""
    if previous is None:
        return {}
    try:
        current_token = AppPaths(previous).platform_instructor_token
        backup_token = AppPaths(root).platform_instructor_token
        if os.path.lexists(current_token) or os.path.lexists(backup_token):
            if not hmac.compare_digest(_secret(current_token, 32, 256), _secret(backup_token, 32, 256)):
                raise _mismatch()
        name = "instructor-identities.sqlite3"
        if not os.path.lexists(previous / name) and not os.path.lexists(root / name):
            return {}
        if not os.path.lexists(previous / name) or not os.path.lexists(root / name):
            raise _incomplete()
        snapshot, _ = _authority(root / name)
        latest, counters = _authority(previous / name)
        if snapshot != latest:
            raise _mismatch()
        if counters and not hmac.compare_digest(_secret(root / "instructor-mfa.key", 32, 32),
                                                _secret(previous / "instructor-mfa.key", 32, 32)):
            raise _mismatch()
        return counters
    except SnapshotCheckError:
        raise
    except (OSError, sqlite3.Error, ValueError):
        raise _incomplete() from None


def expire_pending(db: sqlite3.Connection, counters: dict[str, int]) -> None:
    """Run inside the caller's private restore transaction, never on the reference."""
    if "instructor_mfa" not in _tables(db):
        return
    db.execute("UPDATE instructor_mfa SET pending=NULL,pending_expires=NULL "
               "WHERE pending IS NOT NULL OR pending_expires IS NOT NULL")
    db.executemany("UPDATE instructor_mfa SET last_counter=MAX(last_counter,?) WHERE user_id=?",
                   ((counter, user) for user, counter in counters.items()))
