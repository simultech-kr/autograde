"""Appended only to the disposable AMD64 test client. Never installed in the portal."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from types import SimpleNamespace

TOOL = "af92b95cd67b624bcdd418a15907f30606431170440db8497fd773e15105044c"
PHASES = ("sandbox_create_failed", "sandbox_cleanup_failed", "fixed_stdio_execution_failed",
          "fixed_stdio_protocol_error", "fixed_stdio_toolchain_unavailable",
          "fixed_stdio_input_permissions", "fixed_stdio_invalid_recipe", "sandbox_execution_failed",
          "unknown", "ambiguous")
CODES = ("worker_interrupted", "sandbox_execution_failed")
LOGS = ("complete", "tail", "unavailable", "not_needed")
ACTIONS = ("create", "start", "die", "destroy", "kill", "oom")


def _checked_phase(row, code):
    assert row["scope"] == "receipt" and row["status"] == "interrupted"
    assert row["platform"] == "ubuntu" and row["release"] in ("7e38d1d20d87", "3d1ca87cd4ba")
    assert row["schema"] == "autograde.grading-check.v1" and row["production_approved"] is False
    counts, hints = row["counts"], row["events"]
    assert row["log"] in LOGS and set(hints) == set(PHASES)
    assert all(type(n) is int and n in (0, 1) for n in (*counts.values(), *hints.values()))
    assert code in CODES and counts[code] == sum(counts[k] for k in CODES) == 1
    assert counts["latest"] == 1 and not counts["repeated"]
    if code == "worker_interrupted" or counts["budget_exhausted"]:
        assert not any(hints.values()) and row["log"] == "not_needed"
        assert code != "worker_interrupted" or not counts["budget_exhausted"]
        return ("worker_interrupted" if code == "worker_interrupted" else "budget_exhausted"), "not_needed"
    phase, = [key for key in PHASES if hints[key]]
    assert row["log"] in ("complete", "tail") or (phase == "unknown" and row["log"] == "unavailable")
    return phase, row["log"]


def _diagnose_submission(root, course, sid, code):
    tool = Path(sys.argv[0]).resolve(strict=True).with_name("check_grading.pyz")
    assert tool.is_file() and not tool.is_symlink() and sha256(tool.read_bytes()).hexdigest() == TOOL
    assert type(sid) is str and re.fullmatch(r"bsub_[a-zA-Z0-9_-]{24}", sid)
    result = subprocess.run([sys.executable, "-ISB", tool, "--root", root, "--course", course,
                             "--receipt-stdin", "--json"], input=(sid + "\n").encode("ascii"),
                            env={"PATH": "/usr/bin:/bin"}, capture_output=True, timeout=90)
    assert not result.stderr and len(result.stdout) <= 65536
    row = json.loads(result.stdout)
    if result.returncode == 2:
        errors = ("busy", "changed", "database", "installation", "release", "not_found", "mismatch", "limit")
        return ("error_" + row["error"] if row.get("error") in errors else "error_unknown"), "unavailable"
    assert result.returncode == 1
    return _checked_phase(row, code)


def _case_history(raw, begin, end):
    """This offline VM has only this lesson. No Docker names, IDs or labels leave it."""
    assert 0 < begin < end and len(raw) <= 16384
    result = dict.fromkeys(ACTIONS, 0)
    result.update(nonzero=0, last_die_ms=0)
    for line in raw.decode("ascii").splitlines():
        fields = line.split()
        if not fields or fields[0] not in ACTIONS:
            continue
        kind, when, *details = fields
        stamp = int(when)
        if begin <= stamp <= end:
            result[kind] += 1
            if kind == "die":
                assert len(details) == 1 and details[0].isdigit()
                result["nonzero"] += int(int(details[0]) != 0)
                result["last_die_ms"] = (stamp - begin) // 1_000_000
    assert max(result[k] for k in ACTIONS) <= 16
    return result


def _engine_history(begin, end):
    # Only inspect past lifecycle events after the terminal response. The engine
    # sees no observer requests in a successful run or while an answer runs.
    assert os.listdir("/sys/class/net") == ["lo"] and Path("/dev/vdb").is_block_device()
    fmt = '{{.Action}} {{.TimeNano}} {{index .Actor.Attributes "exitCode"}}'
    events = subprocess.run(["docker", "events", "--since", str(begin // 10**9),
                             "--until", str(end // 10**9 + 1), "--filter", "type=container",
                             "--filter", "label=io.autograde.case", "--format", fmt],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    assert not events.returncode and not events.stderr
    return _case_history(events.stdout, begin, end)


def _observed_submission(demo, app, course, client, task, bundles, code, index, revision):
    """Forward the exact calls and responses. Never turn an interrupted attempt into success."""
    assert index in (0, 1) and revision in (0, 1)
    sid = None
    failure = None
    begin = time.time_ns()
    ordinal = revision * 2 + index + 1

    def forward(route, **kwargs):
        nonlocal sid, failure
        answer = client.request(route, **kwargs)
        if route == f"/v1/assignments/{task}/submissions":
            sid = answer["submission"]["submission_id"]
        elif sid and route == f"/v1/submissions/{sid}":
            state = answer["submission"]
            if state.get("state") == "infra_failed":
                kind = (state.get("failure") or {}).get("code")
                if kind in CODES:
                    failure = kind
        return answer

    try:
        submitted = demo["submit"](SimpleNamespace(request=forward), task, bundles, code)
    except RuntimeError:
        end = time.time_ns()
        if failure is not None:
            elapsed = min(9999999, max(0, (end - begin) // 1_000_000))
            print("[grade-check] interrupted", ordinal, failure, elapsed, flush=True)
            try:
                phase, coverage = _diagnose_submission(app.root, course, sid, failure)
                print("[grade-check] receipt", phase, coverage, flush=True)
            except Exception:
                print("[grade-check] receipt unavailable unavailable", flush=True)
            try:
                totals = _engine_history(begin, end)
                print("[grade-check] engine", *(totals[k] for k in (*ACTIONS, "nonzero", "last_die_ms")), flush=True)
            except Exception:
                print("[grade-check] engine unavailable", flush=True)
        raise
    assert sid and submitted[0] == sid and failure is None
    print("[grade-check] published", ordinal, flush=True)
    return submitted
