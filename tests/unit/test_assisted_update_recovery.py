"""Diagnose actual program switches on a disposable, populated SQLite classroom.

Use the reviewed connection engine and the existing synthetic builds and backup
receipts. No web listener, package manager, or production installation is needed.
"""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("Institution maintenance uses POSIX locks", allow_module_level=True)

import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated as populated, verify_class
from test_progress_update import Distribution, _pin_fixtures
from test_upgrade_backup import RELEASE, _inventory, site as site
from scripts.portal_update import connection_release
from scripts.portal_update.assisted_diagnostics import failure


@pytest.fixture
def school(tmp_path, monkeypatch, populated):
    trial = _pin_fixtures(recovery._campus(tmp_path, monkeypatch, Distribution(connection_release)))
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)
    return trial


def _diagnose(operation, error, code, state):
    # Build and deploy subprocesses may print private course data on either stream.
    reply = failure(operation, str(error), stdout=b"fake-private-answer", stderr=b"fake-private-login")
    assert reply["ok"] is False and reply["code"] == code and reply["state"] == state
    assert reply["message"] and "fake-private-" not in json.dumps(reply)


def test_stale_backup_and_wrong_digest_are_distinct_before_switch(site, tmp_path, monkeypatch):
    root, _, _, backup = site
    first, latest = backup(), backup()
    kit = tmp_path.resolve() / "kit"
    Distribution(connection_release).install_tool(kit)
    _, ops, _ = recovery._load(kit, monkeypatch)

    # Run the packaged checker on real archives with the test interpreter.
    # This separate backup fixture has no installed virtual environment.
    def check(command, **kwargs):
        assert command[:2] == [root / ".venv/bin/python", "-IB"]
        source = Path(__file__).resolve().parents[2] / "src"
        bootstrap = ("import runpy, sys; sys.path.insert(0, sys.argv.pop(1)); "
                     "sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')")
        return subprocess.run([sys.executable, "-IB", "-c", bootstrap, source, *command[2:]], **kwargs)

    monkeypatch.setattr(ops, "subprocess", SimpleNamespace(run=check, SubprocessError=subprocess.SubprocessError))
    before = _inventory(root)
    for receipt, digest, reason, code in (
        (first, first["sha256"], "backup_not_latest", "UPD-BACKUP-STALE"),
        (latest, "0" * 64, "backup_digest_mismatch", "UPD-BACKUP"),
    ):
        args = SimpleNamespace(backup=Path(receipt["archive"]), backup_sha256=digest)
        with pytest.raises(RuntimeError, match=reason) as caught:
            ops._verify_backup(root, args, RELEASE)
        _diagnose("upgrade", caught.value, code, "unknown")
        assert _inventory(root) == before
    valid = SimpleNamespace(backup=Path(latest["archive"]), backup_sha256=latest["sha256"])
    assert ops._verify_backup(root, valid, RELEASE)[0] == latest["snapshot_id"]
    assert _inventory(root) == before


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
@pytest.mark.parametrize("fault,code", [("second-backup", "UPD-BACKUP"), ("web", "UPD-WEB-START")])
def test_restored_program_and_new_work_survive_retry(school, monkeypatch, action, fault, code):
    root, ops = school.root, school.ops
    if action == "rollback":
        assert school.run("upgrade")["status"] == "upgraded"
        transactions._save_new_work(school)
    before = school.installed(root, "upgrade-plan")
    original = (root / ops.RECORD).read_bytes()

    def failed_web_start(tool, root, *_):
        # The real probe observes a child exiting without announcing a port.
        assert ops._read(root / ops.RECORD)["status"] == "switching"
        ops._check_next(tool, root / "source/web", "/usr/bin/false")

    with monkeypatch.context() as patch:
        if fault == "second-backup":
            receipts = iter([("same", {"submission_receipts": n}) for n in (1, 2)])
            patch.setattr(ops, "_verify_backup", lambda *_: next(receipts))
        else:
            patch.setattr(ops, "_runtime_check", failed_web_start)
        with pytest.raises(RuntimeError, match="기존 버전을 복구했습니다") as caught:
            school.run(action)

    _diagnose(action, caught.value, code, "previous_restored")
    assert not (root / ops.JOURNAL).exists() and (root / ops.RECORD).read_bytes() == original
    assert school.installed(root, "upgrade-plan") == before
    assert school.run(action + "-plan")["status"] == action + "-available"
    if action == "upgrade":
        verify_class(school)
        assert school.run("upgrade")["status"] == "upgraded"
        transactions._save_new_work(school)
    transactions._verify_new_work(school)
    restored = school.run("rollback")
    assert restored["status"] == "rolled-back" and restored["backup_checks"] == 2
    assert restored["started"] is restored["data_restored"] is False
    assert school.installed(root, "upgrade-plan") == ("standard", school.previous)
    transactions._verify_new_work(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
def test_diagnosis_leaves_interrupted_switch_for_explicit_recovery(school, action):
    # Exit while the incoming source is active and before the commit, releasing
    # all locks without running the engine's automatic recovery handler.
    here = Path(__file__).resolve().parent
    script = ("import sys; sys.path[:0]=sys.argv[1:4]; import test_progress_update as case; "
              "case._stop_at(sys.argv[4], 'place-source')")
    proc = subprocess.run([sys.executable, "-IB", "-c", script, here, here.parents[1],
                           here.parents[1] / "src", action], cwd=school.root.parent, timeout=45, capture_output=True)
    assert proc.returncode == 93
    journal = school.root / school.ops.JOURNAL
    pending = journal.read_bytes()
    with pytest.raises(ValueError, match="recover-upgrade") as caught:
        school.installed(school.root, "upgrade-plan")
    _diagnose("upgrade-plan", caught.value, "UPD-RECOVER", "recovery_required")
    assert journal.read_bytes() == pending
    verify_class(school)
    result = school.run("recover-upgrade")
    assert result["status"] == "previous-restored" and result["started"] is False
    assert not journal.exists() and school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    assert school.run(action + "-plan")["status"] == action + "-available"
    verify_class(school)
