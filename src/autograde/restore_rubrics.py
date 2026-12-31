"""Offline consistency of the separate grading criteria and private assessment ledger.

Read the staged databases and, when available, the operator's quiescent copy.
Do not initialize a missing catalog, execute student work or expose row contents.
"""
from __future__ import annotations

import csv
from itertools import zip_longest
import json
import os
import sqlite3

from .backup_integrity import SnapshotCheckError, _offline, _tables
from .rubric_engine import canonical, content_hash, evaluate, validate_rubric
from .rubric_store import APPLICATION_ID, SCHEMA_VERSION, RubricStore


CATALOG = "rubric-catalog.sqlite3"
# Sort on the primary keys, not on the large text columns.
_KEYS = {
    "rubric_versions": "course_key,rubric_id,version",
    "rubric_web_approvals": "course_key,rubric_id,version",
    "rubric_web_assessments": "assessment_id",
    "rubric_assessments": "assessment_id",
    "source_receipts": "course_key,submission_id",
    "test_evidence_runs": "course_key,submission_id,grading_run_id,rubric_digest",
    "rubric_audit": "sequence",
    "rubric_course_privacy_archives": "course_key",
}
_WEB = {"rubric_web_approvals", "rubric_web_assessments"}
_BASE = set(_KEYS) - _WEB - {"rubric_course_privacy_archives"}


def _require(condition):
    if not condition:
        raise ValueError("invalid rubric ledger")


def _missing():
    raise SnapshotCheckError("rubric_catalog_missing",
        "루브릭 저장소가 누락되었습니다. 같은 설치의 평가 기준과 평가 기록을 포함한 백업을 선택하세요.")


def _mismatch():
    raise SnapshotCheckError("rubric_history_mismatch",
        "루브릭 기준·승인·평가 이력이 최신 사본과 다릅니다. 마지막 평가 이후의 백업을 확인하세요.")


def _configuration(root, manifest):
    # Read only the feature flags. Do not follow paths supplied by a saved CSV.
    if "config/pilot.csv" not in manifest["files"]:
        return False, False
    flags = {}
    with (root.parent / "config/pilot.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.reader(stream):
            if row and row[0] in ("instructor_rubric_web_enabled", "instructor_auth_mode"):
                _require(len(row) == 2 and row[0] not in flags)
                flags[row[0]] = row[1].strip()
    enabled = flags.get("instructor_rubric_web_enabled", "false")
    _require(enabled in ("true", "false"))
    return enabled == "true", flags.get("instructor_auth_mode") == "personal"


def _schema(db):
    _require(db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID)
    _require(db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION)
    if hasattr(db, "setlimit"):
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 16 << 20)
    tables = _tables(db)
    _require(_BASE <= tables and (not tables & _WEB or _WEB <= tables))
    _require(db.execute("PRAGMA foreign_key_check").fetchone() is None)
    return tables


def _privacy(db, tables, closed):
    for table in ("source_receipts", "test_evidence_runs", "rubric_web_assessments",
                  "rubric_assessments", "rubric_audit"):
        if table not in tables:
            continue
        where = " WHERE action IN ('assessed_private_web','assessed_offline')" if table == "rubric_audit" else ""
        for course, in db.execute(f"SELECT course_key FROM {table}" + where):
            if course in closed:
                raise SnapshotCheckError("rubric_privacy_conflict",
                    "파기된 수업의 평가 근거가 남아 있습니다. 정리를 완료한 서버에서 백업을 다시 생성하세요.")


def _compare(db, tables, reference):
    with _offline(reference) as previous:
        previous_tables = _schema(previous)
        for table, order in _KEYS.items():
            query = f"SELECT * FROM {table} ORDER BY {order}"
            left = db.execute(query) if table in tables else ()
            right = previous.execute(query) if table in previous_tables else ()
            # SQLite Row equality also checks the column names. An absent
            # optional table and an empty table contain no differing records.
            if any(a != b for a, b in zip_longest(left, right)):
                _mismatch()


def _versions(db, tables):
    count = 0
    for row in db.execute("SELECT * FROM rubric_versions"):
        document = validate_rubric(json.loads(row["document"]))
        _require(content_hash(document) == row["digest"])
        _require(all(row[key] == document[key] for key in ("course_key", "rubric_id", "version")))
        _require((row["approved_by"] is None) == (row["approved_at"] is None))
        count += 1
    if _WEB <= tables:
        _require(not db.execute("""
            SELECT 1 FROM rubric_web_approvals a LEFT JOIN rubric_versions v USING(course_key,rubric_id,version)
            WHERE v.digest IS NULL OR a.digest != v.digest LIMIT 1
        """).fetchone())
    return count


def _common(row, record, definition):
    _require(all(row[key] == record[key] for key in ("course_key", "assessment_id", "submission_id", "created_at")))
    _require(record["gradebook_updated"] is False and record["publication_allowed"] is False)
    _require(record["rubric_digest"] == definition["digest"] and
             record["assignment_id"] == definition["document"]["assignment_id"])


def _offline_decision(criterion, decision):
    from .rubric_engine import _path, digest_value, identifier, text_value

    _require(decision["criterion_id"] == criterion["criterion_id"] and
             decision["maximum_points"] == criterion["maximum_points"])
    automatic = criterion["evaluator_kind"] == "deterministic"
    status = decision["status"]
    if status != "evaluated":
        reasons = ({"blocked": "infrastructure_error", "pending": "case_result_missing_or_pending"}
                   if automatic else {"review_required": "manual_review_missing"})
        _require(decision["reason_code"] == reasons[status] and
                 decision["level_id"] is None and decision["earned"] is None)
        return None
    level = decision["level_id"]
    if automatic:
        _require(decision["reason_code"] == "valid_case_count" and
                 decision["case_ids"] == criterion["evidence"]["case_ids"] and
                 level in criterion["rule"]["level_by_count"].values())
    else:
        _require(decision["reason_code"] == "operator_imported_review")
        identifier(decision["reviewer_id"])
        text_value(decision["reason"])
        refs = decision["references"]
        _require(isinstance(refs, list) and 1 <= len(refs) <= 20)
        for ref in refs:
            _path(ref["path"])
            digest_value(ref["sha256"])
            start, end = ref["start_line"], ref["end_line"]
            _require(type(start) is int and type(end) is int and 1 <= start <= end <= 1_000_000)
    return {item["level_id"]: item["ratio"] for item in criterion["levels"]}[level]


def _offline_scores(record, rubric):
    """Check stored decisions against v1 scoring rules, not the original inputs.

    Offline imports retain digests only for the tests and file inventory.
    A consistent level or line range does not authenticate the operator's evidence.
    """
    from decimal import Decimal, localcontext, ROUND_HALF_UP
    from .rubric_engine import decimal_text

    scoring = rubric["scoring"]
    _require(record["schema_version"] == "autograde.rubric.assessment.v1" and
             record["evidence_provenance"] == "operator_supplied_unverified" and
             record["maximum_points"] == scoring["maximum_points"])
    decisions = record["decisions"]
    _require(isinstance(decisions, list) and len(decisions) == len(rubric["criteria"]))
    with localcontext() as context:
        context.prec = 40
        earned = reviewed = Decimal(0)
        for criterion, decision in zip(rubric["criteria"], decisions, strict=True):
            ratio = _offline_decision(criterion, decision)
            if ratio is not None:
                maximum = Decimal(criterion["maximum_points"])
                points = maximum * Decimal(ratio)
                _require(decision["earned"] == decimal_text(points))
                earned += points
                reviewed += maximum
        states = {decision["status"] for decision in decisions}
        status = next((s for s in ("blocked", "pending", "review_required") if s in states), "evaluated")
        _require(record["status"] == status and record["partial_earned"] == decimal_text(earned)
                 and record["partial_maximum"] == decimal_text(reviewed))
        if status == "evaluated":
            unit = Decimal(1).scaleb(-scoring["decimal_places_display"])
            _require(record["total"] == decimal_text(earned) and
                     record["display_total"] == format(earned.quantize(unit, rounding=ROUND_HALF_UP), "f"))
        else:
            _require(record["total"] is None and record["display_total"] is None)


def _offline_results(db):
    count = 0
    for row in db.execute("SELECT * FROM rubric_assessments"):
        record = json.loads(row["result_json"])
        course = row["course_key"]
        definition = RubricStore._read(db, course, record["rubric_id"], record["rubric_version"])
        _common(row, record, definition)
        _require(definition["approved_at"] is not None)
        _offline_scores(record, definition["document"])
        _require(row["request_digest"] == content_hash(dict(
            rubric=definition["digest"], evidence=record["evidence_digest"],
            plan=record["plan_digest"], actor=record["assessed_by_local_operator"])))
        _require(db.execute("""
            SELECT 1 FROM source_receipts r JOIN test_evidence_runs t USING(course_key,submission_id)
            WHERE r.course_key=? AND r.submission_id=? AND r.assignment_id=? AND r.source_digest=?
              AND t.grading_run_id=? AND t.rubric_digest=?""",
            (course, row["submission_id"], record["assignment_id"], record["source_digest"],
             record["grading_run_id"], definition["digest"])).fetchone())
        count += 1
    return count


def _web_result(db, platform, row):
    course, sid = row["course_key"], row["submission_id"]
    key = (course, row["rubric_id"], row["version"])
    definition = RubricStore._read(db, *key)
    record, evidence = json.loads(row["result_json"]), json.loads(row["evidence_json"])
    _common(row, record, definition)
    _require(db.execute("""SELECT 1 FROM rubric_web_approvals
        WHERE course_key=? AND rubric_id=? AND version=? AND digest=?""", (*key, definition["digest"])).fetchone())
    _require(record["assessed_by"] == row["actor"] and
             all(review["reviewer_id"] == row["actor"] for review in evidence["reviews"]))
    _require(row["request_digest"] == content_hash(dict(actor=row["actor"], rubric=definition["digest"], evidence=evidence)))
    # Use the stored receipt, including earlier attempts. Current publication
    # eligibility may legitimately have changed after the review was saved.
    source = platform.execute("""SELECT r.source_digest FROM bundle_submission_requests r
        JOIN bundle_assignment_releases a USING(assignment_id)
        WHERE a.course_key=? AND r.submission_id=? AND r.assignment_id=? AND r.state!='rejected'""",
        (course, sid, record["assignment_id"])).fetchone()
    _require(source and source[0].removeprefix("sha256:") == record["source_digest"])
    source_id = "source_" + content_hash([sid, source[0]])
    _require(record["source_snapshot_id"] == source_id)
    status, run = record["test_evidence_status"], record["grading_run_id"]
    if not evidence["tests"]:
        _require(status == "not_applicable" and run == source_id)
    elif status in ("verified", "partially_verified"):
        _require(run.startswith("result_"))
    else:
        _require(status in ("pending", "score_only", "unavailable", "infrastructure_error"))
        _require(run.startswith("unverified_"))
        fallback = "infrastructure_error" if status == "infrastructure_error" else "pending"
        _require(all(case["status"] == fallback for case in evidence["tests"]))
    _require(record["record_kind"] == "private_instructor_assessment")
    _require(record["rubric_title"] == definition["document"]["title"])
    # Evaluate only stored declarative criteria and evidence. Web annotations
    # extend the pure decision, but cannot change its grade or references.
    expected = evaluate(definition["document"], evidence)
    for name, value in expected.items():
        if name not in ("decisions", "evidence_provenance"):
            _require(canonical(record[name]) == canonical(value))
    _require(record["evidence_provenance"] == "server_verified_source_and_authenticated_instructor")
    tests = {test["case_id"]: test for test in evidence["tests"]}
    for decision, saved, criterion in zip(expected["decisions"], record["decisions"],
                                           definition["document"]["criteria"], strict=True):
        if decision["reason_code"] == "operator_imported_review":
            decision["reason_code"] = "authenticated_instructor_review"
        decision["title"] = criterion["title"]
        if criterion["evaluator_kind"] == "deterministic":
            decision["tests"] = [tests[k] for k in criterion["evidence"]["case_ids"]]
        if decision["level_id"] is not None:
            level = {entry["level_id"]: entry for entry in criterion["levels"]}[decision["level_id"]]
            decision.update(level_description=level["description"], ratio=level["ratio"])
        _require(canonical(saved) == canonical(decision))


def inspect_rubrics(paths, platform, closed, manifest, previous):
    """Only return aggregate counts. Historical backups without this feature retain their format."""
    path = paths.root / CATALOG
    reference = previous / CATALOG if previous is not None else None
    try:
        enabled, personal = _configuration(paths.root, manifest)
        if not os.path.lexists(path):
            if enabled or (reference and os.path.lexists(reference)):
                _missing()
            return {}
        if "data/" + CATALOG not in manifest["databases"]:
            _missing()
        with _offline(path) as db:
            tables = _schema(db)
            if enabled and personal and not _WEB <= tables:
                _missing()
            _privacy(db, tables, closed)
            versions = _versions(db, tables)
            offline = _offline_results(db)
            web = 0
            if _WEB <= tables:
                for row in db.execute("SELECT * FROM rubric_web_assessments"):
                    _web_result(db, platform, row)
                    web += 1
            if reference is not None:
                if not os.path.lexists(reference):
                    _mismatch()
                _compare(db, tables, reference)
        return dict(rubric_versions=versions, rubric_web_assessments=web,
                    rubric_offline_assessments=offline, rubric_history_compared=previous is not None)
    except SnapshotCheckError:
        raise
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OSError,
            RecursionError, ArithmeticError, sqlite3.Error, csv.Error):
        raise SnapshotCheckError("rubric_history_invalid",
            "루브릭 기준·승인·평가 근거를 확인할 수 없습니다. 같은 시점의 수업 DB와 평가 저장소를 확인하세요.") from None
