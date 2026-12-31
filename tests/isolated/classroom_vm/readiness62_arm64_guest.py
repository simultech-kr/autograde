"""Observe the independent .62 CLI during both starts of the offline ARM64 QA classroom."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fresh_arm64_guest as fresh
from scripts.delivery_signature.verify import _unique

PIN = "55a0c17beeafbf2a0c6504bb47a0a7f712fc2b77eb309fb929591a6d126ac292"
ROUTES = ("api", "web", "api_route", "next", "instructor_portal", "student_portal",
          "student_bootstrap", "instructor_login")
EXPECTED = ("stopped", "https", "ready") * 2


def probe(tool, op, expected):
    stable = expected == "stable"
    assert fresh.digest(tool) == PIN
    started = time.monotonic_ns()
    command = [sys.executable, "-ISB", tool, "--kits", op.kits,
               "--profile", op.stage / "classroom.json", "--json"]
    child = subprocess.run(command, cwd=op.stage, env=op.env, stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=750)
    duration = (time.monotonic_ns() - started) // 1_000_000
    assert child.returncode == (0 if stable else 1) and not child.stderr and 0 < len(child.stdout) <= 65536
    row = json.loads(child.stdout, object_pairs_hook=_unique)
    assert row["schema"] == "autograde.readiness.v1" and row["release"] == "R10.49.62"
    assert row["signed"] is False and row["production_approved"] is False
    assert datetime.fromisoformat(row["checked_at"]).utcoffset() == timedelta(0)
    assert row["code"] == expected and row["ok"] is stable and row["message"]
    assert row["required"] == 3 and row["interval_seconds"] == 10
    assert type(row["completed"]) is int and row["completed"] == (3 if stable else 0)
    if stable:
        assert row["failed_at"] is None
    else:
        assert type(row["failed_at"]) is int and row["failed_at"] == 1
    assert type(row["elapsed_ms"]) is int and (20000 if stable else 0) <= row["elapsed_ms"] <= duration
    targets = {} if expected == "stopped" else {
        area + "_" + key: "pass" if stable or area == "internal" else "error"
        for area in ("internal", "https") for key in ROUTES
    }
    assert len(row["checks"]) == len(targets)
    assert {item["code"]: item["status"] for item in row["checks"]} == targets
    assert not any(op.stage.glob("ag-ready-*"))
    return dict(code=expected, completed=row["completed"], failed_at=row["failed_at"],
                elapsed_ms=row["elapsed_ms"], routes=len(targets), passed_routes=list(targets.values()).count("pass"))


def trial(args, work):
    # fresh.trial enforces Ubuntu, architecture, private disks, loopback and the synthetic grader.
    tool = args.media / "Autograde-Ready-R10.49.62.pyz"
    assert tool.resolve(strict=True) == tool and tool.is_file() and tool.stat().st_nlink == 1
    ops = fresh.account.install.OperationsTrial
    original = ops.status
    observations = []

    def status(op, expected):
        index = len(observations)
        assert expected == EXPECTED[index]
        phase = "fresh" if index < 3 else "restored"
        code = "stable" if expected == "ready" else expected
        original(op, expected)
        assert op.stage == work / "install" and op.kits == args.media / args.edition / "server"
        observations.append(dict(phase=phase, **probe(tool, op, code)))
        print(f"Readiness checked · {phase} {code}", flush=True)

    with patch.object(ops, "status", status):
        row = fresh.trial(args, work)
    assert len(observations) == 6 and fresh.digest(tool) == PIN
    assert row["clean_stops"] == 2 and row["status_sequence"] == list(EXPECTED)
    assert row["restored"] and row["previous_ide_session_revoked"] and row["replacement_backup_verified"]
    assert row["portal_and_api_history"] == [60, 100, 60] and row["student_latest_and_previous_best"] == [60, 100]
    assert not any(os.path.lexists(work / "install" / name / "run/control.sock") for name in ("s", "offline"))
    return dict(row, readiness=dict(tool_sha256=PIN, signed=False, production_approved=False,
                                    required=3, interval_seconds=10, observations=observations))


if __name__ == "__main__":
    with patch.multiple(fresh.account, trial=trial, current=fresh.release, __doc__=__doc__):
        raise SystemExit(fresh.account.main())
