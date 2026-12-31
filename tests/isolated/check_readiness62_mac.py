"""Exercise the independent readiness tool on a disposable .62 Apple Silicon classroom.

Use Python 3.12 -IB with the preloaded local grader, original media and a short
new output directory under /private/tmp. Only the existing synthetic trial runs.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import check_classroom62_install as classroom
from institution_guard import check_ports, exclusive_rehearsal
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run
from scripts.portal_setup import diagnose
from scripts.qa_files import _cli_path, _read

VERSION = "R10.49.62"
STATES = ("stopped", "https", "ready") * 2
TOOL = f"Autograde-Ready-{VERSION}.pyz"


def _observe(tool, op, expected):
    start = time.monotonic_ns()
    child = subprocess.run([sys.executable, "-ISB", tool, "--kits", op.kits, "--profile",
                            op.stage / "classroom.json", "--json"], cwd=op.stage, env=op.env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=750)
    wall_ms = (time.monotonic_ns() - start) // 1_000_000
    stable = expected == "stable"
    assert child.returncode == (0 if stable else 1) and not child.stderr
    assert 0 < len(child.stdout) <= 64 << 10
    row = json.loads(child.stdout, object_pairs_hook=_unique)
    assert row["schema"] == "autograde.readiness.v1" and row["release"] == VERSION
    assert row["signed"] is False and row["production_approved"] is False
    assert datetime.fromisoformat(row["checked_at"]).utcoffset() == timedelta(0)
    assert row["ok"] is stable and row["code"] == expected and row["message"]
    assert row["required"] == 3 and row["interval_seconds"] == 10
    assert type(row["completed"]) is int and row["completed"] == (3 if stable else 0)
    assert row["failed_at"] is None if stable else type(row["failed_at"]) is int and row["failed_at"] == 1
    assert type(row["elapsed_ms"]) is int and (20_000 if stable else 0) <= row["elapsed_ms"] <= wall_ms
    checks = row["checks"]
    assert type(checks) is list
    routes = {} if expected == "stopped" else {
        f"{scope}_{key}": "pass" if stable or scope == "internal" else "error"
        for scope in ("internal", "https") for key in diagnose.ROUTES
    }
    assert len(routes) == len(checks) == (0 if expected == "stopped" else 16)
    assert {item["code"]: item["status"] for item in checks} == routes
    # Never store raw child output, even when the tool exits successfully.
    return dict(code=expected, completed=row["completed"], failed_at=row["failed_at"],
                routes=len(routes), passed_routes=list(routes.values()).count("pass"), elapsed_ms=row["elapsed_ms"])


def _trial(args, work, mark):
    # Work from an isolated, digest-checked copy throughout both installations.
    data = _read(args.tool, 16 << 20)
    assert re.fullmatch(r"[0-9a-f]{64}", args.sha256) and sha256(data).hexdigest() == args.sha256
    tool = work / TOOL
    with tool.open("xb") as out:
        out.write(data)
    observations = []
    operations = classroom.install.OperationsTrial
    original = operations.status

    def status(op, expected):
        i = len(observations)
        assert expected == STATES[i]
        phase = "fresh" if i < 3 else "restored"
        code = "stable" if expected == "ready" else expected
        mark(f"{phase}_{code}")
        original(op, expected)
        assert op.stage == work / "app/trial" and op.kits == work / "unpacked/server"
        assert _read(tool, 16 << 20) == data
        observations.append(dict(phase=phase, **_observe(tool, op, code)))
        if code == "stable":
            mark(f"{phase}_classroom")

    mark("install")
    with patch.object(operations, "status", status):
        trial = classroom.trial(args.media, work, args.edition)
    mark("verify")
    assert len(observations) == 6 and _read(tool, 16 << 20) == data == _read(args.tool, 16 << 20)
    report = trial["classroom"]
    assert report["ok"] and report["release"] == VERSION and report["edition"] == args.edition
    assert report["restored"] and report["status_sequence"] == list(STATES)
    assert report["synthetic"] is True and report["loopback"] is True and report["physical_seats"] is False
    assert report["production_approved"] is False and report["external_google_account_tested"] is False
    assert report["portal_and_api_history"] == [60, 100, 60]
    assert report["latest"] == 60 and report["previous_best"] == 100
    assert report["clean_stops"] == 2 and report["previous_ide_session_revoked"] is True
    stage = work / "app/trial"
    assert not any(stage.glob("ag-ready-*"))
    assert not any(os.path.lexists(stage / base / "run/control.sock") for base in ("s", "offline"))
    check_ports()
    return dict(release=VERSION, target=classroom.TARGET, edition=args.edition, tool_sha256=args.sha256,
                classroom_sha256=trial["sha256"], readiness=observations, clean_stops=2, synthetic=True,
                loopback=True, restored=True, physical_seats=False, external_google_account_tested=False,
                portal_and_api_history=report["portal_and_api_history"], latest=60, previous_best=100,
                signed=False, production_approved=False, passed=True)


@contextmanager
def _private_output():
    # Also suppress subprocesses which inherit the real file descriptors.
    sys.stdout.flush()
    sys.stderr.flush()
    with os.fdopen(os.dup(1), "w") as out, os.fdopen(os.dup(2), "w") as err, open(os.devnull, "w") as sink:
        try:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
            yield err
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(out.fileno(), 1)
            os.dup2(err.fileno(), 2)


def _cancel(*_):
    raise KeyboardInterrupt


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "tool", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    stage = "inputs"
    try:
        if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
                and sys.dont_write_bytecode and sys.platform == "darwin" and os.getuid() == os.geteuid() != 0
                and classroom.install.host() == classroom.TARGET):
            return 2
        signal.signal(signal.SIGTERM, _cancel)
        assert args.media.resolve(strict=True) == args.media and args.media.is_dir()
        assert len(os.fsencode(args.output / "work-00000000/app/trial/s/run/control.sock")) <= 100
        with _private_output() as err:
            def mark(value):
                nonlocal stage
                stage = value
                print(f"[readiness] {value}", file=err, flush=True)

            with exclusive_rehearsal(), qa_run.attempt(args.output, args.media) as (work, summary):
                summary.update(_trial(args, work, mark))
                mark("cleanup")
                summary["temporary_file_bytes"] = sum(
                    info.st_size for p in work.rglob("*") if stat.S_ISREG((info := p.lstat()).st_mode))
            assert not os.path.lexists(work)
            assert json.loads(_read(args.output / "summary.json", 64 << 10)) == dict(summary, scratch_removed=True)
    except KeyboardInterrupt:
        error = "interrupted"
    except subprocess.TimeoutExpired:
        error = "timeout"
    except Exception:
        error = "failed"
    else:
        print(json.dumps(dict(ok=True, release=VERSION, scratch_removed=True)))
        return 0
    print(json.dumps(dict(ok=False, stage=stage, error=error)), file=sys.stderr)
    return 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
