"""No Docker socket, ports, accounts or real services are used by these tests."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import ubuntu_trial_guard_4920 as guard
finally:
    sys.path.pop(0)


PY = [sys.executable, "-ISB", "-c"]
ENV = {"LANG": "C.UTF-8", "ONLY_THIS_ENV": "test"}
SLEEPER = """
import os, signal, time
from pathlib import Path
signal.signal(signal.SIGTERM, lambda *_: (Path('stopped').touch(), exit_now()))
def exit_now():
    raise SystemExit(0)
Path('pid').write_text(str(os.getpid()))
time.sleep(20)
"""


def detached(body, tail=""):
    return f"""
import pathlib, subprocess, time
p = subprocess.Popen({PY + [body]!r}, start_new_session=True)
until = time.monotonic() + 4
while not pathlib.Path('pid').exists():
    assert p.poll() is None and time.monotonic() < until
    time.sleep(.01)
{tail}
"""


class PlatformTest(unittest.TestCase):
    def test_unsupported_platform_does_not_run(self):
        with patch.object(sys, "platform", "darwin"), patch.object(subprocess, "Popen") as popen:
            self.assertNotEqual(guard.run(PY + ["pass"], cwd=ROOT, env=ENV), 0)
            popen.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "Linux process adoption required")
class GuardTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.enterContext(patch.multiple(guard, _POLL=.01, _SETTLE=.12, _STOP=.5,
                                         _KILL=.5, _UNWIND=.5, _LIMIT=6))

    def run_check(self, code):
        return guard.run(PY + [code], cwd=self.cwd, env=ENV)

    def assert_gone(self):
        pid = int((self.cwd / 'pid').read_text())
        self.assertFalse(Path(f'/proc/{pid}').exists())

    def test_pass_fail_and_repeat_preserve_environment_and_signal_handlers(self):
        before = [signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)]
        self.assertEqual(self.run_check("import os; assert os.environ['ONLY_THIS_ENV']=='test'"), 0)
        self.assertEqual(self.run_check("raise SystemExit(9)"), 9)
        self.assertEqual(self.run_check("pass"), 0)
        self.assertEqual([signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)], before)

    def test_detached_grandchild_fails_success_and_unrelated_child_survives(self):
        other = subprocess.Popen(PY + ["import time; time.sleep(20)"], start_new_session=True)
        try:
            self.assertEqual(self.run_check(detached(SLEEPER)), guard._FAILED)
            self.assertTrue((self.cwd / 'stopped').exists())
            self.assert_gone()
            self.assertIsNone(other.poll())
            self.assertEqual(self.run_check("pass"), 0)
            self.assertIsNone(other.poll())
        finally:
            other.terminate()
            other.wait(timeout=5)

    def test_enforces_kill_for_child_ignoring_termination(self):
        code = SLEEPER.replace("lambda *_: (Path('stopped').touch(), exit_now())", "signal.SIG_IGN")
        self.assertNotEqual(self.run_check(detached(code)), 0)
        self.assert_gone()

    def test_nested_orphan_after_failed_trial_is_stopped(self):
        body = detached(SLEEPER, "time.sleep(20)")
        self.assertNotEqual(self.run_check(detached(body, "raise SystemExit(2)")), 0)
        self.assertTrue((self.cwd / 'stopped').exists())
        self.assert_gone()

    def test_timeout_allows_checker_to_unwind_but_reports_failure(self):
        code = """
import signal, time
from pathlib import Path
def stop(*_):
    Path('interrupted').touch()
    raise SystemExit(0)
signal.signal(signal.SIGINT, stop)
time.sleep(20)
"""
        with patch.object(guard, "_LIMIT", 1):
            self.assertEqual(self.run_check(code), 124)
        self.assertTrue((self.cwd / 'interrupted').exists())

    def test_termination_of_operator_command_is_forwarded(self):
        invocation = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from scripts import ubuntu_trial_guard_4920 as guard
guard._POLL = .01
guard._SETTLE = .05
guard._STOP = guard._UNWIND = .5
raise SystemExit(guard.run({PY + [detached(SLEEPER, 'time.sleep(20)')]!r}, cwd='.', env={ENV!r}))
"""
        with subprocess.Popen(PY + [invocation], cwd=self.cwd, env=ENV, stderr=subprocess.DEVNULL) as cli:
            try:
                until = time.monotonic() + 5
                while not (self.cwd / 'pid').exists():
                    self.assertIsNone(cli.poll())
                    self.assertLess(time.monotonic(), until)
                    time.sleep(.02)
                cli.terminate()
                self.assertNotEqual(cli.wait(timeout=5), 0)
                self.assert_gone()
            finally:
                if cli.poll() is None:
                    cli.kill()


if __name__ == "__main__":
    unittest.main()
