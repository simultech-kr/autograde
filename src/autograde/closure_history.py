"""Portable, aggregate-only proof of completed course closures for offline recovery.

The independent digest selects the institution's record. The keyed tags bind
that record to a particular installation without copying its key or course IDs.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .backup_integrity import SnapshotCheckError, _closures, _tables, compare_closures

_SCHEMA = "autograde-closure-history-v1"
_MAX_BYTES = 4 * 1024 * 1024
_DIGEST = re.compile("[a-f0-9]{64}")


def _invalid():
    return SnapshotCheckError("closure_history_invalid", "파기 이력 파일의 형식과 발급한 서버를 확인하세요.")


def _private_bytes(path, limit):
    path = Path(path).absolute()
    if any(part.is_symlink() for part in path.parents):
        raise ValueError
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= limit:
        raise ValueError
    with path.open("rb") as file:
        if not os.path.samestat(before, os.fstat(file.fileno())):
            raise ValueError
        value = file.read(limit + 1)
        if len(value) != before.st_size:
            raise ValueError
        return value


def _key(paths):
    try:
        raw = _private_bytes(paths.platform_auth_secret, 32)
        if len(raw) != 32:
            raise ValueError
        return hmac.digest(raw, _SCHEMA.encode("ascii"), "sha256")
    except (OSError, ValueError):
        raise SnapshotCheckError("closure_history_key", "해당 설치의 인증 키를 확인하세요.") from None


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def _tag(key, value):
    return hmac.digest(key, _encode(value), "sha256").hex()


def _events(key, closed):
    return {_tag(key, ["course", course]): [operation, _tag(key, ["job", course, operation, job])]
            for course, (operation, job) in closed.items()}


def issue_history(paths):
    """Read only committed closures in one transaction, including live WAL."""
    key = _key(paths)
    try:
        if not stat.S_ISREG(paths.database.lstat().st_mode):
            raise ValueError
        with closing(sqlite3.connect(paths.database.as_uri() + "?mode=ro", uri=True, timeout=.5)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            tables = _tables(db)
            if not {"admin_courses", "admin_course_privacy_archives", "admin_course_deletions"} <= tables:
                raise ValueError
            events = _events(key, _closures(db, tables))
    except SnapshotCheckError:
        raise
    except (OSError, ValueError, sqlite3.Error):
        raise SnapshotCheckError("closure_history_unavailable", "파기 이력을 읽을 수 없습니다. 교과목 관리 DB를 확인하세요.") from None
    record = {"schema": _SCHEMA, "events": events}
    data = _encode({**record, "tag": _tag(key, record)}) + b"\n"
    if len(data) > _MAX_BYTES:
        raise SnapshotCheckError("closure_history_too_large", "이력 파일 용량을 초과했습니다. 중지된 서버의 데이터 사본과 대조하세요.")
    return data, {"sha256": hashlib.sha256(data).hexdigest(), "closures": len(events)}


def compare_history(paths, closed, filename, expected_digest):
    try:
        data = _private_bytes(filename, _MAX_BYTES)
    except (OSError, ValueError):
        raise _invalid() from None
    if not (isinstance(expected_digest, str) and _DIGEST.fullmatch(expected_digest.lower())
            and hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_digest.lower())):
        raise SnapshotCheckError("closure_digest_mismatch", "파기 대장에 별도로 기록한 최신 이력 파일의 SHA-256을 확인하세요.")
    key = _key(paths)
    try:
        record = json.loads(data)
        if _encode(record) + b"\n" != data or not isinstance(record, dict) or set(record) != {"schema", "events", "tag"}:
            raise ValueError
        signature = record.pop("tag")
        if record["schema"] != _SCHEMA or not hmac.compare_digest(_tag(key, record), signature):
            raise ValueError
        required = record["events"]
        if not isinstance(required, dict):
            raise ValueError
        for name, event in required.items():
            if (not _DIGEST.fullmatch(name) or not isinstance(event, list) or len(event) != 2
                    or event[0] not in ("archived", "deleted") or not _DIGEST.fullmatch(event[1])):
                raise ValueError
    except (TypeError, ValueError, RecursionError):
        raise _invalid() from None
    return compare_closures(required, _events(key, closed))
