"""Bounded freshness warning for the optional private rubric ledger.

Compare immutable registration, approval and assessment metadata. Verification of
the actual student evidence and its receipt belongs to offline recovery checks.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import stat
from time import monotonic

from .rubric_store import RubricStore


MAX_ROWS = 50_000
SCAN_SECONDS = .25
_ABSENT = "absent"
_ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, OverflowError, RecursionError)
# Never read raw documents, evidence, review notes or scores into diagnostics.
_COLUMNS = {
    "rubric_versions": "course_key,rubric_id,version,digest,registered_at,approved_by,approved_at",
    "rubric_assessments": "assessment_id,course_key,submission_id,request_digest,created_at",
    "source_receipts": "course_key,submission_id,assignment_id,source_digest,files_digest",
    "test_evidence_runs": "course_key,submission_id,grading_run_id,rubric_digest,tests_digest",
    "rubric_web_approvals": "course_key,rubric_id,version,digest,actor,approved_at",
    "rubric_web_assessments": "assessment_id,course_key,submission_id,rubric_id,version,request_digest,created_at",
}


def _key(path):
    if not stat.S_ISDIR(path.parent.lstat().st_mode):
        raise ValueError("invalid catalog directory")
    files = []
    for suffix in ("", "-wal", "-journal", "-shm"):
        try:
            item = path.with_name(path.name + suffix).lstat()
        except FileNotFoundError:
            item = None
        if item and (not stat.S_ISREG(item.st_mode) or item.st_nlink != 1):
            raise ValueError("unsafe rubric inventory")
        if suffix != "-shm":
            files.append((item.st_dev, item.st_ino, item.st_ctime_ns, item.st_mtime_ns, item.st_size)
                         if item and (not suffix or item.st_size) else None)
    if not files[0] and any(files):
        raise ValueError("missing catalog database")
    return tuple(files)


def _digest(path):
    deadline = monotonic() + SCAN_SECONDS
    digest = sha256()
    remaining = MAX_ROWS
    with RubricStore(path)._connect(read_only=True) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.set_progress_handler(lambda: int(monotonic() > deadline), 1000)
        db.execute("BEGIN")
        web = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND "
                         "name IN ('rubric_web_approvals','rubric_web_assessments')").fetchone()[0]
        if web == 1:
            raise ValueError("incomplete web ledger")
        for table, columns in _COLUMNS.items():
            if not web and table.startswith("rubric_web_"):
                continue
            query = f"SELECT json_array({columns}) FROM {table} ORDER BY rowid LIMIT ?"
            for record, in db.execute(query, (remaining + 1,)):
                if not remaining or len(record) > 4096 or monotonic() > deadline:
                    raise ValueError("rubric inventory budget exceeded")
                digest.update(table.encode() + b":" + record.encode() + b"\n")
                remaining -= 1
        if monotonic() > deadline:
            raise ValueError("rubric inventory budget exceeded")
    return digest.hexdigest()


def _inventory(root, monitor=None):
    path = Path(root) / "rubric-catalog.sqlite3"
    before = _key(path)
    if before[0] is None:
        return _ABSENT
    previous = getattr(monitor, "rubrics", None)
    if previous and previous[0] == before:
        return previous[1]
    value = _digest(path)
    if _key(path) != before:
        raise ValueError("rubric catalog changed during observation")
    if monitor is not None:
        monitor.rubrics = before, value
    return value


def _proof(value, identity, snapshot_id, created_at):
    return sha256(json.dumps(["rubric-v1", value, identity, snapshot_id, created_at],
                             separators=(",", ":")).encode()).hexdigest()


def rubric_stamp(data, identity, snapshot_id, created_at):
    """Derive the baseline from the verified staged copy, never the live database."""
    try:
        value = _inventory(data)
        return [value, _proof(value, identity, snapshot_id, created_at)]
    except _ERRORS:
        return None


def changes(root, info, identity, monitor=None):
    """Return a fixed label, or omit this diagnostic when no catalog is in use."""
    try:
        current = _inventory(root, monitor)
        if current == _ABSENT and "rubric_stamp" not in info:
            return None
        saved = info.get("rubric_stamp")
        if (identity is None or not isinstance(saved, list) or len(saved) != 2
                or not isinstance(saved[0], str) or not re.fullmatch("absent|[0-9a-f]{64}", saved[0])
                or saved[1] != _proof(saved[0], identity, info.get("snapshot_id"), info.get("last_success_at"))):
            return "unknown"
        if current == _ABSENT:
            return None if saved[0] == _ABSENT else "unknown"
        return "same" if current == saved[0] else "changed"
    except _ERRORS:
        return "unknown"
