"""Crash the generated single-step switchers from .45 through .49 on synthetic installations.

No listeners, package managers or existing installations are used. The TLS
integration test covers issued packages and full backups. Here we substitute
fixture hashes, builds and backup evidence, keeping the locks, schema checks,
renames, installed package checks, publication and recovery code intact.
"""
from hashlib import sha256
import importlib.util
from pathlib import Path
import os
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest

if sys.platform == "win32":
    pytest.skip("The institution updater runs on POSIX", allow_module_level=True)

import test_upgrade_release as fixtures
from scripts import build_fast_update, build_portal_update


def _load(kit, patch):
    # Do not accidentally exercise a release switcher cached by another test.
    launcher = runpy.run_path(str(kit / "maintain.py"))
    for key in ("upgrade_compatibility", "upgrade_tree", "upgrade_web", "upgrade_release"):
        path = kit / "scripts/deploy" / (key + ".py")
        assert sha256(path.read_bytes()).hexdigest() == launcher["TOOLS"][path.name]
        spec = importlib.util.spec_from_file_location(key, path)
        module = importlib.util.module_from_spec(spec)
        patch.setitem(sys.modules, key, module)
        spec.loader.exec_module(module)
    return launcher, sys.modules["upgrade_release"], sys.modules["upgrade_web"]


def _configure(base, patch):
    launcher, switcher, policy = _load(base / "kit", patch)
    tool = fixtures.deploy
    patch.setattr(tool, "PYTHON_LAB_SHA256", sha256(fixtures.LAB).hexdigest())
    patch.setattr(tool, "check_platform", lambda _: None)
    patch.setattr(tool, "_check_listener_ports", lambda _: None)
    patch.setattr(tool, "prerequisites", lambda _: {"node": "fixture"})
    patch.setattr(tool, "build_runtime", lambda path, *_: fixtures._runtime(path, "new"))
    patch.setattr(switcher, "_runtime_check", lambda *_: None)
    patch.setattr(switcher, "_verify_backup", lambda *_: ("snapshot", {"assignments": 1}))
    root, source = base / "campus", base / "new-release"
    profile = switcher._read(root / "deployment.json")

    def review(path, *, installed):
        manifest = tool.source_files(path, installed_snapshot=installed)
        pin = switcher._manifest_digest(manifest)
        return launcher["MANIFESTS"][pin], pin, switcher._manifest_digest(switcher._wheel_payload(path))

    assert policy.RELEASES == launcher["MANIFESTS"]
    previous, target = sorted({version for _, version in policy.RELEASES.values()})
    for path, version in ((root / "source", previous), (source, target)):
        digest = switcher._manifest_digest(switcher._read(path / tool.EXPORT_MANIFEST))
        launcher["MANIFESTS"][digest] = ("standard", version)
        policy.RELEASES[digest] = ("standard", version)
    patch.setattr(policy, "_review", review)

    def run(action):
        return switcher.switch(profile, SimpleNamespace(command=action, source_root=source), tool)

    return SimpleNamespace(root=root, ops=switcher, installed=launcher["installed"], run=run,
                           previous=previous, target=target, policy=policy)


@pytest.fixture(params=[pytest.param(build_fast_update, id="45-to-46"),
                        pytest.param(build_portal_update, id="46-to-47"),
                        pytest.param(build_portal_update.PORTAL_48, id="47-to-48"),
                        pytest.param(build_portal_update.PORTAL_49, id="48-to-49")])
def campus(tmp_path, monkeypatch, request):
    return _campus(tmp_path, monkeypatch, request.param)


def _campus(tmp_path, monkeypatch, builder):
    base = tmp_path.resolve()
    builder.install_tool(base / "kit")
    instance = fixtures._campus(base / "campus")
    fixtures._dashboard_plan(instance, monkeypatch)
    trial = _configure(base, monkeypatch)
    expected = (45, 46) if builder is build_fast_update else (
        (46, 47) if builder is build_portal_update else (builder.start, builder.end))
    assert (trial.previous, trial.target) == expected
    record = trial.root / trial.ops.RECORD
    fixtures.deploy.write_json(record, {
        **trial.ops._read(record), "web_runtime_sha256": fixtures.deploy.web_runtime_digest(trial.root),
    })
    trial.original = _private(trial.root)
    return trial


def _private(root):
    return {path: (path.stat().st_ino, path.read_bytes()) for path in (
        root / "deployment.json", root / "pilot.csv", root / "data/state.sqlite3", root / "data/submissions",
    )}


def _exit_after(base, step):
    trial = _configure(base, pytest.MonkeyPatch())
    ops, root = trial.ops, trial.root
    publish, move = ops._publish, ops._move

    def save(tool, path, value):
        publish(tool, path, value)
        if path == root / ops.JOURNAL and step == "journal":
            os._exit(93)
        if path == root / ops.RECORD and value["status"] == step:
            os._exit(93)

    def rename(src, dst):
        move(src, dst)
        if step == ("park-" if src.parent == root else "place-") + src.name:
            os._exit(93)

    ops._publish, ops._move = save, rename
    trial.run("upgrade")


def _crash(trial, step):
    # A process exit also releases every maintenance lock, bypassing the
    # switcher's ordinary in-process exception handler.
    program = ("import sys,pathlib; sys.path[:0]=sys.argv[1:4]; "
               "import test_fast_update_recovery as case; "
               "case._exit_after(pathlib.Path.cwd(),sys.argv[4])")
    here = Path(__file__).resolve().parent
    result = subprocess.run([sys.executable, "-IB", "-c", program, here, here.parents[1],
                             here.parents[1] / "src", step], cwd=trial.root.parent,
                            timeout=30, capture_output=True)
    assert result.returncode == 93, result.stderr
    assert trial.installed(trial.root, "recover-upgrade") == ("standard", trial.previous)
    for action in ("upgrade-plan", "upgrade"):
        with pytest.raises(ValueError, match="recover-upgrade"):
            trial.installed(trial.root, action)
    assert _private(trial.root) == trial.original


@pytest.mark.parametrize("step", ["journal", "switching", "park-source", "park-.venv", "place-source", "installed"])
def test_interruption_recovery_and_retry(campus, step):
    _crash(campus, step)
    committed = step == "installed"
    reply = campus.run("recover-upgrade")
    assert reply["status"] == ("switch-completed" if committed else "previous-restored")
    assert reply["started"] is False and not (campus.root / campus.ops.JOURNAL).exists()
    version = campus.target if committed else campus.previous
    assert campus.installed(campus.root, "upgrade-plan") == ("standard", version)
    assert campus.run("recover-upgrade")["status"] == "no-pending-upgrade"
    assert campus.run("upgrade-plan")["status"] == ("up-to-date" if committed else "upgrade-available")
    result = campus.run("upgrade")
    assert result["status"] == ("up-to-date" if committed else "upgraded")
    if not committed:
        assert result["backup_checks"] == 2 and result["preservation"] == {"assignments": 1}
        assert result["schema_verification"]["data_changed"] is False
    assert campus.installed(campus.root, "upgrade-plan") == ("standard", campus.target)
    assert campus.run("upgrade")["status"] == "up-to-date"
    assert _private(campus.root) == campus.original


@pytest.mark.parametrize("step", [1, 2, 3])
def test_recovery_can_resume_after_each_rename(campus, monkeypatch, step):
    _crash(campus, "place-source")
    root, ops = campus.root, campus.ops
    move, moves = ops._move, []

    def interrupt(src, dst):
        move(src, dst)
        moves.append(dst)
        if len(moves) == step:
            raise InterruptedError("interrupted after rename")

    with monkeypatch.context() as patch:
        patch.setattr(ops, "_move", interrupt)
        with pytest.raises(InterruptedError, match="after rename"):
            campus.run("recover-upgrade")
    assert campus.installed(root, "recover-upgrade") == ("standard", campus.previous)
    assert campus.run("recover-upgrade")["status"] == "previous-restored"
    assert campus.run("recover-upgrade")["status"] == "no-pending-upgrade"
    assert campus.run("upgrade-plan")["status"] == "upgrade-available"
    assert _private(root) == campus.original


def test_recovery_cannot_start_from_an_unrelated_newer_release(campus):
    _crash(campus, "installed")
    root, ops = campus.root, campus.ops
    journal = root / ops.JOURNAL
    info = ops._read(journal)
    record = root / "releases" / info["outgoing"] / ops.RECORD
    # Matching a digest alone cannot authorize a different starting release.
    record.write_bytes((root / ops.RECORD).read_bytes())
    fixtures.deploy.write_json(journal, dict(info, record_sha256=ops._hash(record)))
    with pytest.raises(ValueError, match=rf"R10\.49\.{campus.previous}"):
        campus.installed(root, "recover-upgrade")
    assert journal.exists() and _private(root) == campus.original


@pytest.mark.parametrize("fault", ["record", "slot-escape", "slot-link", "active", "original", "committed-target"])
def test_refuse_untrusted_recovery_and_retain_journal(campus, fault):
    _crash(campus, "installed" if fault == "committed-target" else "park-.venv")
    root, ops = campus.root, campus.ops
    journal = root / ops.JOURNAL
    info = ops._read(journal)
    parked = root / "releases" / info["outgoing"]
    original = parked / "source"
    if fault == "record":
        (parked / ops.RECORD).write_bytes(b"{}")
    elif fault == "slot-escape":
        fixtures.deploy.write_json(journal, dict(info, outgoing="../data"))
    elif fault == "slot-link":
        saved = root.parent / "other"
        parked.rename(saved)
        parked.symlink_to(saved)
    elif fault == "active":
        fixtures.deploy.write_json(root / ops.RECORD, {"status": "switching", "transaction": "other"})
    elif fault == "original":
        original.rename(parked / "displaced")
        original.mkdir()
    else:
        fixtures.deploy.write_json(journal, dict(info, target_release="different"))
    before = journal.read_bytes(), (root / ops.RECORD).read_bytes(), original.stat().st_ino
    if fault in ("record", "slot-escape", "slot-link"):
        with pytest.raises(ValueError):
            campus.installed(root, "recover-upgrade")
    with pytest.raises(ValueError):
        campus.run("recover-upgrade")
    assert (journal.read_bytes(), (root / ops.RECORD).read_bytes(), original.stat().st_ino) == before
    assert _private(root) == campus.original


@pytest.mark.parametrize("step", ["place-source", "installed"])
@pytest.mark.parametrize("fault", ["foreign-target", "other-edition", "foreign-origin"])
@pytest.mark.parametrize("builder", [build_portal_update, build_portal_update.PORTAL_48, build_portal_update.PORTAL_49],
                         ids=["47", "48", "49"])
def test_portal_recovery_rejects_unrelated_transition_before_any_write(tmp_path, monkeypatch, step, fault, builder):
    campus = _campus(tmp_path, monkeypatch, builder)
    _crash(campus, step)
    root, ops = campus.root, campus.ops
    journal = root / ops.JOURNAL
    info = ops._read(journal)
    if fault == "foreign-target":
        fixtures.deploy.write_json(journal, dict(info, target_release="math-" + "a" * 16))
    elif fault == "other-edition":
        # A known candidate, even at the right version, must match the installed edition.
        manifest = ops._read(root.parent / "new-release" / fixtures.deploy.EXPORT_MANIFEST)
        monkeypatch.setitem(campus.policy.RELEASES, ops._manifest_digest(manifest), ("google", campus.target))
    else:
        # Keep the journal and the saved record consistent with each other but
        # not with the actual manifest of the installation we would restore.
        record = root / "releases" / info["outgoing"] / ops.RECORD
        foreign = "math-" + "b" * 16
        fixtures.deploy.write_json(record, dict(ops._read(record), release_id=foreign))
        fixtures.deploy.write_json(journal, dict(info, current_release=foreign, record_sha256=ops._hash(record)))

    def snapshot():
        return {path: (path.lstat().st_ino, path.lstat().st_mtime_ns) for path in root.rglob("*")}

    before = snapshot()
    with pytest.raises(ValueError, match="다른 전환 기록"):
        campus.run("recover-upgrade")
    assert snapshot() == before
    assert journal.exists() and _private(root) == campus.original


def test_changed_second_backup_evidence_restores_existing_program(campus, monkeypatch):
    receipts = iter([("same-id", {"assignments": 1}), ("same-id", {"assignments": 2})])
    monkeypatch.setattr(campus.ops, "_verify_backup", lambda *_: next(receipts))
    with pytest.raises(RuntimeError, match="backup_mismatch"):
        campus.run("upgrade")
    assert campus.installed(campus.root, "upgrade-plan") == ("standard", campus.previous)
    assert campus.run("upgrade-plan")["status"] == "upgrade-available"
    assert _private(campus.root) == campus.original
