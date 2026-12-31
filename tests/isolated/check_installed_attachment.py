"""Rehearse a real school update with v3 diagnostic snapshots on each side of the switch."""
from argparse import ArgumentParser
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_installed_interruptions as driver
import check_attachment_update as records
import interruptions_course
from scripts.qa_files import _cli_path

SWITCH = driver.replace
RESTORE = driver.recover_copy
FINGERPRINT = driver.fingerprint


def stopped_files(root):
    # SQLite mode=ro may create empty WAL + SHM sidecars for a clean, stopped
    # database. The original comparator already rejects nonempty WAL/journals,
    # symlinks and every change to the main database, reports and submissions.
    files = FINGERPRINT(root)
    empty = files.pop("data/state.sqlite3-wal", None)
    assert empty in (None, sha256(b"").digest())
    return files


def diagnose(app, args, version, interrupted):
    path = app.stage / "check_grading.pyz"
    if not app.log.get("diagnostics"):
        with path.open("xb") as target:
            target.write(records.checker(args.media))
    assert sha256(path.read_bytes()).hexdigest() == app.log["checker_sha256"]
    before = (driver.program(app), stopped_files(app.root))
    result = subprocess.run([sys.executable, "-ISB", path, "--root", app.root, "--json"],
                            capture_output=True, timeout=45, cwd=app.stage)
    assert not result.stderr and result.returncode == int(interrupted)
    view = json.loads(result.stdout)
    assert view["schema"] == "autograde.grading-check.v2" and view["production_approved"] is False
    assert view["scope"] == "institution" and view["edition"] == args.operator
    assert view["release"] == records.release.COMMITS[version][:12]
    assert view["status"] == ("interrupted" if interrupted else "clear")
    counts = view["counts"]
    observed = {name: counts[name] for name in ("waiting", "running", "other_failures")}
    observed["interrupted"] = counts["sandbox_execution_failed"] + counts["worker_interrupted"]
    assert observed == dict(driver.CLEAR, interrupted=int(interrupted))
    assert before == (driver.program(app), stopped_files(app.root))
    app.log.setdefault("diagnostics", []).append(dict(observed, release=view["release"], status=view["status"]))
    return observed


def transition(app, args, manifest, snapshot, *, rollback=False, interrupted=0):
    before = diagnose(app, args, 2 if rollback else 1, interrupted)
    SWITCH(app, args, manifest, snapshot, rollback=rollback, interrupted=interrupted)
    after = diagnose(app, args, 1 if rollback else 2, interrupted)
    assert before == after == app.log["switches"][-1]["grading_at_switch"]


def restore(app, args, current, receipts=4):
    RESTORE(app, args, current, receipts)
    diagnose(app, args, 2, False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--interrupted", action="store_true")
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB on the dedicated Apple Silicon test host")
    os.umask(0o077)
    args.maintenance, args.check, args.verify = None, False, False
    # This dedicated QA process reuses the full school trial with a different
    # sealed release pair. Do not patch either program or the updater under test.
    driver.release = interruptions_course.release = records.release
    driver.fingerprint = stopped_files
    driver.material = records.material
    driver.verify_class = records.validate
    driver.verify_incident = partial(records.validate, interrupted=True)
    driver.replace, driver.recover_copy = transition, restore
    try:
        driver.run(args)
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
