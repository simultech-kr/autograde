"""Run the direct update engine against a populated, disposable SQLite school.

Only installer pins, backup receipts, builds and runtime checks are substituted.
Use the packaged engine's real maintenance locks, program moves and recovery.
"""
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Institution maintenance requires POSIX locks.", allow_module_level=True)

from autograde import grading_recovery, operations_interruptions
from autograde.platform_state import PlatformStateStore
import test_classwork_update_recovery as legacy
import test_fast_update_recovery as recovery
from test_interruptions_update import distribution as distribution, packet as packet, release
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated as populated
import test_progress_update as switches


EMPTY = dict(interrupted=0, waiting=0, running=0, other_failures=0)


@pytest.fixture
def school(tmp_path, monkeypatch, populated, distribution):
    campus = switches._pin_fixtures(recovery._campus(tmp_path, monkeypatch, distribution))
    (campus.root / "data/state.sqlite3").write_bytes(populated)
    legacy.migration._first_start_with_grant(campus)
    campus.verify = runpy.run_path(str(campus.root.parent / "kit/maintain.py"))["verify_result"]
    return campus


def _transition(school, verb, expected):
    before, after = (1, 2) if verb == "upgrade" else (2, 1)
    plan = school.run(verb + "-plan")
    school.verify(verb + "-plan", plan, before, before)
    assert "grading_at_switch" not in plan
    result = school.run(verb)
    school.verify(verb, result, before, after)
    assert result["grading_at_switch"] == expected
    assert result["installed_version"] == release.COMMITS[after][:12]
    assert result["reviewed_transition"] == (release.TRANSITION if before == 1 else release.REVERSE)
    assert result["data_restored"] is result["started"] is result["proxy_changed"] is False
    assert result["backup_checks"] == 2 and result["schema_verification"] == legacy.PROOF
    assert ("점검기" in " ".join(result["next_steps"])) == any(expected.values())
    legacy._check_deadline(school)
    return result


def _submission(school):
    with school.ops._offline_state(school.root) as (db, _):
        row, = db.execute("""SELECT t.course_key,t.submission_id FROM bundle_submission_receipts t
                              JOIN bundle_submission_requests r USING (submission_id)
                              WHERE r.assignment_id='qa_queued' AND r.state='queued'""")
    return row


@pytest.mark.parametrize("kind", ["worker_interrupted", "sandbox_execution_failed"])
def test_one_durable_receipt_across_upgrade_retry_rollback_and_reapply(school, kind):
    path = school.root / "data/state.sqlite3"
    state = PlatformStateStore(path, initialize=False)
    course, sid = _submission(school)
    receipt = state.get_bundle_receipt(sid)
    state.transition_bundle_submission(sid, "running")
    failure = state.transition_bundle_submission(sid, "infra_failed", failure_code=kind,
                                                failure_message="private marker")
    school.original = recovery._private(school.root)
    result = _transition(school, "upgrade", dict(EMPTY, interrupted=1))
    assert all(key not in json.dumps(result) for key in ("private marker", sid, course))
    section, = operations_interruptions.by_course(path, 1)
    assert section["course_key"] == course and section["total"] == section["unresolved"] == 1
    assert section["worker" if kind == "worker_interrupted" else "sandbox"] == 1
    assert grading_recovery.recovery_details(state, course, sid)["blocked"] is None
    # The switch may not implicitly retry anything. Only an explicit instructor
    # request should change the state of the single original receipt.
    retry = grading_recovery.retry_interrupted(state, course_key=course, submission_id=sid,
                                                failure_at=failure.updated_at, actor_id="qa-teacher")
    assert operations_interruptions.by_course(path, 1) == []
    school.original = recovery._private(school.root)
    _transition(school, "rollback", dict(EMPTY, waiting=1))
    assert _submission(school) == (course, sid)
    transactions._save_new_work(school)
    _transition(school, "upgrade", EMPTY)
    transactions._verify_new_work(school)
    assert state.get_bundle_receipt(sid) == receipt
    with school.ops._offline_state(school.root) as (db, _):
        assert db.execute("SELECT retry_id,submission_id,failure_code FROM bundle_grading_retries").fetchall() == [
            (retry, sid, kind)]
    for action in ("upgrade", "upgrade-plan"):
        reply = school.run(action)
        school.verify(action, reply, 2, 2)
        assert reply["status"] == "up-to-date" and "grading_at_switch" not in reply


@pytest.mark.parametrize("target,field", [
    ("queued", "waiting"), ("running", "running"), ("infra_failed", "other_failures"),
    ("assessment_failed", "other_failures"),
])
def test_only_recoverable_failures_are_counted_as_interrupted(school, target, field):
    _, sid = _submission(school)
    state = PlatformStateStore(school.root / "data/state.sqlite3", initialize=False)
    if target != "queued":
        state.transition_bundle_submission(sid, "running")
    if field == "other_failures":
        state.transition_bundle_submission(sid, target, failure_code="unexpected", failure_message="private")
    school.original = recovery._private(school.root)
    _transition(school, "upgrade", {**EMPTY, field: 1})
    _transition(school, "rollback", {**EMPTY, field: 1})


def test_mixed_receipt_states_match_the_offline_checker_scope(school, tmp_path):
    # Exercise the complete SQL predicate independently of the normal state
    # machine, including brief in-between states and terminal records.
    root = tmp_path.resolve() / "mixed"
    folder = root / "data"
    folder.mkdir(mode=0o700, parents=True)
    path = folder / "state.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE bundle_submission_requests(state TEXT, failure_code TEXT)")
        db.executemany("INSERT INTO bundle_submission_requests VALUES(?,?)", [
            ("infra_failed", "worker_interrupted"), ("infra_failed", "sandbox_execution_failed"),
            ("infra_failed", "other"), ("assessment_failed", "worker_interrupted"),
            ("received", None), ("accepted", None), ("queued", None), ("running", None),
            ("graded", None), ("published", None), ("rejected", "invalid"),
        ])
    before = path.read_bytes()
    assert school.ops._grading_at_switch(root) == dict(interrupted=2, waiting=2, running=1, other_failures=3)
    assert list(folder.iterdir()) == [path] and path.read_bytes() == before


def test_update_result_requires_exact_integer_counts(school):
    result = school.run("upgrade")
    school.verify("upgrade", result, 1, 2)
    with pytest.raises(ValueError):
        school.verify("upgrade", {k: v for k, v in result.items() if k != "grading_at_switch"}, 1, 2)
    for broken in (None, [], {}, {"waiting": 1}, dict(EMPTY, detail="do not include"),
                   dict(EMPTY, running=False), dict(EMPTY, waiting=True), dict(EMPTY, other_failures=1.0),
                   dict(EMPTY, interrupted=-1), dict(EMPTY, waiting=2**63),
                   dict(EMPTY, waiting=2**63 - 1, running=1)):
        with pytest.raises(ValueError):
            school.verify("upgrade", dict(result, grading_at_switch=broken), 1, 2)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
def test_grading_counts_must_match_at_both_backup_boundaries(school, monkeypatch, action):
    if action == "rollback":
        school.run("upgrade")
    inspect = school.ops._grading_at_switch
    checks = []

    def changed(root):
        row = inspect(root)
        checks.append(row.copy())
        if len(checks) == 2:
            row.update(waiting=0, running=1)
        return row

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_grading_at_switch", changed)
        with pytest.raises(RuntimeError, match="기존 버전을 복구"):
            school.run(action)
    assert checks == [dict(EMPTY, waiting=1)] * 2
    assert not (school.root / school.ops.JOURNAL).exists()
    assert school.run(action + "-plan")["status"] == action + "-available"
    legacy._check_deadline(school)


def test_cannot_read_grading_state_preserves_records_and_returns_safe_guidance(school, packet, tmp_path):
    with closing(sqlite3.connect(school.root / "data/state.sqlite3")) as db, db:
        db.execute("ALTER TABLE bundle_submission_requests RENAME COLUMN failure_code TO private_marker")
    before = recovery._private(school.root)
    with pytest.raises(ValueError, match="grading_state_unverified") as err:
        school.run("upgrade")
    assert not (school.root / school.ops.JOURNAL).exists() and recovery._private(school.root) == before
    diagnostic = tmp_path / "diagnostic.py"
    with ZipFile(BytesIO(packet)) as z:
        diagnostic.write_bytes(z.read("assisted_diagnostics.py"))
    reply = runpy.run_path(str(diagnostic))["failure"]("upgrade", str(err.value))
    assert reply["code"] == "UPD-GRADING" and reply["release"] == release.COMMITS[2][:12]
    assert "백업" in reply["next_action"] and "제출" in reply["message"]
    assert "private_marker" not in json.dumps(reply)


@pytest.mark.parametrize("action,step", [(a, s) for a in ("upgrade", "rollback") for s in transactions._STEPS]
                         + [("rollback", "place-.venv")])
def test_process_interruption_then_recovery_and_retry(school, action, step):
    switches.test_durable_recovery(school, action, step)
    legacy._check_deadline(school)


@pytest.mark.parametrize("mode", ["build", "second-check", "portal"])
def test_failed_upgrade_resumes_previous_program(school, monkeypatch, mode):
    switches.test_failed_upgrade_restores_previous_class(school, monkeypatch, mode)
    legacy._check_deadline(school)


@pytest.mark.parametrize("fault", ["slot", "transition", "rollback", "payload", "edition"])
def test_reject_rollback_after_recovery_proof_changed(school, fault):
    switches.test_rollback_requires_exact_provenance(school, fault)
    legacy._check_deadline(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
@pytest.mark.parametrize("step", ["place-source", "installed"])
def test_intermediate_transition_cannot_consume_or_remove_this_journal(school, action, step):
    here = Path(__file__).resolve().parent
    result = subprocess.run([
        sys.executable, "-IB", "-c", "import sys; sys.path[:0]=sys.argv[1:4]; "
        "import test_progress_update as t; t._stop_at(*sys.argv[4:])",
        here, here.parents[1], here.parents[1] / "src", action, step,
    ], cwd=school.root.parent, timeout=45, capture_output=True)
    assert result.returncode == 93, result.stderr
    path = school.root / school.ops.JOURNAL
    original = path.read_bytes()
    journal = school.ops._read(path)
    assert journal["reviewed_transition"] == (release.TRANSITION if action == "upgrade" else release.REVERSE)
    wrong = legacy.release.TRANSITION if action == "upgrade" else legacy.release.REVERSE
    recovery.fixtures.deploy.write_json(path, dict(journal, reviewed_transition=wrong))
    before = transactions._snapshot(school)
    with pytest.raises(ValueError):
        school.run("recover-upgrade")
    assert transactions._snapshot(school) == before and path.is_file()
    path.write_bytes(original)
    assert school.run("recover-upgrade")["status"] == ("switch-completed" if step == "installed"
                                                      else "previous-restored")
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    legacy._check_deadline(school)
