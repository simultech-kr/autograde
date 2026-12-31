"""Offline comparison checks for the gradebook Ubuntu trial without new VMs or orders."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_gradebook_ubuntu as host
    import check_assisted_ubuntu as previous
finally:
    sys.path[:] = saved


def prior(cpu, edition):
    platform = "pair" if cpu == "arm64" else "x86"
    record = ROOT / "docs/testing/assets/seat173" / platform / edition / "summary.json"
    row = json.loads(record.read_bytes())
    return row.get("receipt", row)["guest_result"]


def example(cpu, edition):
    # A comparator unit fixture only. Never save this as an installation observation.
    old = prior(cpu, edition)
    data = host.inputs.reference(edition)
    del data["retained_empty_directories"]
    data.update({k: old[k] for k in ("platform", "guest", "scratch_removed", "interruption", "image")})
    data.update(diagnostics=host.inputs.expected(cpu))
    data["routes"].append(data["routes"][0])
    return data


@pytest.fixture(params=["arm64", "amd64"])
def machine(request):
    cpu = request.param
    return cpu, getattr(host, cpu)()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_new_checks_do_not_retarget_older_trials(machine, edition):
    cpu, runner = machine
    old = getattr(previous, cpu)()
    earlier = prior(cpu, edition)
    old.validate(earlier, edition)
    with pytest.raises(ValueError):
        runner.validate(earlier, edition)
    new = example(cpu, edition)
    snapshot = deepcopy(new)
    runner.validate(new, edition)
    assert new == snapshot
    with pytest.raises(ValueError):
        old.validate(new, edition)
    with pytest.raises(ValueError):
        runner.validate(new, "standard" if edition == "google" else "google")
    old.validate(earlier, edition)


@pytest.mark.parametrize("field,value", [
    ("gradebook_recovery.versions", [1, 2]), ("gradebook_recovery.hidden_columns_excluded", False),
    ("pending_draft_refusals", ["rollback-plan"]), ("previous_best", [60, 100]),
    ("upgrade.after", "6927bcf50145"), ("rollback.stale_backup_rejected", False),
    ("rollback.preservation.submission_receipts", 2), ("rollback.preservation.report_revisions", 0),
    ("ide_revocation_preserved", False), ("original_report_link", False),
    ("guest.containers_remaining", 1), ("guest.network_interfaces", ["lo", "eth0"]),
    ("interruption.same_runtime", False), ("interruption.data_config_unchanged", False),
    ("google_connection.student_remains_active", False), ("google_connection.disconnect", False),
    ("scratch_removed", False), ("production_approved", 0), ("candidate_sha256", "0" * 64),
])
def test_incomplete_outcomes_never_pass(machine, field, value):
    cpu, runner = machine
    example_data = example(cpu, "google")
    target = example_data
    *parents, name = field.split(".")
    for member in parents:
        target = target[member]
    target[name] = value
    with pytest.raises(ValueError):
        runner.validate(example_data, "google")


@pytest.mark.parametrize("field,value", [
    ("release", "6927bcf50145"), ("state", "unknown"), ("code", "UPD-UNKNOWN"),
    ("ok", 0), ("elapsed_seconds", True), ("elapsed_seconds", -1), ("unrecognized", "extra"),
])
def test_exact_diagnostic_shape(machine, field, value):
    cpu, runner = machine
    room = example(cpu, "standard")
    room["diagnostics"][-1][field] = value
    with pytest.raises(ValueError):
        runner.validate(room, "standard")


def test_guest_uses_the_same_backup_and_recovery_checks_for_both_platforms(machine):
    cpu, _ = machine
    payload = host.inputs.payload(cpu, "standard")
    assert "gradebook_release.py" in payload and "connection_release.py" not in payload
    assert sha256(payload["installed_gradebook.py"]).digest() == sha256(
        (ROOT / "tests/isolated/installed_gradebook.py").read_bytes()).digest()
    source = payload["seat_lesson.py"]
    assert source.index(b"_refuse_rollback(app, args, draft)\n") < source.index(b"restored = grades.publish")
    assert b'operation in ("rollback-plan", "rollback")' in source
    assert b'"--backup-sha256", backup[-1]' in source and b'UPD-GRADEBOOK-DRAFT' in source
    program = payload["seat_update_guest.py"]
    assert host.inputs.kit.PIN.encode() in program
    assert host.inputs.prior.kit.PIN.encode() not in program
    assert program.index(b"interruption confirmed") < program.index(b"probe_result =") < program.index(b"recovered =")
    assert b'pending == (journal.read_bytes(), record.read_bytes())' in program


def test_unsupported_cpu_and_edition_refused():
    for cpu, edition in (("other", "standard"), ("amd64", "../other")):
        with pytest.raises(ValueError):
            host.inputs.payload(cpu, edition)


@pytest.mark.parametrize("fail_at", [1, 2, 3, None])
def test_arm_boot_preflight_precedes_disk_creation_and_retires_scratch(tmp_path, monkeypatch, fail_at):
    order = []
    target = tmp_path / "trial"

    def command(argv, **kwargs):
        order.append(Path(argv[0]).name)
        assert kwargs["check"] and not target.exists()
        Path(argv[-1]).write_bytes(b"fake launcher")
        if len(order) == fail_at:
            raise host.subprocess.CalledProcessError(1, argv)

    def build(*args):
        assert not list(tmp_path.iterdir())
        order.append("image")
        return "prepared"

    monkeypatch.setattr(host.subprocess, "run", command)
    if fail_at is None:
        assert host._prepare_once(build, None, target, None) == "prepared"
        assert order == ["xcrun", "codesign", "codesign", "image"]
    else:
        with pytest.raises(host.subprocess.CalledProcessError):
            host._prepare_once(build, None, target, None)
        assert len(order) == fail_at and "image" not in order
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failures,verified", [(0, False), (1, False), (2, False), (2, True)])
def test_failed_amd64_trials_do_not_accumulate_or_block_retirement(tmp_path, failures, verified):
    calls = []
    root = tmp_path.resolve() / "google"
    if failures:
        root.mkdir()
        for index in range(failures):
            (root / f"failed-{index:016x}.json").touch()
        if verified:
            (root / "verified.json").touch()
            (root / "waiting.json").touch()
    files = set(tmp_path.rglob("*"))
    args = (lambda *args: calls.append(args), None, "google", root, None, None, {}, {})
    if failures == 2 and not verified:
        with pytest.raises(ValueError):
            host._limited_trial(*args)
        assert not calls
    else:
        host._limited_trial(*args)
        assert len(calls) == 1
    assert files == set(tmp_path.rglob("*"))
