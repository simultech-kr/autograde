"""Exercise the packaged switcher with real SQLite, moves, locks and process exits.

Synthetic payloads exercise each edition identity without credentials, builds or
services. Real release compatibility and backup readers are checked separately.
"""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Institutional maintenance requires POSIX locks.", allow_module_level=True)

from scripts.portal_update import interruptions_release as previous
from test_attachment_update import EDITIONS, distribution, packet, release  # noqa: F401
import test_classwork_update_recovery as legacy
import test_fast_update_recovery as recovery
import test_interruptions_update_recovery as sensors
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated as populated
import test_progress_update as switches


def _as_edition(trial, edition):
    # The shared harness assigns the standard label to both synthetic
    # manifests by default. Give only those two fixtures the requested label.
    launcher = trial.installed.__globals__
    for step, path in ((1, trial.root / "source"), (2, trial.root.parent / "new-release")):
        manifest = trial.ops._read(path / recovery.fixtures.deploy.EXPORT_MANIFEST)
        pin = trial.ops._manifest_digest(manifest)
        assert pin not in release.RELEASES
        trial.policy.RELEASES[pin] = launcher["MANIFESTS"][pin] = (edition, step)
        trial.policy.PAYLOADS[edition, step] = trial.ops._manifest_digest(trial.ops._wheel_payload(path))
    trial.edition = edition
    trial.verify = launcher["verify_result"]
    assert trial.installed(trial.root, "upgrade-plan") == (edition, 1)
    return trial


@pytest.fixture(params=EDITIONS)
def school(request, tmp_path, monkeypatch, populated, distribution):
    campus = _as_edition(recovery._campus(tmp_path, monkeypatch, distribution), request.param)
    (campus.root / "data/state.sqlite3").write_bytes(populated)
    legacy.migration._first_start_with_grant(campus)
    return campus


def _stop_at(edition, action, step):
    """Called only by the disposable child process below."""
    configure = recovery._configure

    def for_edition(base, patch):
        trial = _as_edition(configure(base, patch), edition)
        run = trial.run

        def publish_before_rollback(verb):
            result = run(verb)
            if action == "rollback" and verb == "upgrade":
                assert result["status"] == "upgraded"
                transactions._save_new_work(trial)
                print(sha256(trial.original[trial.root / "data/state.sqlite3"][1]).hexdigest(), flush=True)
            return result

        trial.run = publish_before_rollback
        return trial

    recovery._configure = for_edition
    stop = recovery._exit_after if action == "upgrade" else transactions._exit_during_rollback
    stop(Path.cwd(), step)


def _crash(school, action, step):
    here = Path(__file__).resolve().parent
    child = subprocess.run([
        sys.executable, "-IB", "-c", "import sys; sys.path[:0]=sys.argv[1:4]; "
        "import test_attachment_update_recovery as case; case._stop_at(*sys.argv[4:])",
        here, here.parents[1], here.parents[1] / "src", school.edition, action, step,
    ], cwd=school.root.parent, timeout=45, capture_output=True)
    assert child.returncode == 93, child.stderr
    if action == "rollback":
        # The score and the file added after the upgrade must survive a
        # rollback interrupted at any stage, including after commit.
        path = school.root / "data/state.sqlite3"
        contents = path.read_bytes()
        assert child.stdout.strip() == sha256(contents).hexdigest().encode()
        school.original[path] = school.original[path][0], contents
        path = school.root / "data/submissions"
        inode, body = school.original[path]
        school.original[path] = inode, body + transactions._student_file(school)
        transactions._verify_new_work(school)
    legacy._check_deadline(school)
    return school.root / school.ops.JOURNAL


@pytest.mark.parametrize("action,step", [(a, s) for a in ("upgrade", "rollback") for s in transactions._STEPS]
                         + [("rollback", "place-.venv")])
def test_recover_and_resume_after_process_exit(school, action, step):
    journal = _crash(school, action, step)
    start, end = (1, 2) if action == "upgrade" else (2, 1)
    transition = release.TRANSITION if start == 1 else release.REVERSE
    assert school.ops._read(journal)["reviewed_transition"] == transition
    assert school.installed(school.root, "recover-upgrade") == (school.edition, start)
    for command in ("upgrade", "upgrade-plan", "rollback", "rollback-plan"):
        with pytest.raises(ValueError, match="recover-upgrade"):
            school.installed(school.root, command)
    if step in ("place-source", "installed"):
        # A distinct transition uses the same starting schema and school
        # release. Its journal must never complete or undo this transaction.
        original = journal.read_bytes()
        wrong = previous.TRANSITION if start == 1 else previous.REVERSE
        recovery.fixtures.deploy.write_json(journal, dict(school.ops._read(journal), reviewed_transition=wrong))
        before = transactions._snapshot(school)
        with pytest.raises(ValueError):
            school.run("recover-upgrade")
        assert journal.exists() and transactions._snapshot(school) == before
        journal.write_bytes(original)
    committed = step == "installed"
    actual = end if committed else start
    result = school.run("recover-upgrade")
    school.verify("recover-upgrade", result, start, actual)
    assert result["status"] == ("switch-completed" if committed else "previous-restored")
    assert school.installed(school.root, "upgrade-plan") == (school.edition, actual)
    assert not journal.exists()
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    legacy._check_deadline(school)
    if not committed:
        result = school.run(action)
        school.verify(action, result, start, end)
        assert result["grading_at_switch"] == dict(sensors.EMPTY, waiting=int(action == "upgrade"))
        assert ("점검기 3판" in " ".join(result["next_steps"])) == (action == "upgrade")
    assert school.installed(school.root, "upgrade-plan") == (school.edition, end)
    legacy._check_deadline(school)
    if action == "rollback":
        transactions._verify_new_work(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
def test_interrupted_recovery_retains_exact_work(school, monkeypatch, action):
    journal = _crash(school, action, "place-source")
    move = school.ops._move

    def stop_after_move(source, dest):
        move(source, dest)
        raise InterruptedError("paused recovery")

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_move", stop_after_move)
        with pytest.raises(InterruptedError, match="paused recovery"):
            school.run("recover-upgrade")
    assert journal.exists()
    legacy._check_deadline(school)
    assert school.run("recover-upgrade")["status"] == "previous-restored"
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    legacy._check_deadline(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
def test_grading_state_must_match_across_both_backup_reads(school, monkeypatch, action):
    sensors.test_grading_counts_must_match_at_both_backup_boundaries(school, monkeypatch, action)


@pytest.mark.parametrize("kind", ["worker_interrupted", "sandbox_execution_failed"])
def test_no_implicit_regrade_on_switch(school, kind, monkeypatch):
    monkeypatch.setattr(sensors, "release", release)
    sensors.test_one_durable_receipt_across_upgrade_retry_rollback_and_reapply(school, kind)


def test_unknown_grading_state_blocks_switch(school, packet, tmp_path, monkeypatch):
    monkeypatch.setattr(sensors, "release", release)
    sensors.test_cannot_read_grading_state_preserves_records_and_returns_safe_guidance(school, packet, tmp_path)


def test_malformed_grading_evidence_refused(school):
    sensors.test_update_result_requires_exact_integer_counts(school)


@pytest.mark.parametrize("fault", ["build", "second-check", "portal"])
def test_interrupted_build_or_backup_preserves_school(school, monkeypatch, fault):
    switches.test_failed_upgrade_restores_previous_class(school, monkeypatch, fault)
    legacy._check_deadline(school)
