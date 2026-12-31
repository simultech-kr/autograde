"""Offline verification of instructor VSIX approvals and withdrawals, never client telemetry."""
from itertools import zip_longest
import re
import sqlite3

from .backup_integrity import SnapshotCheckError
from .extension_distribution import MAX_VSIX_BYTES, inspect_vsix

_ORDER = {
    "ide_extension_releases": "release_id",
    "ide_extension_desired": "course_key,extension_id,target_platform",
    "ide_extension_audit": "id",
}


def _present(tables):
    found = tables.intersection(_ORDER)
    if found and len(found) != len(_ORDER):
        raise ValueError
    return bool(found)


def _history(db, tables):
    if _present(tables):
        for table, key in _ORDER.items():
            for row in db.execute(f"SELECT * FROM {table} ORDER BY {key}"):
                yield table, tuple(row)


def compare_extensions(saved, saved_tables, current, current_tables):
    # Compare both directions including publish -> withdraw -> publish of the
    # same VSIX. Installing a different version may otherwise appear unchanged.
    try:
        for first, second in zip_longest(_history(saved, saved_tables), _history(current, current_tables)):
            if first != second:
                raise ValueError
    except (sqlite3.Error, ValueError, TypeError):
        raise SnapshotCheckError("extension_history_mismatch",
            "IDE 확장 등록·승인·철회 이력이 다릅니다. 마지막 변경 이후의 백업을 확인하세요.") from None


def _scope(row):
    return row["course_key"], row["extension_id"], row["target_platform"]


def _inspect(db, root, files):
    # Read the validated staging tree only. Each content-addressed file can be
    # shared between courses, including a release withdrawn in just one section.
    seen, approved = {}, {}
    releases = 0
    for row in db.execute("SELECT * FROM ide_extension_releases"):
        digest = row["sha256"]
        if not re.fullmatch("[0-9a-f]{64}", digest) or not re.fullmatch("er_[0-9a-f]{32}", row["release_id"]):
            raise ValueError
        name = "ide-extensions/" + digest + ".vsix"
        entry = files.get("data/" + name)
        if (not entry or entry["sha256"] != digest or not 0 < entry["size"] <= MAX_VSIX_BYTES
                or entry["size"] != row["size_bytes"]):
            raise ValueError
        # Use the upload validator again. The same digest can have multiple
        # display names. This never installs, imports or extracts the VSIX.
        key = digest, row["filename"]
        if key not in seen:
            seen[key] = inspect_vsix((root / name).read_bytes(), row["filename"])
        if any(row[k] != value for k, value in seen[key].items()):
            raise ValueError
        releases += 1

    # Reconstruct approvals in audit order. SQLite foreign keys alone do not
    # enforce that a release belongs to the right course, platform and package.
    uploaded = set()
    for row in db.execute("""SELECT a.release_id,a.action,a.recorded_at,r.course_key,r.extension_id,
                                    r.target_platform,r.created_at
                            FROM ide_extension_audit a JOIN ide_extension_releases r USING(release_id)
                            ORDER BY a.id"""):
        slot, key, action = _scope(row), row["release_id"], row["action"]
        if action == "uploaded":
            if key in uploaded or row["created_at"] != row["recorded_at"]:
                raise ValueError
            uploaded.add(key)
        elif action == "published":
            if key not in uploaded or slot in approved:
                raise ValueError
            approved[slot] = key, row["recorded_at"]
        elif action in ("withdrawn", "superseded"):
            if slot not in approved or approved.pop(slot)[0] != key:
                raise ValueError
        else:
            raise ValueError
    if len(uploaded) != releases:
        raise ValueError
    published = len(approved)
    for row in db.execute("SELECT * FROM ide_extension_desired"):
        if approved.pop(_scope(row), None) != (row["release_id"], row["published_at"]):
            raise ValueError
    if approved:
        raise ValueError
    return releases, published


def inspect_extensions(db, tables, paths, files, compared):
    try:
        total, published = _inspect(db, paths.root, files) if _present(tables) else (0, 0)
    except (ValueError, TypeError, IndexError, KeyError, OSError, sqlite3.Error, OverflowError, RecursionError):
        raise SnapshotCheckError("extension_history_invalid",
            "IDE 확장 패키지 또는 배포 기록을 확인할 수 없습니다. 승인 이력과 VSIX 원본을 확인하세요.") from None
    return dict(ide_extension_releases=total, ide_extensions_published=published,
                extension_history_compared=compared)
