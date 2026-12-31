"""Aggregate only the official records checked by an offline restore rehearsal."""
from __future__ import annotations

import sqlite3

from .backup_integrity import SnapshotCheckError, _tables


class SubmissionHistoryMismatch(SnapshotCheckError):
    def __init__(self, summary):
        super().__init__(
            "submission_history_mismatch",
            "공식 제출·코드 버전·채점 또는 결과 공개 이력이 다릅니다. 마지막 제출과 채점 이후의 백업을 확인하세요.",
        )
        self.summary = summary


def _metrics():
    return {key: dict(backup=0, reference=0, missing=0, extra=0, changed=0)
            for key in ("receipts", "results", "published")}


def matching_counts(staged):
    """Call only AFTER the full two-way history comparison has succeeded."""
    counts = _metrics()
    tables = _tables(staged)
    for prefix in ("", "bundle_"):
        for name in ("receipts", "results"):
            table = prefix + "submission_" + name
            if table in tables:
                counts[name]["backup"] += staged.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                if name == "results":
                    counts["published"]["backup"] += staged.execute(
                        f"SELECT COUNT(*) FROM {table} WHERE published_at IS NOT NULL").fetchone()[0]
    for row in counts.values():
        row["reference"] = row["backup"]
    return counts


def _rows(db, tables, table):
    if table in tables:
        last = None
        # A unique index on submission_id exists on both receipts and results.
        # Never join the two DBs, materialize all rows or sort private values.
        for row in db.execute(f"SELECT * FROM {table} ORDER BY submission_id COLLATE BINARY"):
            key = row["submission_id"]
            if not isinstance(key, str) or not key or (last is not None and last >= key):
                raise ValueError
            yield key, dict(row)
            last = key


def _tally(metric, saved, latest):
    if saved is not None:
        metric["backup"] += 1
    if latest is not None:
        metric["reference"] += 1
    if saved != latest:
        metric["missing" if saved is None else "extra" if latest is None else "changed"] += 1


def _publication(row):
    if row is not None:
        when = row.pop("published_at")
        if when is not None:
            return row["result_id"], when
    return None


def _diff(saved, latest, counts, name):
    left, right = next(saved, None), next(latest, None)
    while left or right:
        lvalue = rvalue = None
        if right is None or (left and left[0] < right[0]):
            lvalue, left = left[1], next(saved, None)
        elif left is None or right[0] < left[0]:
            rvalue, right = right[1], next(latest, None)
        else:
            lvalue, rvalue = left[1], right[1]
            left, right = next(saved, None), next(latest, None)
        if name == "results":
            # Releasing a previously graded attempt is not a new grade.
            _tally(counts["published"], _publication(lvalue), _publication(rvalue))
        _tally(counts[name], lvalue, rvalue)


def mismatch_error(staged, staged_tables, reference, reference_tables):
    """Secondary diagnosis only. Never replace a known failure with a pass.

    A retry, request, document, or the order of simultaneous submissions may
    differ even when all three metrics are identical. Preserve that failure.
    """
    counts = _metrics()
    try:
        for prefix in ("", "bundle_"):
            for name in ("receipts", "results"):
                table = prefix + "submission_" + name
                _diff(_rows(staged, staged_tables, table), _rows(reference, reference_tables, table),
                      counts, name)
    except (ValueError, KeyError, IndexError, TypeError, sqlite3.Error, OverflowError):
        counts = None
    return SubmissionHistoryMismatch(counts)
