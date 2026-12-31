"""Bounded read of the .62 grading queue. Never import or initialize a live store."""
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import os
import re
import sqlite3
import stat
import time


LIMIT = 1000
INTERRUPT = ("worker_interrupted", "sandbox_execution_failed")
TABLES = frozenset(("platform_schema_migrations", "admin_courses", "bundle_assignment_releases",
                    "instructor_assignment_deletions", "bundle_submission_requests",
                    "bundle_submission_receipts", "bundle_submission_results",
                    "bundle_grading_retries", "platform_students"))
# Match the immutable runner reference accepted by grading_recovery._details.
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = rf"{_LABEL}(?:\.{_LABEL})*(?::[0-9]{{1,5}})?"
_PART = r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*"
_RUNNER = re.compile(rf"(?:{_DOMAIN}/)?{_PART}(?:/{_PART})*@sha256:[0-9A-Fa-f]{{64}}")


class Failure(Exception):
    """Only a machine-readable, non-identifying reason may leave the observer."""


def require(value, reason="mismatch"):
    if not value:
        raise Failure(reason)


def identity(path):
    """Check live DB and any SQLite neighbours before opening and after closing."""
    parent = path.parent
    meta = parent.lstat()
    require(stat.S_ISDIR(meta.st_mode) and not meta.st_mode & 0o077
            and meta.st_uid == os.geteuid() and parent.resolve(strict=True) == parent, "database")
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            info = path.with_name(path.name + suffix).lstat()
        except FileNotFoundError:
            if suffix:
                continue
            raise Failure("database") from None
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.geteuid()
                and not info.st_mode & 0o022, "database")
        if not suffix:
            require(info.st_size >= 100, "database")
            key = meta.st_dev, meta.st_ino, info.st_dev, info.st_ino
    return key


def _schema(db, course):
    present = {r[0] for r in db.execute("SELECT name FROM pragma_table_list WHERE schema='main' AND type='table'")}
    require(TABLES <= present, "database")
    require(db.execute("SELECT MAX(version) FROM platform_schema_migrations").fetchone()[0] == 28, "database")
    for table, name, columns in (
        ("bundle_submission_requests", "idx_bundle_submission_state", ("state", "received_at", "submission_id")),
        ("bundle_submission_requests", "idx_bundle_submission_student_assignment",
         ("student_id", "assignment_id", "received_at", "submission_id")),
        ("bundle_submission_requests", None, ("submission_id",)),
        ("bundle_submission_receipts", None, ("submission_id",)),
        ("bundle_submission_results", None, ("submission_id",)),
        ("bundle_grading_retries", None, ("submission_id", "failure_at")),
    ):
        indexes = db.execute("SELECT name, [unique] FROM pragma_index_list(?) WHERE partial=0", (table,))
        require(any((idx == name if name else unique) and
                    tuple(r[0] for r in db.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno", (idx,)))
                    == columns for idx, unique in indexes), "database")
    if course is not None:
        require(db.execute("SELECT 1 FROM admin_courses WHERE course_key=?", (course,)).fetchone(), "configuration")


# Only queued/failed work and IDs observed during this process are read. Neither
# grade values nor protected diagnostics, names, code or authentication fields.
_DETAIL = """
SELECT r.state, r.student_id, r.assignment_id, r.received_at, r.source_digest, r.source_size_bytes,
       r.updated_at, r.failure_code, a.course_key, t.receipt_id, t.release_id, t.runner_image,
       t.assessment_digest, t.dataset_digest, t.rubric_version, t.result_policy, t.max_score,
       (t.student_id=r.student_id AND t.assignment_id=r.assignment_id
        AND t.received_at=r.received_at AND t.source_digest=r.source_digest
        AND t.source_size_bytes=r.source_size_bytes AND t.course_key=a.course_key
        AND t.assignment_key=a.assignment_key AND t.release_id=a.release_id AND p.id IS NOT NULL) AS same,
       (c.status='active' AND a.active AND a.ready AND d.assignment_id IS NULL
        AND t.runner_image=a.runner_image AND t.rubric_version=a.rubric_version
        AND t.assessment_path=a.assessment_path AND t.assessment_digest=a.assessment_digest
        AND t.data_path IS a.data_path AND t.dataset_digest=a.dataset_digest
        AND t.result_policy=a.result_policy AND t.max_score=a.max_score) AS available,
       EXISTS(SELECT 1 FROM bundle_submission_requests n
              WHERE n.student_id=r.student_id AND n.assignment_id=r.assignment_id
              AND (n.received_at,n.rowid)>(r.received_at,r.rowid)) AS newer,
       g.submission_id AS matched, g.result_id, g.published_at, g.created_at,
       (g.student_id=r.student_id AND g.source_digest=r.source_digest
        AND g.max_score=t.max_score) AS same_result
FROM bundle_submission_requests r
LEFT JOIN platform_students p ON p.id=r.student_id
LEFT JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
LEFT JOIN admin_courses c ON c.course_key=a.course_key
LEFT JOIN instructor_assignment_deletions d ON d.assignment_id=a.assignment_id
LEFT JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
LEFT JOIN bundle_submission_results g ON g.submission_id=r.submission_id
WHERE r.submission_id=?
"""


def _pending(db, course, cutoff):
    scope = "" if course is None else "AND (a.course_key=:course OR t.course_key=:course)"
    rows = db.execute(f"""
        SELECT r.submission_id, r.state, r.failure_code
        FROM bundle_submission_requests r INDEXED BY idx_bundle_submission_state
        LEFT JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
        LEFT JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
        WHERE r.state IN ('accepted','queued','running','received','infra_failed','assessment_failed')
        AND (r.state IN ('accepted','queued','running') OR r.updated_at>=:cutoff
             OR (r.state='infra_failed' AND r.failure_code IN
                 ('worker_interrupted','sandbox_execution_failed','submission_receipt_missing')))
        {scope} LIMIT :limit""", dict(course=course, cutoff=cutoff, limit=LIMIT + 1))
    other = 0
    pending = set()
    for i, (sid, state, cause) in enumerate(rows):
        require(i < LIMIT, "limit")
        require(isinstance(sid, str) and 0 < len(sid) <= 256 and cause != "submission_receipt_missing")
        if state in ("accepted", "queued", "running") or (state == "infra_failed" and cause in INTERRUPT):
            pending.add(sid)
        else:
            other += 1
    return pending, other


@dataclass(repr=False)
class Attempt:
    key: tuple
    failed: dict = field(default_factory=dict)
    result: tuple | None = None
    published: str | None = None

    def observe(self, db, sid, row, counts):
        state = row["state"]
        interrupted = state == "infra_failed" and row["failure_code"] in INTERRUPT
        current = (row["updated_at"], row["failure_code"]) if interrupted else None
        if interrupted:
            require(bool(current[0]))
            self.failed.setdefault(current, None)
            require(len(self.failed) <= 64, "limit")
        for pair, confirmed in self.failed.items():
            audit = db.execute("""
                SELECT retry_id, requested_at, course_key=? AND failure_code=? AND length(trim(actor_id))>0
                FROM bundle_grading_retries WHERE submission_id=? AND failure_at=?
            """, (row["course_key"], pair[1], sid, pair[0])).fetchone()
            if pair == current:
                require(confirmed is None and audit is None)
            else:
                require(audit and all(audit) and confirmed in (None, tuple(audit)))
                self.failed[pair] = tuple(audit)

        if state in ("graded", "published"):
            result = row["result_id"], row["created_at"]
            published = row["published_at"]
            require(row["same_result"] and all(result) and self.result in (None, result)
                    and (bool(published) if state == "published" else published is None)
                    and self.published in (None, published))
            self.result, self.published = result, published
            return
        require(self.result is None and row["matched"] is None)
        if interrupted:
            runner = row["runner_image"]
            eligible = (row["available"] and isinstance(runner, str) and len(runner) <= 512
                        and "/" in runner and _RUNNER.fullmatch(runner))
            counts[("older" if row["newer"] else "latest") if eligible else "blocked"] += 1
        elif state in ("accepted", "queued", "running"):
            counts["running" if state == "running" else "waiting"] += 1
        else:
            require(state in ("infra_failed", "assessment_failed") and row["failure_code"] != "submission_receipt_missing")


class Observer:
    def __init__(self, course=None):
        self.course = course
        self.attempts = {}
        self.database = None

    def _read(self, db, now):
        _schema(db, self.course)
        cutoff = (now - timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        pending, other = _pending(db, self.course, cutoff)
        ids = pending.union(self.attempts)
        require(len(ids) <= LIMIT, "limit")
        counts = dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=other)
        for sid in ids:
            row = db.execute(_DETAIL, (sid,)).fetchone()
            require(row and row["same"] and row["receipt_id"] and row["course_key"]
                    and self.course in (None, row["course_key"]))
            key = tuple(row[k] for k in ("student_id", "assignment_id", "course_key", "received_at",
                                         "source_digest", "source_size_bytes", "receipt_id", "release_id",
                                         "runner_image", "assessment_digest", "dataset_digest", "rubric_version",
                                         "result_policy", "max_score"))
            attempt = self.attempts.setdefault(sid, Attempt(key))
            require(key == attempt.key)
            attempt.observe(db, sid, row, counts)
        done = sum(a.result is not None for a in self.attempts.values())
        public = sum(a.published is not None for a in self.attempts.values())
        return counts, dict(tracked=len(ids), completed=done, published=public, held=done-public,
                            unresolved=len(ids)-done)

    def sample(self, path, now=None):
        try:
            key = identity(path)
            require(self.database in (None, key), "changed")
            self.database = key
            # Do not use immutable=1 on a live WAL database. Release the snapshot
            # before sleeping, querying the supervisor or consulting the engine.
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.35,
                                         isolation_level=None)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA query_only=ON")
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1 << 20)
                deadline = time.monotonic() + 2
                db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
                db.execute("BEGIN")
                row = self._read(db, now or datetime.now(timezone.utc))
                db.rollback()
            require(identity(path) == key, "changed")
            return row
        except (sqlite3.Error, OSError, ValueError, OverflowError) as exc:
            code = "limit" if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_INTERRUPT else "database"
            raise Failure(code) from None
