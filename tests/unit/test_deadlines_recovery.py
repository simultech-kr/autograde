"""Crash the packaged SQLite 28 → 29 program switch on a disposable school.

Use the actual locks, renames, journal, schema checks and populated database.
The old switch harness substitutes installer pins, builds and backup evidence.
No operating server, network, package manager or production data is involved.
"""
from contextlib import closing
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The institution maintenance tool uses POSIX locks.", allow_module_level=True)

import test_fast_update_recovery as recovery
from test_portal_ux_update import populated as populated, verify_class
from scripts import build_deadlines_update as update
from scripts.portal_update import deadlines_release as release


PROOF = dict(verified=True, from_schema=28, to_schema=29, data_changed=False)
STEPS = ("journal", "switching", "park-source", "park-.venv", "place-source",
         "runtime", "rehearsal", "second-backup", "installed")


@pytest.fixture(scope="module")
def engine():
    with ZipFile(BytesIO(update._build())) as kit:
        return {name.removeprefix("engine/"): kit.read(name)
                for name in kit.namelist() if name.startswith("engine/")}


def _configure(base, patch, stop=None, *, harness=recovery._configure):
    school = harness(base, patch)
    for path, step in ((school.root / "source", 1), (base / "new-release", 2)):
        school.policy.PAYLOADS["standard", step] = school.ops._manifest_digest(school.ops._wheel_payload(path))

    def runtime(*_):
        if stop == "runtime":
            os._exit(93)

    def rehearse(*_):
        if stop == "rehearsal":
            os._exit(93)
        return PROOF.copy()

    checks = []

    def verify(root, args, current):
        checks.append((root, args.command, current))
        if stop == "second-backup" and len(checks) == 2:
            os._exit(93)
        return "snapshot", {"assignments": 1}

    patch.setattr(school.ops, "_runtime_check", runtime)
    patch.setattr(school.ops, "_rehearse_migration", rehearse)
    patch.setattr(school.ops, "_verify_backup", verify)
    school.checks = checks
    return school


@pytest.fixture
def school(tmp_path, monkeypatch, populated, engine):
    base = tmp_path.resolve()
    kit = base / "kit"
    dest = kit / "scripts/deploy"
    dest.mkdir(parents=True)
    pins = {}
    for name, body in engine.items():
        assert Path(name).name == name
        (dest / name).write_bytes(body)
        pins[name] = sha256(body).hexdigest()
    # The earlier harness loads the engine from a folder. Its CLI is not used.
    (kit / "maintain.py").write_text(f"TOOLS = {pins!r}\nMANIFESTS = {release.RELEASES!r}\ninstalled = None\n")
    root, _, _ = recovery.fixtures._campus(base / "campus")
    (root / "data/state.sqlite3").write_bytes(populated)
    trial = _configure(base, monkeypatch)
    tool = recovery.fixtures.deploy
    record = root / trial.ops.RECORD
    tool.write_json(record, dict(trial.ops._read(record), web_runtime_sha256=tool.web_runtime_digest(root)))
    trial.original = recovery._private(root)
    trial.prior = record.read_bytes()
    trial.old_parts = {name: (root / name).stat().st_ino for name in trial.ops.PARTS}
    return trial


def _stop_at(step):
    # The helper exits immediately on the named publish or rename. Reuse it
    # for failures during the final checks after both programs have moved.
    recovery._configure = lambda base, patch: _configure(base, patch, step)
    recovery._exit_after(Path.cwd(), step)


def _crash(school, step):
    here = Path(__file__).resolve().parent
    repo = here.parents[1]
    result = subprocess.run([
        sys.executable, "-IB", "-c", "import sys; sys.path[:0]=sys.argv[1:4]; "
        "import test_deadlines_recovery as t; t._stop_at(sys.argv[4])",
        here, repo, repo / "src", step,
    ], cwd=school.root.parent, timeout=45, capture_output=True)
    assert result.returncode == 93, result.stderr.decode(errors="replace")
    assert (school.root / school.ops.JOURNAL).is_file()
    verify_class(school)


def _restored(school):
    assert not (school.root / school.ops.JOURNAL).exists()
    assert (school.root / school.ops.RECORD).read_bytes() == school.prior
    for name, inode in school.old_parts.items():
        assert (school.root / name).stat().st_ino == inode
    assert school.run("upgrade-plan")["status"] == "upgrade-available"
    verify_class(school)


def _upgrade(school):
    plan = school.run("upgrade-plan")
    info = plan["compatibility"]
    assert (info["source_platform_schema"], info["platform_schema"]) == (28, 29)
    assert info["reviewed_transition"] == release.TRANSITION and info["migration_required"] is True
    assert info["migration_time"] == "first-start" and plan["rollback_supported"] is False
    checks = len(school.checks)
    result = school.run("upgrade")
    assert school.checks[checks:] == [(school.root, "upgrade", plan["current_release"])] * 2
    assert result["status"] == "upgraded" and result["backup_checks"] == 2
    assert result["started"] is result["data_restored"] is result["rollback_supported"] is False
    assert result["migration_rehearsal"] == PROOF
    verify_class(school)


@pytest.mark.parametrize("step", STEPS)
def test_interrupted_upgrade_decides_once_at_installed_record(school, step):
    _crash(school, step)
    reply = school.run("recover-upgrade")
    committed = step == "installed"
    assert reply["status"] == ("switch-completed" if committed else "previous-restored")
    assert reply["started"] is False
    assert school.run("recover-upgrade")["status"] == "no-pending-upgrade"
    if not committed:
        _restored(school)
        _upgrade(school)
    current = school.ops._read(school.root / school.ops.RECORD)
    assert current["migration_rehearsal"] == PROOF
    assert current["source_manifest"] == school.ops._read(
        school.root.parent / "new-release" / recovery.fixtures.deploy.EXPORT_MANIFEST)
    assert not (school.root / school.ops.JOURNAL).exists()
    assert school.run("upgrade")["status"] == "up-to-date"
    verify_class(school)


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_recovery_can_resume_after_each_move_of_both_programs(school, step, monkeypatch):
    _crash(school, "rehearsal")
    move, moved = school.ops._move, []

    def pause(src, dest):
        move(src, dest)
        moved.append(dest)
        if len(moved) == step:
            raise InterruptedError("stopped again")

    with monkeypatch.context() as patch:
        patch.setattr(school.ops, "_move", pause)
        with pytest.raises(InterruptedError, match="stopped again"):
            school.run("recover-upgrade")
    assert (school.root / school.ops.JOURNAL).is_file()
    verify_class(school)
    assert school.run("recover-upgrade")["status"] == "previous-restored"
    _restored(school)


@pytest.mark.parametrize("point", ["runtime", "rehearsal", "backup-id", "backup-count"])
def test_failed_final_checks_restore_the_exact_previous_installation(school, monkeypatch, point):
    def fail(*_):
        raise ValueError("synthetic failure")

    with monkeypatch.context() as patch:
        if point.startswith("backup"):
            changed = ("second", {"count": 1}) if point == "backup-id" else ("first", {"count": 2})
            proofs = iter([("first", {"count": 1}), changed])
            patch.setattr(school.ops, "_verify_backup", lambda *_: next(proofs))
        else:
            patch.setattr(school.ops, "_runtime_check" if point == "runtime" else "_rehearse_migration", fail)
        with pytest.raises(RuntimeError, match="backup_mismatch" if point.startswith("backup") else "synthetic failure"):
            school.run("upgrade")
    _restored(school)
    _upgrade(school)


@pytest.mark.parametrize("wrong", [
    {"verified": 1}, {"data_changed": 0}, {"to_schema": 28}, {"from_schema": 27},
    {"data_changed": True}, {"extra": "unexpected"},
])
def test_invalid_rehearsal_evidence_does_not_commit(school, monkeypatch, wrong):
    monkeypatch.setattr(school.ops, "_rehearse_migration", lambda *_: {**PROOF, **wrong})
    with pytest.raises(RuntimeError, match="schema_rehearsal_failed"):
        school.run("upgrade")
    _restored(school)


@pytest.mark.parametrize("step", ["place-source", "installed"])
@pytest.mark.parametrize("damage", ["changed-target", "changed-edition", "missing-prior"])
def test_unrelated_recovery_retains_journal_and_stops_before_changes(school, monkeypatch, step, damage):
    _crash(school, step)
    root, ops = school.root, school.ops
    journal = root / ops.JOURNAL
    prior = ops._read(journal)
    if damage == "changed-target":
        recovery.fixtures.deploy.write_json(journal, dict(prior, target_release="math-" + "0" * 16))
    elif damage == "changed-edition":
        pin = ops._manifest_digest(ops._read(root / "source" / recovery.fixtures.deploy.EXPORT_MANIFEST))
        monkeypatch.setitem(school.policy.RELEASES, pin, ("google", 2))
    else:
        (root / "releases" / prior["outgoing"] / ops.RECORD).write_bytes(b"{}")
    before = journal.read_bytes(), (root / ops.RECORD).read_bytes()
    monkeypatch.setattr(ops, "_move", lambda *_: pytest.fail("unexpected program move"))
    with pytest.raises(ValueError):
        school.run("recover-upgrade")
    assert (journal.read_bytes(), (root / ops.RECORD).read_bytes()) == before
    verify_class(school)


def _first_start_with_grant(school):
    from autograde.platform_state import PlatformStateStore
    from autograde.student_deadlines import extend, history

    store = PlatformStateStore(school.root / "data/state.sqlite3")
    assert store.schema_version() == 29
    release = store.get_bundle_assignment("qa_urgent")
    selection = dict(course_key=release.course_key, assignment_id=release.assignment_id)
    with school.ops._offline_state(school.root) as (db, _):
        student, = db.execute("""SELECT s.student_key FROM platform_students s
                                JOIN platform_enrollments e ON e.student_id=s.id
                                WHERE e.course_key=? AND s.active=1 AND e.active=1 ORDER BY s.id LIMIT 1""",
                              (release.course_key,)).fetchone()
    due = datetime.fromisoformat(release.due_at.replace("Z", "+00:00"))
    extend(store, **selection, student_key=student, due_at=due + timedelta(hours=1),
           actor="synthetic-instructor", reason="equipment outage", at=due - timedelta(hours=1))
    change, = history(store, **selection)
    assert change["student_key"] == student and change["old_due_at"] == release.due_at
    school.original = recovery._private(school.root)


@pytest.mark.parametrize("step", ["rehearsal", "installed"])
def test_recovery_never_places_old_program_over_a_migrated_database(school, step, monkeypatch):
    _crash(school, step)
    _first_start_with_grant(school)
    monkeypatch.setattr(school.ops, "_move", lambda *_: pytest.fail("schema 29 cannot use the previous binary"))
    active = (school.root / school.ops.RECORD).read_bytes()
    journal = school.root / school.ops.JOURNAL
    if step == "installed":
        assert school.run("recover-upgrade")["status"] == "switch-completed"
        assert not journal.exists()
    else:
        before = journal.read_bytes()
        with pytest.raises(ValueError, match="schema_source_unverified"):
            school.run("recover-upgrade")
        assert journal.read_bytes() == before
    assert (school.root / school.ops.RECORD).read_bytes() == active
    verify_class(school)


@pytest.mark.parametrize("sql", [
    "DELETE FROM platform_schema_migrations WHERE version=28",
    "INSERT INTO platform_schema_migrations VALUES (29,'future')",
    "DROP TRIGGER trg_submission_guidance_identity",
    "DELETE FROM platform_roster_bootstrap",
])
def test_unverified_school_never_starts_swapping_programs(school, sql, monkeypatch):
    with closing(sqlite3.connect(school.root / "data/state.sqlite3")) as db, db:
        db.execute(sql)
    before = recovery._private(school.root)
    monkeypatch.setattr(school.ops, "_move", lambda *_: pytest.fail("unexpected program move"))
    with pytest.raises(ValueError):
        school.run("upgrade")
    assert not (school.root / school.ops.JOURNAL).exists()
    assert (school.root / school.ops.RECORD).read_bytes() == school.prior
    assert recovery._private(school.root) == before


@pytest.mark.parametrize("started", [False, True])
def test_rollback_blocked_before_and_after_first_start(school, started, monkeypatch):
    _upgrade(school)
    if started:
        _first_start_with_grant(school)
    active = (school.root / school.ops.RECORD).read_bytes()
    monkeypatch.setattr(school.ops, "_move", lambda *_: pytest.fail("unsupported rollback"))
    for action in ("rollback-plan", "rollback"):
        with pytest.raises(ValueError):
            school.run(action)
    assert (school.root / school.ops.RECORD).read_bytes() == active
    assert not (school.root / school.ops.JOURNAL).exists()
    assert len(school.checks) == 2
    verify_class(school)
