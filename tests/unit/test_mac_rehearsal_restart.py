"""Exercise the opt-in utility's control logic without starting or signalling an IDE."""
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
from types import SimpleNamespace

import pytest


COMMAND = Path(__file__).resolve().parents[1] / "isolated/check_mac_rehearsal_restart.py"


def test_help_and_errors_do_not_require_or_disclose_an_installation():
    def run(*args):
        return subprocess.run([sys.executable, "-ISB", COMMAND, *args], text=True, capture_output=True, timeout=15)

    help_text = run("--help")
    assert help_text.returncode == 0 and "--home" in help_text.stdout and "--history" in help_text.stdout
    for args in (("--home", "sensitive-path"), ("--unknown", "sensitive-path")):
        invalid = run(*args)
        assert invalid.returncode and "sensitive-path" not in invalid.stderr + invalid.stdout
        assert "Traceback" not in invalid.stderr


@pytest.mark.skipif(os.name != "posix", reason="Mac POSIX file permissions")
@pytest.mark.parametrize("key", ["private", "missing", "exposed"])
def test_only_child_reporting_an_active_private_key_is_interrupted(tmp_path, monkeypatch, key):
    module = SimpleNamespace(**runpy.run_path(str(COMMAND)))
    scratch = tmp_path / "test"
    if key != "missing":
        leaf = scratch / "feedback-test/https-test/leaf.key"
        leaf.parent.mkdir(parents=True)
        leaf.write_bytes(b"synthetic")
        leaf.chmod(0o600 if key == "private" else 0o644)
    signals = []
    stream = SimpleNamespace(fileno=lambda: 1)
    child = SimpleNamespace(stdout=stream, poll=lambda: None, send_signal=signals.append,
                            communicate=lambda timeout: (module.STOPPED, None), returncode=1)
    monkeypatch.setattr(module.select, "select", lambda *args: ([stream], [], []))
    blocks = iter([module.STAGE[:4], module.STAGE[4:]])
    monkeypatch.setattr(module.os, "read", lambda *args: next(blocks))
    if key == "private":
        module.interrupt_at_portal(child, tmp_path, scratch)
        assert signals == [signal.SIGTERM]
    else:
        with pytest.raises(module.CheckFailed):
            module.interrupt_at_portal(child, tmp_path, scratch)
        assert not signals
