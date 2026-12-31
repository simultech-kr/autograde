"""Take one bounded snapshot. Never initialize a store, open a student archive or retry work."""
from contextlib import closing
import re
import sqlite3
import time

from scripts.portal_setup import queue_db as queue
from scripts.portal_setup.queue_db import Failure, require

LIMIT = 1000
BUDGET = ("서버의 전체 채점 시간이 부족해 점수를 기록하지 않았습니다. "
          "제출 기록은 보존되었습니다. 교수자에게 재채점을 요청하세요.")
RECEIPT = re.compile(r"bsub_[A-Za-z0-9._:-]{1,122}")
COURSE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._~-]{0,127}")
_COUNTS = ("waiting", "running", "worker_interrupted", "sandbox_execution_failed",
           "budget_exhausted", "latest", "older", "blocked", "repeated", "graded", "published", "other_failures")
# Only a boolean indicates a budget failure; never fetch any error message. A previous
# retry shares the submission ID and prevents assigning any log line to the new failure.
_REQUEST = """
 SELECT r.submission_id, r.state, r.failure_code, r.failure_message=:budget AS budget,
        EXISTS(SELECT 1 FROM bundle_grading_retries h WHERE h.submission_id=r.submission_id) AS repeated,
        EXISTS(SELECT 1 FROM bundle_grading_retries h WHERE h.submission_id=r.submission_id
               AND h.failure_at=r.updated_at) AS confirmed,
        a.course_key AS course, t.course_key AS receipt_course
 FROM bundle_submission_requests r
 LEFT JOIN bundle_assignment_releases a ON a.assignment_id=r.assignment_id
 LEFT JOIN bundle_submission_receipts t ON t.submission_id=r.submission_id
 WHERE {selector} {scope} LIMIT :cap"""
_UNFINISHED = "r.state IN ('received','accepted','queued','running','infra_failed','assessment_failed')"


def _read(db, course, receipt):
    tables = {r[0] for r in db.execute("SELECT name FROM pragma_table_list WHERE schema='main' AND type='table'")}
    require(queue.TABLES <= tables and db.execute(
        "SELECT MAX(version) FROM platform_schema_migrations").fetchone()[0] == 29, "schema")
    if course:
        require(db.execute("SELECT 1 FROM admin_courses WHERE course_key=?", (course,)).fetchone(), "not_found")
    selector = "r.submission_id=:receipt" if receipt else _UNFINISHED
    scope = "AND (a.course_key=:course OR t.course_key=:course)" if course else ""
    rows = db.execute(_REQUEST.format(selector=selector, scope=scope),
                      dict(course=course, receipt=receipt, budget=BUDGET, cap=LIMIT + 1)).fetchall()
    require(len(rows) <= LIMIT, "limit")
    require(not receipt or len(rows) == 1, "not_found")
    counts = dict.fromkeys(_COUNTS, 0)
    hints = set()
    for row in rows:
        sid, state, code = row["submission_id"], row["state"], row["failure_code"]
        require(isinstance(sid, str) and 0 < len(sid) <= 127 and row["course"]
                and row["receipt_course"] in (None, row["course"])
                and course in (None, row["course"]), "mismatch")
        require(code != "submission_receipt_missing", "mismatch")
        if state in ("infra_failed", "assessment_failed", "received", "rejected") and (
                state != "infra_failed" or code not in queue.INTERRUPT):
            counts["other_failures"] += 1
            continue
        # Use the established receipt, release, answer digest, publication and
        # newer-attempt comparisons; the old observer's schema-28 gate stays intact.
        detail = db.execute(queue._DETAIL, (sid,)).fetchone()
        require(detail is not None and detail["state"] == state, "mismatch")
        same = bool(detail["same"] and detail["receipt_id"])
        if state in ("graded", "published"):
            require(same and detail["same_result"] and detail["result_id"] and not code
                    and (bool(detail["published_at"]) if state == "published" else detail["published_at"] is None),
                    "mismatch")
            counts[state] += 1
            continue
        require(detail["matched"] is None, "mismatch")
        if state in ("accepted", "queued", "running"):
            require(same and not code, "mismatch")
            counts["running" if state == "running" else "waiting"] += 1
            continue
        require(state == "infra_failed" and code in queue.INTERRUPT and detail["updated_at"], "mismatch")
        counts[code] += 1
        counts["repeated"] += row["repeated"]
        runner = detail["runner_image"]
        valid = (same and detail["available"] and not row["confirmed"] and isinstance(runner, str)
                 and len(runner) <= 512 and "/" in runner and queue._RUNNER.fullmatch(runner))
        counts[("older" if detail["newer"] else "latest") if valid else "blocked"] += 1
        if code == "sandbox_execution_failed":
            if row["budget"]:
                counts["budget_exhausted"] += 1
            elif same and not row["repeated"]:
                hints.add(sid)
    return counts, hints


def sample(path, course=None, receipt=None):
    require(course is None or COURSE.fullmatch(course), "arguments")
    require(receipt is None or RECEIPT.fullmatch(receipt), "arguments")
    try:
        before = queue.identity(path)
        # A live installation may have committed WAL frames. Never use immutable=1.
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None,
                                     timeout=0.4)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA temp_store=MEMORY")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1 << 20)
            db.row_factory = sqlite3.Row
            deadline = time.monotonic() + 2
            db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            db.execute("BEGIN")
            result = _read(db, course, receipt)
            db.rollback()
        require(queue.identity(path) == before, "changed")
        return result
    except (OSError, sqlite3.Error, ValueError, OverflowError) as exc:
        code = getattr(exc, "sqlite_errorcode", None)
        if code == sqlite3.SQLITE_INTERRUPT:
            raise Failure("limit") from None
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Failure("busy") from None
        raise Failure("database") from None
