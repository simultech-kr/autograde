"""Portable course content check for stopped Ubuntu installations.

The caller checks ownership, aliases and stability with relocation.index before
and after this audit. The signed-off backup and offline rehearsal remain
necessary for the other stores, permissions, closures and receipt ordering.
"""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat


_REQUIRED = ("admin_courses", "platform_students", "platform_enrollments", "bundle_assignment_releases")
_COURSE_TABLES = _REQUIRED + (
    "admin_student_profiles", "admin_course_privacy_archives", "admin_course_deletions",
    "student_accounts", "student_course_registrations", "student_course_eligibility", "student_privacy_consents",
    "google_student_links", "google_roster_students", "google_classrooms", "google_classroom_students",
    "platform_assignments", "platform_assignment_acceptances", "bundle_deadline_changes",
    "instructor_assignment_drafts", "instructor_assignment_uploads", "instructor_assignment_deletions",
    "assignment_document_revisions", "python_practice_drafts", "submission_receipts", "submission_results",
    "bundle_submission_receipts", "bundle_submission_results", "course_gradebooks", "course_gradebook_rows",
    "course_gradebook_state",
)
# Mirror deployment_backup._expire_restored_sessions. Expiration dates alone
# cannot prove revocation. The membership and instructor browser schemas are
# created on demand, unlike the core platform tables.
_PLATFORM = {
    "platform_sessions": "revoked_at IS NULL",
    "platform_token_families": "revoked_at IS NULL",
    "platform_refresh_tokens": "state='active'",
    "device_authorizations": "state IN ('pending','approved')",
    "platform_student_activations": "state='issued'",
    "platform_assignment_grants": "state='issued'",
}
_MEMBERSHIP = {"student_membership_tokens": "used_at IS NULL"}
_INSTRUCTOR = {
    "instructor_browser_sessions": "1",
    "instructor_mfa": "pending IS NOT NULL OR pending_expires IS NOT NULL",
}


def _record(digest, *fields):
    # SQLite scalars encode as JSON scalars. BLOBs use a distinct object, so
    # arbitrary text and binary ZIP data cannot share a representation.
    line = json.dumps(fields, ensure_ascii=True, allow_nan=False, separators=(",", ":"),
                      default=lambda blob: {"sha256": hashlib.sha256(blob).hexdigest()})
    digest.update(line.encode("ascii"))
    digest.update(b"\n")


def _files(root, folder, digest):
    # A DB sorts before its sidecars. Only exclude sidecars belonging to
    # actual databases. Students may supply ordinary files named *-wal etc.
    sidecars = set()
    for path in sorted(folder.iterdir()):
        relative = path.relative_to(root).as_posix()
        info = path.lstat()
        if relative in (".operations", "student_roster.csv"):
            continue
        if stat.S_ISDIR(info.st_mode):
            _files(root, path, digest)
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
        if path in sidecars:
            if info.st_size and not path.name.endswith("-shm"):
                raise ValueError
            continue
        if not info.st_size and re.fullmatch(r"\.autograde-platform-service-[a-f0-9]{32}\.lock", relative):
            continue
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError
            if stream.read(16) == b"SQLite format 3\x00":
                sidecars.update(path.with_name(path.name + s) for s in ("-shm", "-wal", "-journal"))
                continue
            stream.seek(0)
            _record(digest, "file", relative, info.st_size, hashlib.file_digest(stream, "sha256").hexdigest())


def _course_rows(db, tables, digest):
    if not set(_REQUIRED) <= tables:
        raise ValueError
    for name in _COURSE_TABLES:
        if name not in tables:
            continue
        # Order by the declared primary key, never rowid, a locale, or a
        # column name interpolated from the input. SQLite streams the index.
        columns = list(db.execute(f"PRAGMA table_info({name})"))
        key = sorted((column[5], column[0] + 1) for column in columns if column[5])
        if not key:
            raise ValueError
        order = ",".join(str(position) for _, position in key)
        _record(digest, "table", name, [column[1] for column in columns])
        for row in db.execute(f"SELECT * FROM {name} ORDER BY {order}"):
            _record(digest, "row", *row)


def _database(path, digest, restored, *, instructor=False):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size:
        raise ValueError
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        if db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",):
            raise ValueError
        tables = {name for name, in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if instructor:
            checks = _INSTRUCTOR if tables & _INSTRUCTOR.keys() else {}
        else:
            _course_rows(db, tables, digest)
            checks = _PLATFORM | (_MEMBERSHIP if tables & _MEMBERSHIP.keys() else {})
        if not checks.keys() <= tables:
            raise ValueError
        _record(digest, "access_schema", path.name, sorted(checks))
        if restored:
            for name, active in checks.items():
                if db.execute(f"SELECT 1 FROM {name} WHERE {active} LIMIT 1").fetchone():
                    raise ValueError


def audit(reference: Path, restored: bool) -> str:
    """Return only a content digest. Never reveal a path, SQL error or private row."""
    try:
        if type(restored) is not bool or not reference.is_absolute() or reference.resolve(strict=True) != reference:
            raise ValueError
        digest = hashlib.sha256(b"autograde-transfer-content-v1\n")
        _files(reference, reference, digest)
        _database(reference / "state.sqlite3", digest, restored)
        identity = reference / "instructor-identities.sqlite3"
        if os.path.lexists(identity):
            _database(identity, digest, restored, instructor=True)
        return digest.hexdigest()
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RuntimeError, AttributeError):
        raise ValueError("transfer_content") from None
