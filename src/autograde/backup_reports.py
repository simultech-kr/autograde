"""Offline integrity checks for private student report histories in state.sqlite3."""
from __future__ import annotations

import base64
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from itertools import groupby, zip_longest
import json
import sqlite3

from . import lab_reports, report_git
from .backup_integrity import SnapshotCheckError
from .domain import utc_iso
from .platform_bundle import BundleStore

_TABLES = {"lab_report_templates", "lab_report_revisions", "lab_report_objects"}
_OWNER = "course_key,assignment_id,release_id,student_id"


def _require(condition):
    if not condition:
        raise ValueError


def _rows(db, tables):
    if not tables.intersection(_TABLES):
        return
    _require(_TABLES <= tables)
    # Index order keeps the comparison bounded to one row on each side.
    for table, order in (("lab_report_templates", "course_key,assignment_id,release_id,version"),
                         ("lab_report_revisions", _OWNER + ",version")):
        for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}"):
            yield table, tuple(row)
    for scope, oid, data in db.execute("""
            SELECT scope,oid,CASE WHEN typeof(compressed)='blob' AND length(compressed) BETWEEN 1 AND ?
                                  THEN compressed END
              FROM lab_report_objects ORDER BY scope,oid""", (report_git._MAX_BYTES + 4096,)):
        _require(data is not None)
        yield "lab_report_objects", scope, oid, data


def compare_reports(staged_db, staged, previous_db, previous):
    """A newer save, revoked template or removed object must not be rolled back."""
    try:
        for a, b in zip_longest(_rows(staged_db, staged), _rows(previous_db, previous)):
            _require(a == b)
    except (sqlite3.Error, ValueError, TypeError):
        raise SnapshotCheckError("report_history_mismatch",
                                 "실습 보고서 양식·저장 이력이 다릅니다. 마지막 변경 이후의 백업과 최신 사본을 확인하세요.") from None


class _History(report_git._Objects):
    """Use the same bounded, scope-local reader as the editor, without a checkout."""

    def __init__(self, db, scope):
        super().__init__(db, scope)
        self.seen = set()

    def load(self, kind, oid):
        data = super().load(kind, oid)
        self.seen.add(oid)
        return data

    def revision(self, row, parent):
        # Check the canonical author, timestamp and linear parent as well
        # as the content address. Git stores UTC seconds, SQLite microseconds.
        header = report_git._HEADER.fullmatch(self.load(b"commit", row["commit_id"]))
        _require(header and header[2] == (parent.encode("ascii") if parent else None))
        saved = datetime.fromisoformat(row["saved_at"].replace("Z", "+00:00"))
        _require(utc_iso(saved) == row["saved_at"] and int(header[3]) == int(saved.timestamp())
                 and header[4] == f"Save report v{row['version']}".encode())
        return self.files(header[1].decode("ascii"))


def _templates(db):
    count = 0
    for _, rows in groupby(db.execute("""SELECT * FROM lab_report_templates
            ORDER BY course_key,assignment_id,release_id,version"""), lab_reports._key):
        for version, row in enumerate(rows, 1):
            _require(row["version"] == version and row["enabled"] in (0, 1)
                     and row["actor"].strip() and utc_iso(row["changed_at"]) == row["changed_at"])
            if version == 1:
                _require(db.execute("""SELECT 1 FROM bundle_assignment_releases
                    WHERE course_key=? AND assignment_id=? AND release_id=?
                      AND environment_package='python-3.12'""", lab_reports._key(row)).fetchone())
            fields = json.loads(row["blocks_json"])
            _require(isinstance(fields, list) and 1 <= len(fields) <= 16)
            for i, field in enumerate(fields, 1):
                _require(set(field) == {"id", "title", "prompt", "required"}
                         and field["id"] == f"part_{i}" and type(field["required"]) is bool)
                lab_reports._validate_text(field["title"], 80, required=True)
                lab_reports._validate_text(field["prompt"], 400, multiline=True)
            count += 1
    return count


def _evidence_reader(db, paths):
    # Restrict all file reads to the already validated staged bundle store.
    # Cache only the main.py digest, never the student's text or score.
    store = None

    @lru_cache(maxsize=256)
    def digest(owner, sid, source, received):
        nonlocal store
        _require(db.execute("""SELECT 1 FROM bundle_submission_receipts c
                JOIN bundle_submission_requests r ON r.submission_id=c.submission_id
                  AND r.student_id=c.student_id AND r.assignment_id=c.assignment_id
                  AND r.source_digest=c.source_digest AND r.source_size_bytes=c.source_size_bytes
                  AND r.received_at=c.received_at
                WHERE c.course_key=? AND c.assignment_id=? AND c.release_id=? AND c.student_id=?
                  AND c.submission_id=? AND c.source_digest=? AND r.received_at=?""",
                            (*owner, sid, source, received)).fetchone())
        store = store or BundleStore(paths.bundles)
        text = lab_reports._source(store, {"code_version": source})
        return sha256(text.encode()).digest()

    return digest


def _contents(files, owner, template, content_id, evidence_digest):
    # Reconstruct both the saved Git document and the original autosave.
    # Browser input/output is student-supplied data. Never run or grade it.
    document = json.loads(files["report.json"])
    blocks = document["blocks"]
    _require(isinstance(blocks, list) and 1 <= len(blocks) <= 20)
    for block in blocks:
        name = block["id"]
        block["markdown"] = files[f"blocks/{name}.md"].decode()
        ev = block.setdefault("evidence", None)
        if ev is None:
            continue
        ev["source"] = files[f"evidence/{name}.py"].decode()
        if ev["kind"] == "browser":
            ev["stdin"] = files[f"evidence/{name}.in"].decode()
            ev["stdout"] = files[f"evidence/{name}.out"].decode()
        else:
            _require(ev["kind"] == "submission" and type(ev["version"]) is int and ev["version"] > 0
                     and set(ev) == {"kind", "submission_id", "version", "received_at", "code_version", "source"})
            expected = evidence_digest(owner, ev["submission_id"], ev["code_version"], ev["received_at"])
            _require(sha256(ev["source"].encode()).digest() == expected)
    _require(lab_reports._files(blocks, template["version"]) == files)
    for block in blocks:
        ev = block["evidence"]
        if ev and ev["kind"] == "submission":
            block["evidence"] = {"kind": "submission", "submission_id": ev["submission_id"]}
    raw = lab_reports._json(blocks).encode()
    _require(sha256(raw).hexdigest() == content_id)
    clean = lab_reports._decode(base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii"))
    lab_reports._match_template(clean, template)


def _revisions(db, paths):
    evidence_digest = _evidence_reader(db, paths)
    count = owners = 0
    ordered = db.execute(f"SELECT * FROM lab_report_revisions ORDER BY {_OWNER},version")
    for owner, rows in groupby(ordered, lambda r: (*lab_reports._key(r), r["student_id"])):
        owners += 1
        parent = None
        # Keep historical work after suspension. Do not require active access.
        _require(db.execute("SELECT 1 FROM platform_enrollments WHERE student_id=? AND course_key=?",
                            (owner[3], owner[0])).fetchone())
        for version, row in enumerate(rows, 1):
            _require(version == row["version"] <= lab_reports._MAX_REVISIONS)
            if version == 1:
                template = lab_reports._setting(db, owner[:3], row["template_version"])
                _require(template["enabled"] and report_git.fits_budget(
                    db, row["scope"], max_bytes=lab_reports._MAX_REPOSITORY))
                objects = _History(db, row["scope"])
            _require(row["scope"] == objects.scope and row["template_version"] == template["version"])
            _contents(objects.revision(row, parent), owner, template, row["content_id"], evidence_digest)
            parent = row["commit_id"]
            count += 1
        _require(len(objects.seen) == db.execute(
            "SELECT count(*) FROM lab_report_objects WHERE scope=?", (objects.scope,)).fetchone()[0])
    _require(owners == db.execute("SELECT count(*) FROM (SELECT DISTINCT scope FROM lab_report_objects)").fetchone()[0])
    return count


def inspect_reports(db, tables, paths, compared):
    """Keep the original receipt format for installations without any reports."""
    if not tables.intersection(_TABLES):
        return {}
    try:
        _require(_TABLES <= tables)
        templates = _templates(db)
        revisions = _revisions(db, paths)
        return ({"report_templates": templates, "report_revisions": revisions,
                 "report_history_compared": compared} if templates else {})
    except (sqlite3.Error, ValueError, TypeError, AttributeError, OverflowError, IndexError, KeyError,
            RuntimeError, OSError, report_git.ReportGitError):
        raise SnapshotCheckError("report_history_invalid",
                                 "실습 보고서 양식·저장 버전·연결된 제출 코드를 확인할 수 없습니다. 원본과 백업을 점검하세요.") from None
