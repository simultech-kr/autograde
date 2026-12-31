"""Interruption trial guards and evidence checks. Never starts a daemon or VM."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sqlite3
import sys

import pytest

if os.name != "posix":
    pytest.skip("VM tests require POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import engine_fault84 as fault
    from practice import engine_fault84_guest as guest
    from practice import engine_fault84_session as session
finally:
    sys.path[:] = original


def sample():
    disk, digest = fault.disk_image()
    serial = "\n".join([*fault.events(), "[UNIT83] receipt " + digest, "VZ OK", "STOP", ""]).encode()
    return disk, serial


def test_scoped_exercise_and_approved_programs():
    assert guest.FIXTURE_SHA is None
    original = fault.portal.programs()
    patched = fault.programs()
    assert set(patched) - set(original) == {"engine-fault84.py"}
    assert {name for name in original if original[name] != patched[name]} == {"assemble", "engine-unit83.service"}
    assert b"/opt/engine-fault84.py" in patched["engine-unit83.service"]
    assert fault.QA.encode() in patched["engine-fault84.py"]
    assert b"networkDevices" not in patched["boot.swift"]
    source = dict(fault.portal.FRESH._fixtures())[fault.portal.SOURCE]
    body = fault.focus(source)
    assert body.count(b"with running():") == 1
    assert body.index(b"trial = _course(") < body.index(b"exercise_faults(") < body.index(b"assert len(routes)")
    assert b'restart_engine(root)' not in body and b'root.rename(' not in body
    with pytest.raises(ValueError):
        fault.focus(source + b"\n")


def test_unknown_vm_directory_refused(tmp_path):
    with pytest.raises(ValueError):
        fault.exercise(tmp_path / "guest", tmp_path, tmp_path, tmp_path)


def interrupted():
    new = dict(submission_id="new", assignment_id="course", source_sha256="digest", received_at="then")
    prior = ("old", 100, "different")
    failed = dict(new, state="infra_failed", failure=dict(code="sandbox_execution_failed"),
                  previous_best=dict(submission_id="old", score=100))
    latest = dict(submission_id="new", state="infra_failed", code_version="digest", received_at="then",
                  grading_interrupted=True, previous_best_id="old", previous_best_score=100, score=None, published_at=None)
    return new, failed, latest, prior


def test_separate_failure_and_previous_best():
    session.failure_visible(*interrupted())


@pytest.mark.parametrize("index,key,value", [
    (1, "state", "published"), (1, "failure", {"code": "other"}), (1, "received_at", "newer"),
    (1, "source_sha256", "different"), (1, "submission_id", "old"),
    (1, "previous_best", {"submission_id": "old", "score": 0}), (2, "published_at", "then"),
    (2, "state", "accepted"), (2, "grading_interrupted", False), (2, "score", 0), (2, "score", 100),
    (2, "code_version", "different"), (2, "submission_id", "old"), (2, "previous_best_id", "new"),
])
def test_no_reuse_of_zero_old_grade_or_previous_source(index, key, value):
    data = interrupted()
    data[index][key] = value
    with pytest.raises(AssertionError):
        session.failure_visible(*data)


def test_query_only_receipt_unchanged_after_exactly_one_retry(tmp_path):
    db = tmp_path / "state.sqlite3"
    connection = sqlite3.connect(db)
    try:
        connection.executescript("""
        CREATE TABLE bundle_submission_receipts(receipt_id,submission_id,source_digest,received_at,assignment_id,student_id);
        CREATE TABLE bundle_grading_retries(submission_id,failure_code);
        CREATE TABLE bundle_submission_results(submission_id,score);
        INSERT INTO bundle_submission_receipts VALUES('receipt','id','digest','then','assignment',1);
        """)
        raw = db.read_bytes()
        submitted = {"source_sha256":"digest", "received_at":"then"}
        prior = session.receipt(db, "id", submitted, after=False)
        assert prior[1] == 1 and db.read_bytes() == raw
        connection.executescript("""
        INSERT INTO bundle_grading_retries VALUES('id','sandbox_execution_failed');
        INSERT INTO bundle_submission_results VALUES('id',60);
        """)
        assert session.receipt(db, "id", submitted, after=True) == prior
        with pytest.raises(AssertionError):
            session.receipt(db, "id", submitted, after=False)
        connection.executescript("INSERT INTO bundle_grading_retries VALUES('id','sandbox_execution_failed');")
        with pytest.raises(AssertionError):
            session.receipt(db, "id", submitted, after=True)
    finally:
        connection.close()


def test_failure_report_only_contains_static_stage_identifiers():
    prefix = fault.events()[:8]
    serial = "\n".join([*prefix, "[FAULT84] unexpected HTTP503", "[FAULT84] failure ValueError 0:65",
                        "[FAULT84] otherwise-private", "ignored", "[UNIT83] failed ValueError line 92"]).encode()
    result = fault.failure(serial)
    assert result["passed"] is False and result["matched"] == prefix
    assert result["next_expected"] == fault.events()[8]
    assert "HTTP503" in json.dumps(result) and "otherwise-private" not in json.dumps(result)


@pytest.mark.parametrize("anchor", [
    "baseline", "offline-ready", "stopped", "offline-accepted", "offline-separate", "offline-persisted",
    "offline-interrupted", "offline-requested", "offline-recovered", "running-accepted", "managed-running",
    "running-persisted", "running-interrupted", "running-requested", "running-recovered", "clean", "history", "STOP"
])
def test_required_stages(anchor):
    disk, serial = sample()
    with pytest.raises(ValueError):
        fault.receipt(disk, serial.replace(anchor.encode(), b"omitted", 1))


@pytest.mark.parametrize("key,bad", [
    ("formal_receipts", 6), ("portal_starts", 2), ("source_hashes_verified", 2), ("interrupted_receipts", 1),
    ("scores", [60, 100, 0, 60]), ("mfa", 1), ("residual_mounts", 2), ("orphan_containers", False)
])
def test_no_claim_before_both_receipts_are_recovered(key, bad):
    _, serial = sample()
    body = deepcopy(fault.profile())
    body[key] = bad
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    modified = (fault.unit.HEADER.ljust(512, b"\0") + raw).ljust(fault.unit.DISK_SIZE, b"\0")
    with pytest.raises(ValueError):
        fault.receipt(modified, serial)


def test_replay_and_private_disk_must_match(tmp_path):
    raw = tmp_path / "private"
    raw.mkdir(mode=0o700)
    disk, serial = sample()
    result = dict(fault.receipt(disk, serial), temporary_file_bytes=17 << 30)
    (raw / "report.raw").write_bytes(disk)
    (raw / "guest.log").write_bytes(serial)
    (raw / "verified.json").write_text(json.dumps(result))
    summary = dict(result, scratch_removed=True)
    (raw / "summary.json").write_text(json.dumps(summary))
    (tmp_path / "console.json").write_text(json.dumps(serial.decode()))
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    assert fault.verify(raw) == fault.verify(tmp_path, replay=True) == summary
    assert summary["production_approved"] is False and summary["observed"]["recovery"]["same_receipt_record"] is True
    (raw / "preserve").write_text("test")
    with pytest.raises(ValueError):
        fault.verify(raw)
    assert (raw / "preserve").exists()
