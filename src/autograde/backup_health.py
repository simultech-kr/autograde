"""Compare a verified snapshot's closure history to the current, committed history.

A local status record is operational telemetry only. Recovery must still compare the
external checksum, latest closure ledger, identities and student records independently.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

from .backup_integrity import SnapshotCheckError, _closures, _tables
from .backup_ide_health import changes as ide_changes
from .backup_publication_health import changes as publication_changes
from .backup_report_health import changes as report_changes
from .backup_rubric_health import changes as rubric_changes

MAX_AGE = 36 * 3600
MAX_STATUS_BYTES = 8192
# Diagnostic scope: official IDE / web submissions only. Keep work below
# the operations screen's own database budget, even without a cache hit.
MAX_SUBMISSIONS = 50_000
_DELTA_KEYS = ("receipts", "results", "published")
_UNKNOWN = dict(status="unknown", receipts=None, results=None, published=None)
# Fixed labels only. Never put a course key, deletion job, path or supplied error text in diagnostics.
ISSUES = {
    "report_changed": ("백업 이후 실습 보고서 양식 또는 저장 이력이 바뀌었습니다.",
                       "학생이 보고서 저장을 마친 뒤 새 백업을 만드세요. 전환 전 마지막 저장본과 양식 설정을 복원해 확인하세요."),
    "report_unknown": ("마지막 백업과 실습 보고서 양식·저장 이력을 대조할 수 없습니다.",
                       "다시 조회한 뒤 새 백업을 검증하세요. 계속 비교가 안 되면 최신 사본과 별도 환경에서 복원 결과를 대조하세요."),
    "publication_changed": ("백업 이후 성적표·개인 자료·시험지의 공개 기록 또는 과제 마감이 바뀌었습니다.",
                            "공개 범위와 수신자, 마감 연장 내역을 확인하고 새 백업을 만드세요. 이전 백업으로 수업을 재개하지 마세요."),
    "publication_unknown": ("백업과 현재 성적표·개인 자료·시험지의 공개 기록 또는 과제 마감을 대조할 수 없습니다.",
                            "다시 조회하세요. 계속 비교할 수 없으면 아래 절차에 따라 최신 자료와 복원 결과를 대조하세요."),
    "rubric_changed": ("백업 이후 루브릭 기준·승인 또는 평가 기록이 바뀌었습니다.",
                       "평가를 마친 뒤 새 백업을 만드세요. 이전 백업으로 복원하면 변경 사항이 사라집니다."),
    "rubric_unknown": ("백업과 현재 루브릭 기록을 대조할 수 없습니다.",
                       "루브릭 저장소 상태와 접근 권한을 확인하고 다시 조회하세요. 필요하면 별도 복원 시험으로 대조하세요."),
    "ide_changed": ("백업 이후 IDE 저장 또는 확장 배포 기록이 바뀌었습니다.",
                    "수업 종료 후 새 백업을 만드세요. 이전 백업으로 복원하면 변경 사항이 사라집니다."),
    "ide_unknown": ("백업과 현재 IDE 기록을 대조할 수 없습니다.",
                    "다시 조회한 뒤 작업 저장 목록과 확장 배포 기록을 확인하세요. 새 백업에서도 비교가 안 되면 별도 복원 연습으로 대조하세요."),
    "closure_changed": ("백업 이후 수업 보관·삭제 이력이 바뀌었습니다.",
                        "최신 파기 이력을 내려받아 별도로 보관하고 새 백업을 만드세요. 이전 사본으로 복원하지 마세요."),
    "closure_pending": ("수업 자료 파기가 끝나지 않았습니다.",
                        "수업 보관·삭제 처리가 완료됐는지 확인하고 파기 이력을 보관한 뒤 백업하세요."),
    "closure_unknown": ("백업과 현재 수업 파기 이력을 대조할 수 없습니다.",
                        "교과목 관리 DB와 파기 이력을 확인하고 최신 상태에서 새 백업을 만드세요."),
    "restored": ("복원 후 이 서버에서 만든 백업이 없습니다.",
                 "복원한 수업과 계정 권한을 확인하고 새 서버의 첫 백업과 복원 연습을 진행하세요."),
    "incomplete": ("백업을 시작했지만 완료 기록이 없습니다.",
                   "작업이 끝났는지 확인하세요. 중단됐다면 백업 저장소와 남은 공간을 점검하고 다시 백업하세요."),
    "destination": ("백업을 저장할 폴더를 사용할 수 없습니다.",
                    "데이터 폴더 밖에 마련한 백업 폴더의 위치·접근 권한과 연결 상태를 확인한 뒤 다시 백업하세요."),
    "expired": ("마지막 백업 검증 후 36시간이 지났습니다.",
                "예약 백업 실행 시각과 결과를 확인하고 새 백업을 만드세요."),
    "invalid": ("백업 검증 기록을 읽을 수 없습니다.",
                "설치 계정의 상태 폴더 읽기 권한을 점검하고 백업을 다시 실행하세요."),
}


def read_marker(root):
    """Read one small regular file relative to the actual operations directory."""
    directory = os.open(Path(root) / ".operations", os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        name = "backup-status.json"
        before = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= MAX_STATUS_BYTES:
            raise ValueError("invalid backup marker")
        fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            if not os.path.samestat(before, os.fstat(fd)):
                raise ValueError("backup marker changed")
            raw = stream.read(MAX_STATUS_BYTES + 1)
            if len(raw) != before.st_size:
                raise ValueError("backup marker changed")
        marker = json.loads(raw)
        if not isinstance(marker, dict):
            raise ValueError("invalid backup marker")
        return marker
    finally:
        os.close(directory)


def closure_stamp(db):
    # Reuse the restore check's event semantics, including the last deletion
    # replacing an archive for the same course. This also rejects pending jobs.
    closed = _closures(db, _tables(db))
    if not closed:
        return "empty"
    return sha256(json.dumps(closed, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _timestamp(value, now):
    if not isinstance(value, str) or len(value) > 40:
        return None, None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None, None
        age = (now - parsed).total_seconds()
        if age < -5:
            return None, None
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"), max(0, int(age))
    except (TypeError, ValueError, OverflowError):
        return None, None


def _counts(db):
    # SQLite uses the small unique indexes for plain COUNT(*). Count actual
    # publication events separately, including manually released old grades.
    receipts = db.execute("SELECT COUNT(*) FROM bundle_submission_receipts").fetchone()[0]
    results = db.execute("SELECT COUNT(*) FROM bundle_submission_results").fetchone()[0]
    if not results <= receipts <= MAX_SUBMISSIONS:
        raise ValueError("unsupported submission inventory")
    published = db.execute("SELECT COUNT(*) FROM bundle_submission_results WHERE published_at IS NOT NULL").fetchone()[0]
    return receipts, results, published


def _fingerprint(db, counts, binding):
    """Check the saved prefixes, not just cardinality or a wall-clock range.

    A changed grade, replaced submission or missing release must not look like
    zero changes. Receipts and grades append independently. Publication order
    is independent of grade order. A backdated release that interleaves with
    the saved prefix is ambiguous and will require a fresh backup.
    """
    queries = (
        """SELECT json_array(receipt_id,submission_id,student_id,course_key,assignment_id,release_id,source_digest,received_at)
             FROM bundle_submission_receipts ORDER BY rowid LIMIT ?""",
        """SELECT json_array(result_id,submission_id,student_id,source_digest,score,max_score,created_at)
             FROM bundle_submission_results ORDER BY rowid LIMIT ?""",
        """SELECT json_array(result_id,published_at) FROM bundle_submission_results
            WHERE published_at IS NOT NULL ORDER BY published_at,rowid LIMIT ?""",
    )
    digest = sha256(json.dumps([binding, counts], separators=(",", ":")).encode())
    deadline = time.monotonic() + .5
    for query, count in zip(queries, counts):
        if not count:
            continue
        seen = 0
        for (record,) in db.execute(query, (count,)):
            if len(record) > 4096 or (seen % 256 == 0 and time.monotonic() > deadline):
                raise ValueError("submission inventory budget exceeded")
            digest.update(record.encode())
            seen += 1
        if seen != count or time.monotonic() > deadline:
            raise ValueError("incomplete inventory")
    return digest.hexdigest()


def submission_stamp(staged, source_identity, snapshot_id, snapshot_time):
    """Derive the baseline from the staged SQLite copy, never a later live view."""
    try:
        counts = _counts(staged)
        binding = (source_identity, snapshot_id, snapshot_time)
        return dict(zip(_DELTA_KEYS, counts), digest=_fingerprint(staged, counts, binding))
    except (sqlite3.Error, ValueError, TypeError, OverflowError):
        # Old schemas and oversized histories still get a usable backup.
        return None


class SubmissionMonitor:
    """Keep only one aggregate per service. Never keep a database handle."""

    def __init__(self):
        self.last = None
        self.ide_files = {}
        self.rubrics = None
        self.publications = None
        self.reports = None

    @staticmethod
    def snapshot_key(root):
        """Sample before SQLite begins its read snapshot, then again after it."""
        try:
            if not stat.S_ISDIR(Path(root).lstat().st_mode):
                return None
            stamps = []
            for suffix in ("", "-wal", "-journal"):
                try:
                    item = (Path(root) / ("state.sqlite3" + suffix)).lstat()
                except FileNotFoundError:
                    if not suffix:
                        return None
                    stamps.append(None)
                    continue
                if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1:
                    return None
                stamps.append((item.st_ino, item.st_dev, item.st_ctime_ns, item.st_mtime_ns, item.st_size))
            return tuple(stamps)
        except (ValueError, OSError, TypeError, OverflowError):
            return None


def _submission_delta(db, root, info, monitor, before):
    evidence = info.get("submission_stamp")
    if (not isinstance(evidence, dict) or not isinstance(evidence.get("digest"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", evidence["digest"])):
        return _UNKNOWN.copy()
    saved = tuple(evidence.get(k) for k in _DELTA_KEYS)
    if not all(type(c) is int for c in saved) or not 0 <= saved[2] <= saved[1] <= saved[0] <= MAX_SUBMISSIONS:
        return _UNKNOWN.copy()
    try:
        # A restored copy or another installation cannot use this marker.
        actual = next(row[2] for row in db.execute("PRAGMA database_list") if row[1] == "main")
        stamp = SubmissionMonitor.snapshot_key(root)
        if stamp is None or Path(actual) != Path(root) / "state.sqlite3":
            return _UNKNOWN.copy()
        binding = (stamp[0][:2], info.get("snapshot_id"), info.get("last_success_at"))
        key = stamp, binding, saved, evidence["digest"]
        cached = monitor.last if monitor is not None else None
        if before == stamp and cached and cached[0] == key:
            return cached[1].copy()
        current = _counts(db)
        if any(c < s for c, s in zip(current, saved)) or _fingerprint(db, saved, binding) != evidence["digest"]:
            return _UNKNOWN.copy()
        result = dict(zip(_DELTA_KEYS, (c - s for c, s in zip(current, saved))),
                      status="same" if current == saved else "changed")
        if monitor is not None and before == stamp == monitor.snapshot_key(root):
            monitor.last = key, result.copy()
        return result
    except (sqlite3.Error, ValueError, TypeError, OverflowError, StopIteration):
        return _UNKNOWN.copy()


def observe(root, db, now, *, monitor=None, before=None):
    """Observe all counters and closures at the caller's SQLite snapshot."""
    try:
        own_snapshot = db is not None and not db.in_transaction
        if own_snapshot:
            db.execute("BEGIN")
    except sqlite3.Error:
        db, own_snapshot = None, False
    try:
        return _observe(root, db, now, monitor, before)
    finally:
        if own_snapshot:
            db.rollback()


def _observe(root, db, now, monitor, before):
    """Return a redacted, bounded report. The caller supplies a read-only connection."""
    result = dict(status="unknown", last_success_at=None, age_seconds=None, coverage="invalid")
    try:
        info = read_marker(root)
        status = info.get("status")
        stamp, age = _timestamp(info.get("last_success_at"), now)
        result.update(last_success_at=stamp, age_seconds=age)
        if status == "failed":
            return dict(result, status="failed", coverage="destination" if info.get("error_code") ==
                        "backup_destination" else "failed")
        if status == "running":
            return dict(result, coverage="incomplete")
        if status == "restored":
            return dict(result, coverage="restored")
        if status != "verified" or age is None:
            return result
        result["status"] = "verified"
        result["submission_delta"] = _UNKNOWN.copy()
        if db is None:
            return dict(result, coverage="closure_unknown")
        try:
            latest = closure_stamp(db)
        except SnapshotCheckError:
            return dict(result, coverage="closure_pending")
        except (sqlite3.Error, TypeError, ValueError, OverflowError):
            return dict(result, coverage="closure_unknown")
        # Previous installations have no stamp. An empty history is the only
        # comparable legacy case. Never infer event coverage from wall time.
        saved = info.get("closure_stamp", "empty")
        if not isinstance(saved, str) or not re.fullmatch(r"empty|[a-f0-9]{64}", saved):
            return dict(result, coverage="closure_unknown")
        if latest != saved:
            return dict(result, coverage="closure_changed")
        result["submission_delta"] = _submission_delta(db, root, info, monitor, before)
        try:
            actual = next(row[2] for row in db.execute("PRAGMA database_list") if row[1] == "main")
            stamp = SubmissionMonitor.snapshot_key(root) if Path(actual) == Path(root) / "state.sqlite3" else None
        except (sqlite3.Error, TypeError, ValueError, StopIteration):
            stamp = None
        identity = stamp[0][:2] if stamp else None
        changes = ide_changes(db, root, info, identity, monitor)
        coverage = "current"
        if changes is not None:
            result["ide_changes"] = changes
            if "changed" in changes.values():
                coverage = "ide_changed"
            elif "unknown" in changes.values():
                coverage = "ide_unknown"
        rubrics = rubric_changes(root, info, identity, monitor)
        if rubrics is not None:
            result["rubric_changes"] = rubrics
            if rubrics != "same" and coverage == "current":
                coverage = "rubric_" + rubrics
        publications = publication_changes(db, info, identity, monitor=monitor, root=root, before=before)
        if publications is not None:
            result["publication_changes"] = publications
            if publications != "same" and coverage == "current":
                coverage = "publication_" + publications
        reports = report_changes(db, info, identity, monitor=monitor, root=root, before=before)
        if reports is not None:
            result["report_changes"] = reports
            if reports != "same" and coverage == "current":
                coverage = "report_" + reports
        return dict(result, coverage=coverage if age < MAX_AGE else "expired")
    except FileNotFoundError:
        return dict(result, coverage="missing")
    except (ValueError, OSError, TypeError, RecursionError):
        return result


def recent(backup):
    age = backup.get("age_seconds")
    return (backup.get("status") == "verified" and type(age) is int and 0 <= age < MAX_AGE
            and backup.get("coverage", "current") == "current")
