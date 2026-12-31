"""Private child for a single local classroom. Only allowlisted outcomes cross the process boundary."""
from contextlib import ExitStack, contextmanager, redirect_stdout
from functools import wraps
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated"), str(ROOT / "src")]

from scripts.station55_diagnostics import classify


class Monitor:
    """Watch actual .55 QA in this process only. No new retries or changes to grading timeouts."""
    def __init__(self):
        self.stage = "install"
        self.backups = 0
        self.failure = None

    def __getattr__(self, name):
        return getattr(subprocess, name)

    def run(self, args, **kwargs):
        # The second install invocation is an intentional refusal test. Only
        # real installation gets the setup driver's full 2100 s + teardown.
        if len(args) >= 4 and Path(args[2]).name == "Autograde-Setup.pyz":
            if args[3] == "install" and kwargs.get("timeout") == 750:
                self.stage = "reinstall" if self.backups else "install"
                kwargs["timeout"] = 2160
            elif args[3] == "inspect":
                self.stage = "inspect"
        elif len(args) >= 4 and Path(args[2]).name == "deploy.py":
            if args[3] == "start":
                self.stage = "restored_start" if self.backups else "start"
            elif args[3] == "stop" and sys.exception() is None:
                self.stage = "stop"
        return subprocess.run(args, **kwargs)

    def observe(self, name, original):
        @wraps(original)
        def invoke(*args, **kwargs):
            previous = self.stage
            self.stage = "restored_backup" if name == "backup" and self.backups else name
            try:
                result = original(*args, **kwargs)
            except Exception as error:
                if self.failure is None:
                    self.failure = classify(error, self.stage)
                raise
            if name == "backup":
                self.backups += 1
            self.stage = previous
            return result
        return invoke

    @contextmanager
    def track(self, app):
        # account_checks adds checks around the original functions. Install
        # these observers first and restore every reference on normal/error exit.
        qa = app.install
        with ExitStack() as stack:
            stack.callback(setattr, qa, "subprocess", qa.subprocess)
            qa.subprocess = self
            for module, attr, stage in (
                (qa, "_course", "first_class"), (qa, "prior_ide", "ide"),
                (qa, "_init_account", "permissions"),
                (qa.OperationsTrial, "snapshot", "backup"), (qa.OperationsTrial, "restore", "restore"),
                (qa, "verify_recovered", "resubmit"), (qa, "_portal_navigation", "navigation"),
                (qa, "_task_return", "navigation"), (app.accounts, "probes", "login"),
                (app.accounts, "administrator", "permissions"), (app.accounts, "verify_teacher", "permissions"),
            ):
                original = getattr(module, attr)
                stack.callback(setattr, module, attr, original)
                setattr(module, attr, self.observe(stage, original))
            yield


def main():
    import check_account_release as app
    from scripts import station55_receipts as receipts

    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == "linux"
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0
            and len(sys.argv) == 2 and sys.argv[1] in ("standard", "google")):
        return 2
    edition = sys.argv[1]
    options = SimpleNamespace(media=Path.cwd(), mode="install", edition=edition)
    monitor = Monitor()
    try:
        with redirect_stdout(sys.stderr), app.exclusive_rehearsal(), monitor.track(app), \
                TemporaryDirectory(prefix="ag-account-", dir="/tmp") as tmp:
            report = app.trial(options, Path(tmp))
            receipts.validate(report, edition, app.upgrade.host())
    except Exception as error:
        print(json.dumps(dict(ok=False, code=monitor.failure or classify(error, monitor.stage))))
        return 1
    print(json.dumps(dict(ok=True, receipt=report), allow_nan=False))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
