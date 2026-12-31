"""Check x86 observations without substituting a CLI, retrying a transition, or printing secrets."""
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
import sys
from types import ModuleType

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("POSIX-only guest orchestration", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
VM = ROOT / "tests/isolated/classroom_vm"
_saved = sys.path[:]
try:
    sys.path.insert(0, str(VM))
    import lookup_amd64_trace as trace
finally:
    sys.path[:] = _saved


@pytest.fixture
def observer(monkeypatch):
    probe = ModuleType("receipt_amd64_probe")
    monkeypatch.setitem(sys.modules, "receipt_amd64_probe", probe)
    for path in (VM.parent / "receipt_amd64_probe.py", VM / "fresh_amd64_diagnostics.py", VM / "lookup_apply_probe.py"):
        exec(compile(path.read_bytes(), path.name, "exec"), vars(probe))
    return probe


@pytest.mark.parametrize("status", [0, 1, -9])
def test_child_is_observed_once_and_report_is_redacted(observer, tmp_path, capsys, status):
    secret = "test-marker-5563"
    command = ["test", secret]
    env = {"npm_config_cache": str(tmp_path), "SYNTHETIC": secret}
    folder = tmp_path / "_logs"
    folder.mkdir()
    (folder / "older-debug-0.log").write_text("title npm install")
    completed = CompletedProcess(command, status, secret.encode(),
                                 json.dumps({"message": "설치 검증 또는 전환에 실패 " + secret}).encode())
    calls = []

    def child(argv, **kwargs):
        calls.append(argv)
        assert argv is command and kwargs == dict(env=env, timeout=25, capture_output=True)
        (folder / "current-debug-0.log").write_text("title npm run build\n2 verbose exit 1\n" + secret)
        return completed

    reply = observer.observe(child, command, root=tmp_path, env=env, timeout=25, capture_output=True)
    assert reply is completed and calls == [command]
    text = capsys.readouterr().out
    assert str(tmp_path) not in text and secret not in text
    report = json.loads(text.removeprefix("QA guided apply "))
    assert report["status"] == status
    if status:
        assert report["stage"] == "maintain"
        assert report["npm"] == [{"task": "run build", "status": 1, "indicators": []}]
    else:
        assert "stage" not in report and "npm" not in report


def test_timeout_does_not_change_error_or_repeat_command(observer, tmp_path):
    calls = []

    def stop(cmd, **kwargs):
        calls.append(cmd)
        raise TimeoutExpired(cmd, 1)

    with pytest.raises(TimeoutExpired):
        observer.observe(stop, ["fixture"], root=tmp_path, env={"npm_config_cache": str(tmp_path)})
    assert calls == [["fixture"]]


def test_instrumentation_rejects_unexpected_driver():
    with pytest.raises(ValueError):
        trace.scope(b"placeholder")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_unchanged_acceptance_and_release_inputs(edition):
    home = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not home:
        pytest.skip("Requires developer media")
    media = Path(home).resolve(strict=True)
    original = {p: sha256(blob).hexdigest() for p, blob in trace.base.inventory(media, edition)}
    observed = {p: sha256(blob).hexdigest() for p, blob in trace.inventory(media, edition)}
    assert sha256(trace.base.run.sums(original)).hexdigest() == trace.ORIGINAL[edition]
    assert sha256(trace.base.run.sums(observed)).hexdigest() == trace.PINS[edition]
    assert original.keys() == observed.keys()
    assert {Path(k).name for k in original if original[k] != observed[k]} == {
        "check_fast_classroom_upgrade.py", "receipt_amd64_probe.py"}
