"""The field program must only publish strict, synthetic, edition-specific .55 results."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from scripts import station55_check as runner, station55_diagnostics as diagnostics
from scripts import station55_receipts as receipts, station55_trial as qa


FIXTURES = Path(__file__).resolve().parents[2] / "docs/testing/assets/portal55/ubuntu-install"


def sample(edition="standard"):
    return json.loads((FIXTURES / (edition + ".json")).read_bytes())


def child(message, status=0):
    return SimpleNamespace(returncode=status, stdout=json.dumps(message).encode(), stderr=b"secret")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_deployed_receipts_generate_offline_result_and_stable_pin(edition):
    data = sample(edition)
    raw = receipts.render(data)
    assert "이전 최고점".encode() in raw and "60점".encode() in raw
    assert b"<script" not in raw and b"default-src 'none'" in raw and b"https:" not in raw
    assert sha256(receipts.encode(dict(data, elapsed_seconds=0))).hexdigest() == receipts.result_pins()[edition, "arm64"]
    for ed, target in [("google" if edition == "standard" else "standard", "ubuntu-arm64"),
                       (edition, "ubuntu-amd64"), (edition, "macos-arm64")]:
        with pytest.raises(ValueError):
            receipts.validate(data, ed, target)


@pytest.mark.parametrize("key,value", [
    ("elapsed_seconds", 0), ("elapsed_seconds", True), ("elapsed_seconds", float("inf")),
    ("portal_and_api_history", [100, 60, 60]), ("previous_best", 60),
    ("clean_stops", 1), ("previous_ide_session_revoked", 1), ("reinstall_refused", False),
    ("production_approved", True), ("account_checks", {}), ("external_google_account_tested", True),
    ("release", "R10.49.54"), ("detail", "secret"), ("navigation", {}),
])
def test_results_reject_unverified_changes(key, value):
    response = child(dict(ok=True, receipt={**sample(), key: value}))
    with pytest.raises(runner.base.Stop, match="^receipt$"):
        runner.validated(response, "standard", "ubuntu-arm64")


@pytest.mark.parametrize("payload,status", [
    (b'{"ok":true,"ok":false}', 1), (b'{"ok":true}', 0), (b'{"ok":false}', 0),
    (b'{"ok":false,"code":"secret"}', 1), (b'{"ok":false,"code":"login_failed","extra":"secret"}', 1),
    (b'a' * 65537, 1), (b'', 1), (b'not JSON', 1),
])
def test_untrusted_child_never_echoes_output(payload, status):
    response = SimpleNamespace(stdout=payload, returncode=status)
    with pytest.raises(runner.base.Stop, match="^(trial|receipt)$"):
        runner.validated(response, "standard", "ubuntu-arm64")


@pytest.mark.parametrize("code", list(diagnostics.GUIDANCE))
def test_public_guidance_is_allowlisted(code):
    with pytest.raises(runner.base.Stop) as exc:
        runner.validated(child(dict(ok=False, code=code), 1), "standard", "ubuntu-arm64")
    assert exc.value.args == (code,)


@pytest.mark.parametrize("success", [True, False])
def test_atomic_rehearsal_never_publishes_on_error(tmp_path, monkeypatch, success):
    root = tmp_path.resolve()
    target = root / "results"
    stage = root / "media"
    stage.mkdir()
    archive = stage / "installer.zip"
    archive.write_bytes(b"sealed")
    report = sample()

    def run(args, **kwargs):
        assert args[1:] == ["-IB", runner.TRIAL, "standard"]
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert (kwargs["cwd"] / runner.FOLDER / archive.name).read_bytes() == b"sealed"
        assert kwargs["env"]["HOME"] == str(kwargs["cwd"])
        assert "PRIVATE_KEY" not in kwargs["env"]
        return child(dict(ok=True, receipt=report)) if success else child(dict(ok=False, code="restore_failed"), 1)
    monkeypatch.setenv("PRIVATE_KEY", "secret")
    monkeypatch.setattr(runner.subprocess, "run", run)
    params = (target, archive, archive.read_bytes(), "standard", "ubuntu-arm64", {})
    if success:
        assert runner.rehearse(*params) == report
        assert sorted(p.name for p in target.iterdir()) == ["RESULT.html", "rehearsal.json"]
        assert (target / "rehearsal.json").read_bytes() == receipts.encode(report)
        assert (target / "RESULT.html").read_bytes() == receipts.render(report)
        with pytest.raises(runner.base.Stop, match="output"):
            runner.rehearse(*params)
    else:
        with pytest.raises(runner.base.Stop, match="restore_failed"):
            runner.rehearse(*params)
        assert not target.exists() and list(root.iterdir()) == [stage]


def test_install_monitor_preserves_real_deadlines_for_every_other_operation(monkeypatch):
    calls = []
    monitor = qa.Monitor()
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kwargs: calls.append((cmd, kwargs["timeout"])))
    install = ["python", "-ISB", Path("Autograde-Setup.pyz"), "install"]
    monitor.run(install, timeout=750)
    assert monitor.stage == "install"
    monitor.run(install, timeout=300)
    monitor.run([*install[:3], "inspect"], timeout=750)
    assert monitor.stage == "inspect"
    monitor.run(["python", "-ISB", "Autograde-Operate.pyz", "backup"], timeout=750)
    monitor.observe("backup", lambda: None)()
    monitor.run(install, timeout=750)
    assert monitor.stage == "reinstall" and monitor.backups == 1
    assert [item[1] for item in calls] == [2160, 300, 750, 750, 2160]
    assert diagnostics.classify(subprocess.TimeoutExpired("secret", 1), monitor.stage) == "reinstall_timeout"
    assert diagnostics.classify(RuntimeError("secret"), monitor.stage) == "reinstall_failed"
    assert diagnostics.classify(TimeoutError("secret"), "resubmit") == "resubmit_failed"


def test_restore_monitor_retains_most_specific_error_after_shutdown(monkeypatch):
    monitor = qa.Monitor()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: None)
    def reject():
        raise RuntimeError("secret")
    def nested():
        try:
            monitor.observe("permissions", reject)()
        finally:
            monitor.run(["python", "-ESB", "deploy.py", "stop"])
    with pytest.raises(RuntimeError):
        monitor.observe("resubmit", nested)()
    assert monitor.failure == "permissions_failed"
    assert diagnostics.classify(ValueError("secret"), "secret") == "trial"


def test_unchanged_trial_and_callbacks_survive_monitor_on_error():
    def fn(*args, **kwargs):
        return args, kwargs
    ops = SimpleNamespace(snapshot=fn, restore=fn)
    base = SimpleNamespace(_course=fn, prior_ide=fn, _init_account=fn, OperationsTrial=ops,
                           verify_recovered=fn, _portal_navigation=fn, _task_return=fn, subprocess=subprocess)
    account = SimpleNamespace(probes=fn, administrator=fn, verify_teacher=fn)
    monitor = qa.Monitor()
    with pytest.raises(ZeroDivisionError):
        with monitor.track(SimpleNamespace(install=base, accounts=account)):
            assert base.subprocess is monitor and account.probes is not fn
            assert ops.snapshot(1, vault="A") == ((1,), {"vault": "A"})
            assert monitor.backups == 1
            raise ZeroDivisionError
    assert base.subprocess is subprocess and account.probes is fn and base._course is fn and ops.snapshot is fn
