"""Verify the assisted Ubuntu trial's host checks without booting a VM."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX guest verification", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_assisted_ubuntu as host
    import connection_update_payload as previous
    import check_connection_x86 as old_amd
finally:
    sys.path[:] = saved


def baseline(cpu, edition):
    trial = "pair" if cpu == "arm64" else "x86"
    row = json.loads((ROOT / "docs/testing/assets/seat171" / trial / edition / "summary.json").read_bytes())
    return row.get("receipt", row)["guest_result"]


@pytest.fixture(params=["arm64", "amd64"])
def machine(request):
    mode = request.param
    return mode, host.arm64() if mode == "arm64" else host.amd64()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_previous_release_is_distinct_and_still_valid(machine, edition):
    cpu, runner = machine
    old = previous if cpu == "arm64" else old_amd
    earlier = baseline(cpu, edition)
    old.validate(earlier, edition)
    with pytest.raises(ValueError):
        runner.validate(earlier, edition)
    updated = dict(earlier, updater_sha256=host.inputs.kit.PIN, diagnostics=host.inputs.expected(cpu))
    snapshot = deepcopy(updated)
    runner.validate(updated, edition)
    assert snapshot == updated
    with pytest.raises(ValueError):
        old.validate(updated, edition)
    with pytest.raises(ValueError):
        runner.validate(updated, "google" if edition == "standard" else "standard")
    old.validate(earlier, edition)


@pytest.mark.parametrize("key,value", [
    ("cpu", "other"), ("state", "previous_restored"), ("elapsed_seconds", -3), ("elapsed_seconds", True),
    ("signal", "SIGBUS"), ("operation", "upgrade"), ("ok", 0), ("code", "UPD-UNKNOWN"),
    ("path", "/tmp/private-input"), ("message", "extra details"), ("next_action", ""),
])
def test_each_child_failure_must_match_the_fixed_catalog(machine, key, value):
    cpu, runner = machine
    original = baseline(cpu, "google")
    report = dict(original, updater_sha256=host.inputs.kit.PIN, diagnostics=host.inputs.expected(cpu))
    report["diagnostics"][-1][key] = value
    with pytest.raises(ValueError):
        runner.validate(report, "google")


@pytest.mark.parametrize("change", ("stale", "sequence", "journal", "restore", "password", "approval", "revoked"))
def test_recovery_guards_survive_new_report(machine, change):
    cpu, runner = machine
    original = baseline(cpu, "standard")
    report = dict(original, updater_sha256=host.inputs.kit.PIN, diagnostics=host.inputs.expected(cpu))
    if change == "stale":
        report["diagnostics"].pop(0)
    elif change == "sequence":
        report["diagnostics"].reverse()
    elif change == "journal":
        report["interruption"]["after_source_move"] = False
    elif change == "restore":
        report["interruption"]["submission_receipts"] = 2
    elif change == "password":
        report["previous_student_cookies_rejected"] = False
    elif change == "approval":
        report["production_approved"] = True
    else:
        report["ide_refresh_refused_after_rollback"] = False
    with pytest.raises(ValueError):
        runner.validate(report, "standard")


def test_guest_executes_real_update_and_probes_before_recovery(machine):
    cpu, _ = machine
    code = host.inputs.guest(cpu)
    assert host.inputs.kit.PIN.encode() in code and previous.kit.PIN.encode() not in code
    assert b"lesson.exercise(app, args)" in code and b"result = subprocess.run(cmd, **kwargs)" in code
    assert code.index(b"interruption confirmed") < code.index(b"probe_result =") < code.index(b"recovered =")
    assert b'pending == (journal.read_bytes(), record.read_bytes())' in code
    assert b'assert result.returncode == 86' in code
    assert b"UPD-BACKUP-STALE" in code and b"UPD-RECOVER" in code


def test_unknown_platform_and_replayed_profile_fail():
    with pytest.raises(ValueError):
        host.inputs.expected("unknown")
    with pytest.raises(ValueError):
        host.inputs.reference("unlisted")
    with pytest.raises(ValueError):
        host.inputs.validate({}, "standard", retry=True)
