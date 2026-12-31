"""A plain GUI launch or clean two-seat run cannot attest to an interruption."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
from unittest.mock import Mock

import pytest


probe = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/ide/check-linux-workbench-container.py"))


@pytest.fixture()
def check(tmp_path, monkeypatch):
    archive = tmp_path / "Autograde-IDE-0.5.40-linux-x64.tar.gz"
    archive.write_bytes(b"synthetic")
    args = ["qa", str(archive), "--sha256", hashlib.sha256(b"synthetic").hexdigest(), "--image", "sha256:" + "a"*64]
    events = []
    for seat in (1, 2):
        events.append(dict(event="seat-ready", gui="x11", version="0.5.40", sandbox="user-namespace",
                           seat=seat, terminal=True))
        events.append(dict(event="session-cleaned", seat=seat))
    events.append(dict(event="rotation-verified", seats=2, lateHistoryWrite="rejected", outsideFile="preserved"))
    runner = Mock()
    monkeypatch.setattr(subprocess, "run", runner)

    def run(*extra, file=archive):
        monkeypatch.setattr(sys, "argv", [args[0], str(file), *args[2:], *extra])
        runner.return_value = subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, events)))
        probe["main"]()
        return runner.call_args.args[0]

    return run, events, runner


def test_only_rotation_can_interrupt(check):
    run, _, runner = check
    with pytest.raises(SystemExit) as error:
        run("--interrupt-first")
    assert error.value.code == 2
    runner.assert_not_called()


def test_wsl_payload_observation_stays_distinct_from_native_and_wslg(check, tmp_path):
    run, events, runner = check
    with pytest.raises(SystemExit):
        run("--rotation", "--wsl-payload")
    runner.assert_not_called()
    wsl = tmp_path / "Autograde-WSL2-0.5.40-x64.tar.gz"
    wsl.write_bytes(b"synthetic")
    with pytest.raises(SystemExit):
        run("--wsl-payload", file=wsl)
    runner.assert_not_called()
    with pytest.raises(SystemExit, match="Unverified seat turnover"):
        run("--rotation", "--wsl-payload", file=wsl)
    events[-1].update(payload="wsl2", display="ubuntu-x11", wslg=False)
    command = run("--rotation", "--wsl-payload", file=wsl)
    assert command[-1] == "--wsl-payload" and "autograde-wsl-0.5.40" in command
    assert "-i" in command and not any("dst=/test.tar.gz" in arg for arg in command)
    events[-1]["wslg"] = True
    with pytest.raises(SystemExit, match="Unverified seat turnover"):
        run("--rotation", "--wsl-payload", file=wsl)


def test_no_reuse_of_a_clean_result_for_an_interruption(check):
    run, events, _ = check
    assert "--interrupt-first" not in run("--rotation")
    with pytest.raises(SystemExit, match="Unverified seat turnover"):
        run("--rotation", "--interrupt-first")
    events[-1].update(firstEditorExit="SIGKILL", localStudentBindings=2, staleBinding="rejected",
                      concurrentLaunch="blocked")
    command = run("--rotation", "--interrupt-first")
    assert command[-1] == "--interrupt-first"
    assert {"--network=none", "--user=1000:1000", "--security-opt=no-new-privileges"} <= set(command)
    with pytest.raises(SystemExit, match="Unverified seat turnover"):
        run("--rotation")


@pytest.mark.parametrize("field", ["firstEditorExit", "localStudentBindings", "staleBinding", "concurrentLaunch"])
def test_interrupted_rotation_needs_every_observation(check, field):
    run, events, _ = check
    events[-1].update(firstEditorExit="SIGKILL", localStudentBindings=2, staleBinding="rejected",
                      concurrentLaunch="blocked")
    del events[-1][field]
    with pytest.raises(SystemExit, match="Unverified seat turnover"):
        run("--rotation", "--interrupt-first")
