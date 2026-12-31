"""Interrupt the reviewed program switch on an isolated, populated SQLite school.

The harness substitutes installer pins, builds, startup probes and snapshot
receipts. SQLite migrations, locks, journals, moves and recovery are real.
"""
from contextlib import closing
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("The offline institution updater uses POSIX locks.", allow_module_level=True)

from scripts.portal_update import classwork_release as release, deadlines_release as prior
from test_classwork_update import distribution as distribution, packet as packet
import test_deadlines_recovery as migration
from test_deadlines_recovery import engine as engine, school as unstarted
import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated as populated, verify_class
import test_progress_update as switches


PROOF = dict(verified=True, from_schema=29, to_schema=29, data_changed=False)


@pytest.fixture
def school(tmp_path, monkeypatch, populated, distribution):
    trial = switches._pin_fixtures(recovery._campus(tmp_path, monkeypatch, distribution))
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    migration._first_start_with_grant(trial)
    return trial


def _check_deadline(school):
    verify_class(school)
    with school.ops._offline_state(school.root) as (db, _):
        assert db.execute("SELECT max(version) FROM platform_schema_migrations").fetchone() == (29,)
        assert db.execute("""SELECT assignment_id,reason FROM bundle_student_deadline_changes
                             WHERE new_due_at > old_due_at""").fetchall() == [("qa_urgent", "equipment outage")]


def test_previous_migration_must_start_first_and_can_never_be_rolled_back(unstarted, distribution, monkeypatch):
    # Start with a real earlier journal commit. A schema 28 runtime remains
    # in releases/. This updater can only return to its own schema 29 slot.
    migration._upgrade(unstarted)
    root = unstarted.root
    base = root.parent
    record = root / unstarted.ops.RECORD
    old_state = unstarted.ops._read(record)
    assert old_state["reviewed_transition"] == prior.TRANSITION and not old_state["rollback_supported"]
    old_runtime = root / "releases" / old_state["previous"]["slot"]
    original = transactions._snapshot(SimpleNamespace(root=old_runtime))
    for name in ("kit", "new-release"):
        (base / name).rename(base / ("previous-" + name))
    recovery.fixtures._synthetic_source(base / "new-release", "new", rubrics=True)
    distribution.install_tool(base / "kit")
    school = switches._pin_fixtures(recovery._configure(base, monkeypatch))
    before = record.read_bytes()
    with pytest.raises(ValueError, match="schema_source_unverified"):
        school.run("upgrade")
    assert record.read_bytes() == before
    verify_class(unstarted)
    migration._first_start_with_grant(school)
    for verb in ("rollback-plan", "rollback"):
        with pytest.raises(ValueError):
            school.run(verb)
    assert school.run("upgrade")["schema_verification"] == PROOF
    assert school.run("rollback")["schema_verification"] == PROOF
    assert school.ops._read(record)["source_manifest"] == old_state["source_manifest"]
    assert transactions._snapshot(SimpleNamespace(root=old_runtime)) == original
    with pytest.raises(ValueError):
        school.run("rollback")
    _check_deadline(school)


def test_no_op_and_retained_program_preserve_latest_work(school, monkeypatch):
    launcher = runpy.run_path(str(school.root.parent / "kit/maintain.py"))
    receipts = []

    def verify(root, args, version):
        receipts.append((args.command, version))
        return f"snapshot-{version}", {"assignments": 6}

    monkeypatch.setattr(school.ops, "_verify_backup", verify)
    for action, transition, status in (("upgrade", release.TRANSITION, "upgraded"),
                                       ("rollback", release.REVERSE, "rolled-back")):
        before_step = 1 if action == "upgrade" else 2
        plan = school.run(action + "-plan")
        launcher["verify_result"](action + "-plan", plan, before_step, before_step)
        assert plan["compatibility"]["reviewed_transition"] == transition
        assert plan["backup_required"] is True
        result = school.run(action)
        launcher["verify_result"](action, result, before_step, 3 - before_step)
        assert result["installed_version"] == release.COMMITS[3 - before_step][:12]
        assert result["proxy_changed"] is False
        with pytest.raises(ValueError):
            launcher["verify_result"](action, dict(result, backup_checks=1), before_step, 3 - before_step)
        assert receipts == [(action, plan["current_release"])] * 2
        receipts.clear()
        assert result["status"] == status and result["schema_verification"] == PROOF
        assert result["data_restored"] is result["started"] is result["migration_required"] is False
        assert result["backup_checks"] == 2 and result["portal_assets_verified"] is True
        _check_deadline(school)
        if action == "upgrade":
            transactions._save_new_work(school)
            before = transactions._snapshot(school)
            for command in ("upgrade-plan", "upgrade"):
                noop = school.run(command)
                launcher["verify_result"](command, noop, 2, 2)
                assert noop["requested_version"] == noop["installed_version"] == release.COMMITS[2][:12]
                assert noop["status"] == "up-to-date" and noop["backup_required"] is False
            assert not receipts and transactions._snapshot(school) == before
            for name in ("prerequisites", "build_runtime"):
                monkeypatch.setattr(recovery.fixtures.deploy, name, lambda *_: pytest.fail("unexpected rebuild"))
    transactions._verify_new_work(school)
    assert school.run("upgrade-plan")["status"] == "upgrade-available"


@pytest.mark.parametrize("field,value", [
    ("deployment", "cloud"), ("http_server", "wsgi"), ("instructor_assignment_languages", "cpp"),
])
def test_wrong_profile_cannot_plan_or_update(school, field, value):
    profile = school.ops._read(school.root / "deployment.json")
    profile[field] = value
    for command in ("upgrade-plan", "upgrade", "rollback-plan", "rollback", "recover-upgrade"):
        args = SimpleNamespace(command=command, source_root=school.root.parent / "new-release")
        with pytest.raises(ValueError, match="Python"):
            school.ops.switch(profile, args, recovery.fixtures.deploy)
    _check_deadline(school)


@pytest.mark.parametrize("sql", [
    "DELETE FROM platform_schema_migrations WHERE version=28",
    "INSERT INTO platform_schema_migrations VALUES (30,'future')",
    "UPDATE platform_schema_migrations SET applied_at='' WHERE version=29",
    "DROP TRIGGER trg_student_deadline_immutable",
    "DROP TRIGGER trg_submission_guidance_identity",
    "DELETE FROM platform_roster_bootstrap",
])
def test_schema_or_roster_incomplete_blocks_before_program_move(school, sql, monkeypatch):
    with closing(sqlite3.connect(school.root / "data/state.sqlite3")) as db, db:
        db.execute(sql)
    monkeypatch.setattr(school.ops, "_move", lambda *_: pytest.fail("unexpected program move"))
    before = recovery._private(school.root)
    with pytest.raises(ValueError, match="schema_source_unverified|roster_initialization_missing"):
        school.run("upgrade")
    assert not (school.root / school.ops.JOURNAL).exists()
    assert recovery._private(school.root) == before


@pytest.mark.parametrize("action,step", [(op, part) for op in ("upgrade", "rollback")
                                         for part in transactions._STEPS] + [("rollback", "place-.venv")])
def test_interruption_and_repeat_recovery_preserve_existing_class(school, action, step):
    switches.test_durable_recovery(school, action, step)
    _check_deadline(school)


@pytest.mark.parametrize("failure", ["build", "second-check", "portal"])
def test_failed_build_stale_backup_or_portal_restores_previous_class(school, monkeypatch, failure):
    switches.test_failed_upgrade_restores_previous_class(school, monkeypatch, failure)
    _check_deadline(school)


@pytest.mark.parametrize("fault", ["slot", "transition", "rollback", "payload", "edition"])
def test_rollback_requires_exact_provenance(school, fault):
    switches.test_rollback_requires_exact_provenance(school, fault)
    _check_deadline(school)


@pytest.mark.parametrize("change", [{"verified": 1}, {"data_changed": 0}, {"from_schema": 28}, {"extra": True}])
def test_malformed_schema_proof_blocks_rollback(school, change):
    assert school.run("upgrade")["status"] == "upgraded"
    record = school.root / school.ops.RECORD
    state = school.ops._read(record)
    recovery.fixtures.deploy.write_json(record, dict(state, schema_verification={**PROOF, **change}))
    before = transactions._snapshot(school)
    for command in ("rollback-plan", "rollback"):
        with pytest.raises(ValueError):
            school.run(command)
    assert transactions._snapshot(school) == before
    _check_deadline(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
@pytest.mark.parametrize("step,change", [("place-source", "direction"), ("installed", "direction"),
                                          ("installed", "saved-runtime")])
def test_recovery_retains_evidence_until_direction_and_retained_runtime_match(school, action, step, change):
    here = Path(__file__).resolve().parent
    repo = here.parents[1]
    result = subprocess.run([
        sys.executable, "-IB", "-c", "import sys; sys.path[:0]=sys.argv[1:4]; "
        "import test_progress_update as t; t._stop_at(*sys.argv[4:])",
        here, repo, repo / "src", action, step,
    ], cwd=school.root.parent, timeout=45, capture_output=True)
    assert result.returncode == 93, result.stderr
    journal = school.root / school.ops.JOURNAL
    entry = school.ops._read(journal)
    assert entry["reviewed_transition"] == (release.TRANSITION if action == "upgrade" else release.REVERSE)
    if change == "direction":
        path = journal
        saved = path.read_bytes()
        wrong = release.REVERSE if action == "upgrade" else release.TRANSITION
        recovery.fixtures.deploy.write_json(path, dict(entry, reviewed_transition=wrong))
    else:
        path = school.root / "releases" / entry["outgoing"] / ".venv/bin/python"
        saved = path.read_bytes()
        path.write_bytes(b"different runtime")
    before = transactions._snapshot(school)
    with pytest.raises(ValueError):
        school.run("recover-upgrade")
    assert transactions._snapshot(school) == before and journal.is_file()
    path.write_bytes(saved)
    assert school.run("recover-upgrade")["status"] == ("switch-completed" if step == "installed"
                                                      else "previous-restored")
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    _check_deadline(school)
