"""Queue CLI fault trial and privacy guards. No guest, engine or portal is started."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("VM tests require POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import engine_fault84_queue as trial
    from practice import engine_fault84_queue_guest as guest
finally:
    sys.path[:] = original


def sample(first="offline"):
    disk, digest = trial.disk_image()
    lines = list(trial.fault.events())
    for stage in ("offline", "running"):
        idx = lines.index(f"[FAULT84] {stage}-interrupted")
        lines.insert(idx + 1, f"[QUEUE84] {stage} 1 engine {first}")
        idx = lines.index(f"[FAULT84] {stage}-requested")
        lines[idx:idx] = [f"[QUEUE84] {stage} 2 engine needs_grader", f"[QUEUE84] {stage} 3 interrupted ready"]
        idx = lines.index(f"[FAULT84] {stage}-recovered")
        lines[idx+1:idx+1] = [f"[QUEUE84] {stage} 4 waiting ready", f"[QUEUE84] {stage} 5 resolved ready",
                              f"[QUEUE84] {stage} complete 5"]
    lines += ["[UNIT83] receipt " + digest, "VZ OK", "STOP", ""]
    return disk, "\n".join(lines).encode()


def test_no_new_product_inputs_or_network():
    assert guest.QUEUE_SHA is None and guest.TOOL == trial.QUEUE
    original = trial.fault.programs()
    actual = trial.programs()
    assert set(actual) - set(original) == {"engine-queue84.py"}
    assert {name for name in original if original[name] != actual[name]} == {
        "assemble", "engine-unit83.service", "engine-portal83.py"}
    assert trial.PIN.encode() in actual["engine-queue84.py"]
    assert b"/helpers/" + trial.QUEUE.encode() in actual["assemble"]
    assert b"/opt/engine-queue84.py" in actual["engine-unit83.service"]
    assert b'networkDevices' not in actual["boot.swift"]
    assert b'expect("observed")' in actual["engine-portal83.py"]
    assert b'engine_fault84_session.py' in actual["engine-fault84.py"]


def test_only_pinned_cli_and_fresh_parent(tmp_path):
    kit = tmp_path / trial.QUEUE
    kit.write_bytes(b"unknown")
    with pytest.raises(ValueError):
        trial.observer(kit)
    with pytest.raises(ValueError):
        trial.observer(kit.with_name("other.pyz"))
    with pytest.raises(ValueError):
        trial.exercise(tmp_path / "trial", kit, tmp_path, kit, kit)


@pytest.mark.parametrize("engine", ["offline", "unknown"])
def test_both_watches_are_distinct(engine):
    report = trial.receipt(*sample(engine))
    assert report["queue"]["total_samples"] == 10
    assert report["queue"]["sha256"] == trial.PIN
    for stage in ("offline", "running"):
        stream = report["queue"]["watches"][stage]
        assert stream["samples"][0] == "engine " + engine
        assert stream["samples"][-1] == "resolved ready"
        assert stream["cli_exit"] == 0 and stream["follow"]["published"] == stream["follow"]["tracked"] == 1
    assert report["production_approved"] is False
    assert report["observed"] == trial.fault.profile()


@pytest.mark.parametrize("pattern,change", [
    ("offline 1 engine offline", "offline 1 interrupted ready"),
    ("offline 2 engine needs_grader", "offline 2 waiting ready"),
    ("offline 3 interrupted ready", "offline 3 resolved ready"),
    ("offline 4 waiting ready", "offline 4 waiting unknown"),
    ("running 1 engine offline", "running 1 engine needs_grader"),
    ("running 3 interrupted ready", "offline 3 interrupted ready"),
    ("running 3 interrupted ready", "running 4 interrupted ready"),
    ("running 4 waiting ready", "running 4 interrupted offline"),
    ("running 5 resolved ready", "running 5 quiet ready"),
    ("running 5 resolved ready", "running 5 waiting ready"),
    ("running complete 5", "running complete 4"),
    ("offline complete 5", "offline complete 5\n[QUEUE84] otherwise-private"),
    ("STOP", "STOP\n[QUEUE84] running complete 5"),
    ("running-recovered", "running-requested"),
    ("managed-running", "running"),
])
def test_reject_incomplete_misordered_and_extra_observations(pattern, change):
    disk, serial = sample()
    with pytest.raises(ValueError):
        trial.receipt(disk, serial.replace(pattern.encode(), change.encode(), 1))


def output():
    return dict(ok=True, engine="ready", schema="autograde.queue.v1", scope="site", release="R10.49.62",
                production_approved=False, code="resolved", elapsed_seconds=15, samples=3,
                checked_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                counts=dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0),
                follow=dict(tracked=1, completed=1, published=1, held=0, unresolved=0))


def child(row, *, status=0, extra=b""):
    return SimpleNamespace(returncode=status, communicate=lambda timeout: (json.dumps(row).encode(), extra))


def test_only_validated_non_identifying_completion_crosses_guest_boundary(capsys):
    guest.result("offline", 3, child(output()))
    assert capsys.readouterr().out == "[QUEUE84] offline complete 3\n"
    with pytest.raises(ValueError):
        guest.result("offline", 3, child(output(), status=1))
    with pytest.raises(ValueError):
        guest.result("offline", 3, child(output(), extra=b"unexpected"))
    assert not capsys.readouterr().out


@pytest.mark.parametrize("key,value", [
    ("scope", "course"), ("ok", 1), ("production_approved", True), ("unknown", "otherwise-private"),
    ("code", "engine"), ("samples", 2), ("elapsed_seconds", 4), ("engine", "unknown"),
    ("counts.waiting", 1), ("counts.blocked", 1), ("counts.other_failures", 1), ("counts.running", False),
    ("follow.held", 1), ("follow.tracked", 2), ("follow.completed", 0), ("follow.published", 0),
    ("follow.unresolved", 1), ("checked_at", "otherwise-private")
])
def test_strict_final_cli_values(key, value):
    row = output()
    if "." in key:
        section, field = key.split(".")
        row[section][field] = value
    else:
        row[key] = value
    with pytest.raises(ValueError):
        guest.result("running", 3, child(row))


def test_failure_codes_are_filtered():
    error = trial.failure(b"[QUEUE84] offline rejected changed\n[QUEUE84] running rejected otherwise-private\n")
    assert error["observer"] == ["[QUEUE84] offline rejected changed"]
    assert "otherwise-private" not in json.dumps(error) and not error["passed"]


def test_evidence_replayed_and_verified(tmp_path):
    raw = tmp_path / "private"
    raw.mkdir(mode=0o700)
    disk, serial = sample()
    row = dict(trial.receipt(disk, serial), temporary_file_bytes=17 << 30)
    (raw / "report.raw").write_bytes(disk)
    (raw / "guest.log").write_bytes(serial)
    (raw / "verified.json").write_text(json.dumps(row))
    row.update(scratch_removed=True)
    (raw / "summary.json").write_text(json.dumps(row))
    (tmp_path / "console.json").write_text(json.dumps(serial.decode()))
    (tmp_path / "summary.json").write_text(json.dumps(row))
    assert trial.verify(raw) == trial.verify(tmp_path, replay=True) == row
    row["queue"]["watches"]["running"]["follow"]["held"] = 1
    (tmp_path / "summary.json").write_text(json.dumps(row))
    with pytest.raises(ValueError):
        trial.verify(tmp_path, replay=True)
