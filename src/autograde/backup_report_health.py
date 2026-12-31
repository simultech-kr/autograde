"""Observe saved reports without opening a Git checkout or decoding student work.

The offline verifier checks the object graph and attachments. This comparison
only answers whether its snapshot still covers the live template and history.
"""
from hashlib import sha256
import json
import re
import sqlite3
from time import monotonic

from .report_git import _MAX_BYTES as _MAX_OBJECT


MAX_ROWS = 150_000
MAX_BYTES = 128 << 20
MAX_RECORD_BYTES = _MAX_OBJECT + 8192
SCAN_SECONDS = .45
_ERRORS = (sqlite3.Error, ValueError, TypeError, OverflowError, RecursionError)
_EMPTY = ("absent", "empty")

# A physical snapshot preserves row order. Scan the driving tables directly
# without materializing an index sort, joining revisions or expanding BLOBs.
_QUERIES = {
    "lab_report_templates": """
        SELECT json_array(course_key,assignment_id,release_id,version,enabled,blocks_json,actor,changed_at),X''
          FROM main.lab_report_templates NOT INDEXED ORDER BY rowid LIMIT ?""",
    "lab_report_revisions": """
        SELECT json_array(course_key,assignment_id,release_id,student_id,version,template_version,
                          scope,commit_id,saved_at,content_id),X''
          FROM main.lab_report_revisions NOT INDEXED ORDER BY rowid LIMIT ?""",
    "lab_report_objects": """
        SELECT json_array(scope,oid),CASE WHEN typeof(compressed)='blob'
              AND length(compressed) BETWEEN 1 AND ? THEN compressed END
          FROM main.lab_report_objects NOT INDEXED ORDER BY rowid LIMIT ?""",
}


def _scan(db):
    deadline = monotonic() + SCAN_SECONDS
    tables = {name for name, in db.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table' LIMIT 1025")}
    if len(tables) > 1024:
        raise ValueError
    if not tables.intersection(_QUERIES):
        return "absent"
    if not _QUERIES.keys() <= tables:
        raise ValueError
    digest = sha256()
    size, remaining = 0, MAX_ROWS
    for table, query in _QUERIES.items():
        digest.update(table.encode("ascii"))
        args = (_MAX_OBJECT + 4096, remaining + 1) if table == "lab_report_objects" else (remaining + 1,)
        for metadata, payload in db.execute(query, args):
            if remaining <= 0 or monotonic() > deadline or not isinstance(payload, bytes):
                raise ValueError
            remaining -= 1
            raw = metadata.encode("utf-8")
            length = len(raw) + len(payload)
            size += length
            if length > MAX_RECORD_BYTES or size > MAX_BYTES:
                raise ValueError
            # A replaced object can retain both its ID and compressed length.
            digest.update(len(raw).to_bytes(4, "big"))
            digest.update(raw)
            digest.update(len(payload).to_bytes(4, "big"))
            digest.update(payload)
    if monotonic() > deadline:
        raise ValueError
    return digest.hexdigest() if size else "empty"


def _digest(db):
    # Keep the caller's deadline, read snapshot and any stricter length limit.
    limit = db.getlimit(sqlite3.SQLITE_LIMIT_LENGTH) if hasattr(db, "getlimit") else None
    tighten = limit is not None and limit > MAX_RECORD_BYTES
    if tighten:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RECORD_BYTES)
    try:
        return _scan(db)
    finally:
        if tighten:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, limit)


def _proof(value, identity, snapshot_id, created_at):
    return sha256(json.dumps(["reports-v1", value, identity, snapshot_id, created_at],
                             separators=(",", ":")).encode()).hexdigest()


def report_stamp(staged, identity, snapshot_id, created_at):
    """Budget exhaustion must not prevent the verified backup being saved."""
    try:
        value = _digest(staged)
        return [value, _proof(value, identity, snapshot_id, created_at)]
    except _ERRORS:
        return "unavailable"


def changes(db, marker, identity, *, monitor=None, root=None, before=None):
    """Only cache an aggregate observed at a stable database and WAL boundary."""
    try:
        stable = monitor is not None and before is not None and before == monitor.snapshot_key(root)
        previous = getattr(monitor, "reports", None)
        if stable and previous and previous[0] == before:
            current = previous[1]
        else:
            current = _digest(db)
            if stable and before == monitor.snapshot_key(root):
                monitor.reports = before, current
        if "report_stamp" not in marker and current in _EMPTY:
            return None
        saved = marker.get("report_stamp")
        if (identity is None or not isinstance(saved, list) or len(saved) != 2
                or not isinstance(saved[0], str) or not re.fullmatch("absent|empty|[0-9a-f]{64}", saved[0])
                or saved[1] != _proof(saved[0], identity, marker.get("snapshot_id"), marker.get("last_success_at"))):
            return "unknown"
        if current == "absent" and saved[0] != "absent":
            return "unknown"
        if current in _EMPTY and saved[0] in _EMPTY:
            return None
        return "same" if current == saved[0] else "changed"
    except _ERRORS:
        return "unknown"
