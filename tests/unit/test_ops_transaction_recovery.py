"""Fault injection for the generated .50 ↔ .51 and .51 ↔ .52 switchers.

The course, its SQL transactions, runtime directories, locks and journals are
real temporary fixtures. The shared harness substitutes release pins, package
builds, startup probes and backup receipts. No server, daemon or network.
"""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("Institution maintenance runs on POSIX", allow_module_level=True)

import test_fast_update_recovery as recovery
from test_portal_ux_update import populated, verify_class
from scripts import build_operations_update as updates


@pytest.fixture(params=[51, 52], ids=["50-to-51", "51-to-52"])
def school(tmp_path, monkeypatch, populated, request):
    builder = updates.PORTAL_51 if request.param == 51 else updates.PORTAL_52
    trial = recovery._campus(tmp_path, monkeypatch, builder)
    assert (trial.previous, trial.target) == (request.param - 1, request.param)
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)
    return trial


def _student_file(school):
    return f"\nnew student file on .{school.target}\n".encode()


def _save_new_work(school):
    """Publish a queued result after upgrade. A program rollback must retain it."""
    from autograde.platform_state import PlatformStateStore

    with school.ops._offline_state(school.root) as (db, _):
        (submission,), = db.execute(
            "SELECT submission_id FROM bundle_submission_requests WHERE assignment_id='qa_queued' AND state='queued'")
    store = PlatformStateStore(school.root / "data/state.sqlite3", initialize=False)
    store.transition_bundle_submission(submission, "running")
    store.record_bundle_graded_result(submission, result_id="after_upgrade", score=87, max_score=100)
    store.publish_bundle_result(submission)
    with (school.root / "data/submissions").open("ab") as stream:
        stream.write(_student_file(school))
    school.original = recovery._private(school.root)


def _verify_new_work(school):
    verify_class(school)
    with school.ops._offline_state(school.root) as (db, _):
        assert db.execute("SELECT score FROM bundle_submission_results "
                          "WHERE result_id='after_upgrade' AND published_at IS NOT NULL").fetchall() == [(87,)]
    assert (school.root / "data/submissions").read_bytes().endswith(_student_file(school))


def _snapshot(school):
    return {path: (path.lstat().st_ino, path.lstat().st_mtime_ns) for path in school.root.rglob("*")}


def test_offline_rollback_keeps_work_published_after_upgrade(school, monkeypatch):
    def no_build(*_):
        pytest.fail("Offline rollback must reuse the retained program and runtime")

    assert school.run("upgrade")["status"] == "upgraded"
    _save_new_work(school)
    deploy = recovery.fixtures.deploy
    before = _snapshot(school)
    plan = school.run("rollback-plan")
    assert plan["status"] == "rollback-available"
    assert plan["backup_required"] is True and plan["backup_verified"] is False
    assert plan["compatibility"]["reviewed_transition"] == f"portal-r10.49.{school.target}-r10.49.{school.previous}"
    assert _snapshot(school) == before
    monkeypatch.setattr(deploy, "prerequisites", no_build)
    monkeypatch.setattr(deploy, "build_runtime", no_build)
    checks = []

    def verify(root, args, release):
        checks.append((root, args.command, release))
        return f"latest-on-{school.target}", {"assignments": 6}

    monkeypatch.setattr(school.ops, "_verify_backup", verify)
    result = school.run("rollback")
    assert checks == [(school.root, "rollback", plan["current_release"])] * 2
    assert result["status"] == "rolled-back" and result["started"] is result["data_restored"] is False
    assert result["schema_verification"]["data_changed"] is False
    assert school.installed(school.root, "upgrade-plan") == ("standard", school.previous)
    _verify_new_work(school)
    for action in ("rollback-plan", "rollback"):
        with pytest.raises(ValueError):
            school.run(action)
    assert school.run("upgrade-plan")["status"] == "upgrade-available"
    verify_class(school)


def _exit_during_rollback(base, step):
    # Configure while the earlier installation is still in place, so the harness registers the
    # fingerprints of both releases. The abrupt exit drops real process locks.
    trial = recovery._configure(base, pytest.MonkeyPatch())
    assert trial.run("upgrade")["status"] == "upgraded"
    ops, root = trial.ops, trial.root
    if trial.target == 52:
        # Prove that an interrupted rollback preserves even work done on .52.
        # Flush the pre-rollback digest before os._exit bypasses normal cleanup.
        _save_new_work(trial)
        print(sha256(trial.original[root / "data/state.sqlite3"][1]).hexdigest(), flush=True)
    publish, move = ops._publish, ops._move

    def save(tool, path, content):
        publish(tool, path, content)
        if ((path == root / ops.JOURNAL and step == "journal")
                or (path == root / ops.RECORD and content["status"] == step)):
            os._exit(93)

    def rename(src, dst):
        move(src, dst)
        if step == ("park-" if src.parent == root else "place-") + src.name:
            os._exit(93)

    ops._publish, ops._move = save, rename
    trial.run("rollback")


def _crash(school, action, step):
    if action == "upgrade":
        recovery._crash(school, step)
        return
    program = ("import pathlib,sys; sys.path[:0]=sys.argv[1:4]; "
               "import test_ops_transaction_recovery as case; "
               "case._exit_during_rollback(pathlib.Path.cwd(),sys.argv[4])")
    here = Path(__file__).resolve().parent
    process = subprocess.run([sys.executable, "-IB", "-c", program, here, here.parents[1],
                              here.parents[1] / "src", step], cwd=school.root.parent,
                             timeout=30, capture_output=True)
    assert process.returncode == 93, process.stderr
    if school.target == 52:
        database = school.root / "data/state.sqlite3"
        submissions = school.root / "data/submissions"
        new_db = database.read_bytes()
        assert sha256(new_db).hexdigest() == process.stdout.decode().strip()
        school.original[database] = school.original[database][0], new_db
        inode, old_files = school.original[submissions]
        school.original[submissions] = inode, old_files + _student_file(school)
        _verify_new_work(school)
    assert school.installed(school.root, "recover-upgrade") == ("standard", school.target)
    for blocked in ("rollback-plan", "rollback", "upgrade-plan", "upgrade"):
        with pytest.raises(ValueError, match="recover-upgrade"):
            school.installed(school.root, blocked)
    verify_class(school)


_STEPS = ("journal", "switching", "park-source", "park-.venv", "place-source", "installed")


@pytest.mark.parametrize("action,step", [("upgrade", step) for step in _STEPS] +
                         [("rollback", step) for step in (*_STEPS, "place-.venv")])
def test_interrupted_change_has_one_commit_point_and_can_be_retried(school, action, step):
    start, end = ((school.previous, school.target) if action == "upgrade"
                  else (school.target, school.previous))
    _crash(school, action, step)
    committed = step == "installed"
    restored = school.run("recover-upgrade")
    assert restored["status"] == ("switch-completed" if committed else "previous-restored")
    assert restored["started"] is False
    assert school.installed(school.root, "upgrade-plan") == ("standard", end if committed else start)
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    verify_class(school)
    if not committed:
        result = school.run(action)
        assert result["status"] == ("upgraded" if action == "upgrade" else "rolled-back")
        assert result["backup_checks"] == 2 and result["schema_verification"]["data_changed"] is False
    assert school.installed(school.root, "upgrade-plan") == ("standard", end)
    assert school.run("upgrade-plan")["status"] == ("up-to-date" if end == school.target else "upgrade-available")
    verify_class(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
@pytest.mark.parametrize("step", ["place-source", "installed"])
@pytest.mark.parametrize("damage", ["target", "other-edition", "previous-slot"])
def test_mismatched_recovery_never_moves_a_program_or_forgets_the_journal(
        school, action, step, damage, monkeypatch):
    _crash(school, action, step)
    root, ops = school.root, school.ops
    journal = root / ops.JOURNAL
    log = ops._read(journal)
    deploy = recovery.fixtures.deploy
    if damage == "target":
        deploy.write_json(journal, dict(log, target_release="math-" + "0" * 16))
    elif damage == "other-edition":
        manifest = ops._read(root / "source" / deploy.EXPORT_MANIFEST)
        monkeypatch.setitem(school.policy.RELEASES, ops._manifest_digest(manifest),
                            ("google", school.target if action == "upgrade" else school.previous))
    else:
        # Keep a valid-looking alternate slot name. The journal must still
        # resolve to the retained program of this exact transaction.
        impostor = "a" * 32
        (root / "releases" / impostor).mkdir(mode=0o700)
        key = "incoming" if action == "rollback" else "outgoing"
        original = root / "releases" / log[key] / ops.RECORD
        (root / "releases" / impostor / ops.RECORD).write_bytes(original.read_bytes())
        deploy.write_json(journal, dict(log, **{key: impostor}))
    before = _snapshot(school), journal.read_bytes()
    with pytest.raises(ValueError):
        school.run("recover-upgrade")
    assert (_snapshot(school), journal.read_bytes()) == before
    verify_class(school)


@pytest.mark.parametrize("action,step", [("upgrade", step) for step in range(1, 4)] +
                         [("rollback", step) for step in range(1, 5)])
def test_recovery_itself_can_be_interrupted_after_any_move(school, monkeypatch, action, step):
    _crash(school, action, "place-.venv" if action == "rollback" else "place-source")
    moves = []
    move = school.ops._move

    def pause(source, destination):
        move(source, destination)
        moves.append(destination)
        if len(moves) == step:
            raise InterruptedError("second power loss")

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_move", pause)
        with pytest.raises(InterruptedError, match="second power loss"):
            school.run("recover-upgrade")
    assert (school.root / school.ops.JOURNAL).is_file()
    verify_class(school)
    assert school.run("recover-upgrade")["status"] == "previous-restored"
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    assert school.run(action + "-plan")["status"] == action + "-available"
    assert school.run(action)["status"] == ("rolled-back" if action == "rollback" else "upgraded")
    verify_class(school)


@pytest.mark.parametrize("action", ["upgrade", "rollback"])
def test_changed_second_backup_receipt_cancels_switch_and_keeps_original(school, action, monkeypatch):
    if action == "rollback":
        school.run("upgrade")
        _save_new_work(school)
    proofs = iter([("same-id", {"assignments": 7}), ("same-id", {"assignments": 8})])
    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_verify_backup", lambda *_: next(proofs))
        with pytest.raises(RuntimeError, match="backup_mismatch"):
            school.run(action)
    expected = school.previous if action == "upgrade" else school.target
    assert school.installed(school.root, "upgrade-plan") == ("standard", expected)
    assert school.run(action + "-plan")["backup_required"] is True
    verify_class(school)


@pytest.mark.parametrize("fault", ["schema", "program", "missing-slot", "other-edition",
                                  "last_switch", "reviewed_transition", "rollback_supported"])
def test_refuse_rollback_before_moving_programs(school, fault, monkeypatch):
    assert school.run("upgrade")["status"] == "upgraded"
    root, ops = school.root, school.ops
    state = ops._read(root / ops.RECORD)
    retained = root / "releases" / state["previous"]["slot"]
    if fault == "schema":
        with closing(sqlite3.connect(root / "data/state.sqlite3")) as db, db:
            db.execute("DELETE FROM platform_schema_migrations WHERE version=28")
        school.original = recovery._private(root)
    elif fault == "program":
        (retained / ".venv/bin/python").write_bytes(b"changed")
    elif fault == "missing-slot":
        retained.rename(root / "displaced")
    elif fault == "other-edition":
        pin = ops._manifest_digest(ops._read(retained / ops.RECORD)["source_manifest"])
        monkeypatch.setitem(school.installed.__globals__["MANIFESTS"], pin, ("google", school.previous))
        monkeypatch.setitem(school.policy.RELEASES, pin, ("google", school.previous))
    else:
        state.pop(fault)
        recovery.fixtures.deploy.write_json(root / ops.RECORD, state)
    before = _snapshot(school)
    with pytest.raises((ValueError, FileNotFoundError)):
        school.run("rollback")
    assert _snapshot(school) == before
    assert school.installed(root, "upgrade-plan") == ("standard", school.target)
    verify_class(school)


def test_rejected_rollback_backup_does_not_disturb_the_running_version(school, monkeypatch):
    assert school.run("upgrade")["status"] == "upgraded"
    _save_new_work(school)
    before = _snapshot(school)

    def rejected(*_):
        raise RuntimeError("backup_not_current")

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_verify_backup", rejected)
        with pytest.raises(RuntimeError, match="backup_not_current"):
            school.run("rollback")
    assert _snapshot(school) == before
    assert school.run("rollback")["status"] == "rolled-back"
    verify_class(school)


@pytest.mark.parametrize("relative,content", [
    ("nested/.autograde-platform-service-" + "a" * 32 + ".lock", b""),
    (".autograde-platform-service-" + "a" * 32 + ".lock", b"student"),
    (".autograde-platform-note.lock", b""),
    ("nested/.autograde-platform-note.lock", b"student"),
])
def test_previous_program_must_be_able_to_back_up_every_saved_file(school, relative, content):
    assert school.run("upgrade")["status"] == "upgraded"
    student = school.root / "data" / relative
    student.parent.mkdir(exist_ok=True)
    student.write_bytes(content)
    initial = _snapshot(school)
    if school.previous == 51:
        # Both programs keep student files whose names resemble service locks.
        assert school.run("rollback-plan")["status"] == "rollback-available"
        assert _snapshot(school) == initial
        assert school.run("rollback")["status"] == "rolled-back"
        assert _snapshot(school)[student] == initial[student] and student.read_bytes() == content
        assert school.installed(school.root, "upgrade-plan") == ("standard", 51)
        verify_class(school)
        return
    for action in ["rollback-plan", "rollback"]:
        with pytest.raises(ValueError, match="백업이 누락"):
            school.run(action)
        assert _snapshot(school) == initial and student.read_bytes() == content
        assert school.installed(school.root, "upgrade-plan") == ("standard", school.target)


def test_service_lock_at_root_is_supported(school):
    school.run("upgrade")
    lock = school.root / "data" / (".autograde-platform-service-" + "d" * 32 + ".lock")
    lock.touch()
    assert school.run("rollback-plan")["status"] == "rollback-available"
    assert school.run("rollback")["status"] == "rolled-back"
    assert lock.read_bytes() == b""


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "directory"])
def test_lock_name_never_exempts_links_from_rollback_checks(school, kind):
    """Allowing ordinary student files must never authorize an external target."""
    assert school.run("upgrade")["status"] == "upgraded"
    outside = school.root.parent / "outside"
    link = school.root / "data/student/.autograde-platform-note.lock"
    link.parent.mkdir()
    if kind == "directory":
        outside.mkdir()
    else:
        outside.touch()
    if kind == "hardlink":
        os.link(outside, link)
    else:
        link.symlink_to(outside)
    initial = _snapshot(school)
    for action in ("rollback-plan", "rollback"):
        # .50 cannot back up nested files with this name at all.
        reason = "백업이 누락" if school.previous == 50 and kind != "directory" else "링크"
        with pytest.raises(ValueError, match=reason):
            school.run(action)
        assert _snapshot(school) == initial
        assert link.samefile(outside)
        assert school.installed(school.root, "upgrade-plan") == ("standard", school.target)
        verify_class(school)
