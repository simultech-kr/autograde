"""Validate the Ubuntu gradebook test client without services, VMs or network access."""
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX institution verification", allow_module_level=True)

from scripts.portal_update import gradebook_release
from tests.isolated.classroom_vm import gradebook_guest as guest


@pytest.fixture
def lesson(monkeypatch):
    """Avoid executing installation-client imports or changing the loaded release."""
    for name in ("check_progress_upgrade", "check_rubric_installation", "connection_update_ide",
                 "installed_google_connection", "installed_gradebook", "institution_capacity",
                 "seat_publications", "seat_transfer_records"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    sys.modules["check_rubric_installation"].ROOT = guest.ROOT
    sys.modules["installed_gradebook"].STUDENTS = ("990001", "990002")
    module = ModuleType("seat_lesson")
    exec(compile(guest.lesson(), "seat_lesson.py", "exec"), module.__dict__)
    module.sys = SimpleNamespace(platform="linux", executable="python")
    return module


def test_exact_shared_transitions_and_release():
    code = guest.lesson()
    assert code.count(guest.IMAGE.encode()) == 1
    assert b"check_first_class_install" not in code and b"launchd_log_simulated" not in code
    files = guest.helpers()
    assert set(files) == {"installed_gradebook.py", "gradebook_release.py"}
    assert all(sha256(value).hexdigest() == guest.PINS[name] for name, value in files.items())
    tree = ast.parse(code)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for path, names in (("check_gradebook_install.py", ("classroom", "_refuse_rollback", "_private_snapshot")),
                        ("check_seat_update.py", ("transition", "fingerprint")),
                        ("check_first_class_install.py", ("verify_status",))):
        original = ast.parse((guest.HERE.parent / path).read_bytes())
        expected = {node.name: node for node in original.body if isinstance(node, ast.FunctionDef)}
        for name in names:
            assert ast.dump(functions[name]) == ast.dump(expected[name])


@pytest.mark.parametrize("path", list(guest.PINS))
def test_refuse_modified_lesson_inputs(monkeypatch, path):
    read = guest._read
    monkeypatch.setattr(guest, "_read", lambda file, size: read(file, size) + (b"\n" if file.name == path else b""))
    with pytest.raises(ValueError):
        guest.helpers()
        guest.lesson()


def test_ubuntu_status_and_early_start(lesson, tmp_path):
    (tmp_path / "data").mkdir()
    app = SimpleNamespace(root=tmp_path, profile=tmp_path / "config", source=tmp_path,
                          env={}, entry=["python", "deploy.py"], log={})
    calls = []

    def invoke(action):
        if action == "setup-status":
            return dict(first_admin="create", next_step="init-admin", will_change=False)
        assert action == "recover-upgrade"
        return dict(status="no-pending-upgrade", started=False)

    def maintenance(target, args, operation):
        assert target is app and operation == "recover-upgrade"
        return dict(status="no-pending-upgrade")

    def deploy(cmd, **kwargs):
        calls.append(cmd[2])
        assert cmd[:2] == app.entry and cmd[3:] == ["--profile", app.profile]
        return SimpleNamespace(returncode=1, stderr=b'{"message":"setup-status"}')

    app.invoke = invoke
    app._gradebook_args = SimpleNamespace()
    lesson.update._invoke = maintenance
    lesson.subprocess = SimpleNamespace(run=deploy)
    lesson.setup.premature_start(app)
    assert calls == ["start", "proxy-start"]
    assert app.log == dict(first_admin=["create"], premature_start_blocked=True, no_spurious_lock=True)
    (tmp_path / "run").mkdir()
    (tmp_path / "run/supervisor.lock").touch()
    with pytest.raises(AssertionError):
        lesson.setup.premature_start(app)


@pytest.mark.parametrize("operator", ("standard", "google"))
def test_shell_requires_original_installation_and_matching_edition(lesson, operator):
    app = SimpleNamespace(log=dict(platform="ubuntu", google_available=operator == "google",
                                   source_commit=gradebook_release.COMMITS[1]))
    args = SimpleNamespace(operator=operator, sha256=gradebook_release.INSTALLERS[operator, 1])
    calls = []
    lesson.classroom = lambda target, options: calls.append((target, options.mode))
    lesson.exercise(app, args)
    assert calls == [(app, "upgrade")]
    assert app.log["mode"] == "upgrade" and app.log["candidate_sha256"] == guest.CANDIDATE
    assert lesson.connection_release == gradebook_release
    args.sha256 = gradebook_release.INSTALLERS[operator, 2]
    with pytest.raises(AssertionError):
        lesson.exercise(app, args)
    assert len(calls) == 1


@pytest.mark.parametrize("case", ("valid", "wrong-code", "changed-installation"))
def test_only_explicit_draft_refusals_with_fresh_backup_count(lesson, tmp_path, case):
    record = tmp_path / "installation.json"
    record.write_bytes(b"{}")
    archive = tmp_path / "snapshot.zip"
    args = SimpleNamespace(updater="update.pyz", target="new.zip")
    app = SimpleNamespace(root=tmp_path, stage=tmp_path, env={},
                          backup=lambda *a, **kw: [archive, "--sha256", "a" * 64], log={})
    lesson._private_snapshot = lambda *args: b"gradebook"
    lesson.fingerprint = lambda *args: b"original"
    calls = []

    def dispatch(cmd, **kwargs):
        calls.append(cmd[7])
        expected = [] if cmd[7] == "rollback-plan" else ["--backup", archive, "--backup-sha256", "a" * 64]
        assert cmd[8:] == expected
        if case == "changed-installation":
            record.write_bytes(b'{"state":"switching"}')
        code = "UPD-BACKUP-STALE" if case == "wrong-code" else "UPD-GRADEBOOK-DRAFT"
        return SimpleNamespace(returncode=1, stdout=b"",
                               stderr=json.dumps(dict(ok=False, code=code, operation=cmd[7])).encode())

    lesson.subprocess = SimpleNamespace(run=dispatch)
    if case == "valid":
        lesson._refuse_rollback(app, args, object())
        assert calls == app.log["pending_draft_refusals"] == ["rollback-plan", "rollback"]
    else:
        with pytest.raises(AssertionError):
            lesson._refuse_rollback(app, args, object())
        assert not app.log
