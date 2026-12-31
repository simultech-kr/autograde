"""Engine VM receipt and isolation checks. No service, Docker or VM is started."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Offline classroom VM requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import engine_unit83 as host
    from practice import engine_unit83_guest as guest
finally:
    sys.path[:] = original


def sample():
    return dict(deepcopy(host.profile()), systemd=255, docker="29.1.3")


def record(profile):
    body = json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()
    disk = (host.HEADER.ljust(512, b"\0") + body).ljust(host.DISK_SIZE, b"\0")
    log = "\n".join(host.events(sha256(body).hexdigest()) + ["VZ OK", "STOP", ""]).encode()
    return disk, log


def test_host_cannot_be_a_guest():
    assert guest.PINS is None
    with pytest.raises(ValueError, match="Guest check failed"):
        guest.guard()


def test_dedicated_guest_only_has_approved_inputs():
    files = host.template()
    assert set(host.PINS) == {guest.TOOL, guest.SERVICE, guest.CONFIG, guest.CLASSROOM}
    assert host.HEADER == guest.HEADER
    assert host.profile()["image_sha256"] == guest.IMAGE
    assert host.profile()["mount_bytes"] == guest.CAP
    assert b"exec /usr/lib/systemd/systemd --unit=engine-unit83.target" in files["ag-init"]
    assert b"dockerd" not in files["ag-init"] and b"systemd " in files["prepare.sh"]
    assert b"docker.service docker.socket containerd.service" in files["assemble"]
    assert b":ubuntu/" not in files["assemble"]
    assert b"networkDevices" not in files["boot.swift"] and b"directorySharingDevices" not in files["boot.swift"]
    assert b'readOnly:name == "input.tar"' in files["boot.swift"]
    assert repr(host.PINS).encode() in files["engine-unit83.py"]
    assert b"/etc/autograde-grader" not in files["prepare.sh"] + files["assemble"]
    for item in (guest.CONFIG, guest.SERVICE):
        assert host.checked(host.CONFIG / item, host.PINS[item])


def test_no_unapproved_cli_or_alias(tmp_path):
    candidate = tmp_path / host.TOOL
    candidate.write_bytes(b"modified")
    with pytest.raises(ValueError):
        host.materials(candidate)
    alias = tmp_path / "alias"
    alias.symlink_to(candidate)
    with pytest.raises(ValueError):
        host.checked(alias, sha256(candidate.read_bytes()).hexdigest())


def test_rejects_host_workspaces_before_any_guest_preparation(tmp_path):
    with pytest.raises(ValueError):
        host.exercise(tmp_path / "vm", tmp_path / "node", tmp_path, tmp_path / host.TOOL)


def test_accepts_two_complete_starts_only():
    profile = sample()
    assert host.validate(*record(profile)) == profile
    assert profile["statuses"].count("installed") == profile["statuses"].count("passed") == 2
    assert profile["statuses"].count("unavailable") == 3


@pytest.mark.parametrize("key,other", [
    ("systemd", 254), ("pid1", "bash"), ("docker", "private-identifier"), ("operator_uid", 0),
    ("docker_group", True), ("private_mount", 1), ("containerd_private", False), ("runtime_mode", "0755"),
    ("mount_bytes", 1024 << 20), ("socket_mode", "0666"), ("mount_flags", ["rw", "nosuid"]),
    ("default_socket_contacted", True), ("default_socket_preserved", False), ("service_start_rejected", False),
    ("orphan_containers", False), ("network_interfaces", ["lo", "en0"]), ("starts", 1), ("starts", 2.0),
    ("image_sha256", "0" * 64), ("empty_at_each_start", False), ("runtime_removed_after_both_stops", False),
    ("operator_path_preserved", False), ("selected_node", "v18.20.5"), ("residual_mounts", 1),
    ("statuses", host.CYCLE), ("run_commands", 1), ("synthetic_read_only_probes", 0), ("unknown", "private"),
])
def test_rejects_modified_receipts_even_with_updated_hash(key, other):
    row = sample()
    row[key] = other
    with pytest.raises(ValueError):
        host.validate(*record(row))


def test_independent_source_and_embedded_pins():
    row = sample()
    row["inputs"][guest.SERVICE] = "0" * 64
    with pytest.raises(ValueError):
        host.validate(*record(row))


@pytest.mark.parametrize("bad", [
    lambda log: log.replace(b"STOP", b"HALT"),
    lambda log: log.replace(b"refused", b"skipped"),
    lambda log: log.replace(b"installed", b"present", 1),
    lambda log: log.replace(b"run-confirmed", b"run-confirmed\n[UNIT83] failed", 1),
    lambda log: log.replace(b"receipt ", b"receipt 0"),
])
def test_incomplete_or_changed_console_never_passes(bad):
    disk, log = record(sample())
    with pytest.raises(ValueError):
        host.validate(disk, bad(log))


def test_disk_cannot_contain_unaccounted_bytes():
    disk, log = record(sample())
    for changed in (disk[1:], b"x" + disk[1:], disk[:-1] + b"x"):
        with pytest.raises(ValueError):
            host.validate(changed, log)


def test_verify_is_read_only_and_requires_cleanup(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir(mode=0o700)
    disk, serial = record(sample())
    (trial / "guest.log").write_bytes(serial)
    (trial / "report.raw").write_bytes(disk)
    report = dict(host.collect(trial), temporary_file_bytes=11 << 30)
    (trial / "verified.json").write_text(json.dumps(report))
    (trial / "summary.json").write_text(json.dumps(dict(report, scratch_removed=True)))
    assert host.verify(trial)["passed"] is True
    (trial / "extra").write_bytes(b"preserve")
    with pytest.raises(ValueError):
        host.verify(trial)
    assert (trial / "extra").read_bytes() == b"preserve"


def test_replay_checks_both_original_digests_without_a_raw_disk(tmp_path):
    disk, serial = record(sample())
    report = dict(host.receipt(disk, serial), temporary_file_bytes=11 << 30, scratch_removed=True)
    (tmp_path / "summary.json").write_text(json.dumps(report))
    (tmp_path / "console.json").write_text(json.dumps(serial.decode()))
    assert host.replay(tmp_path) == report
    (tmp_path / "console.json").write_text(json.dumps("\n" + serial.decode()))
    with pytest.raises(ValueError):
        host.replay(tmp_path)
    (tmp_path / "console.json").write_text(json.dumps(serial.decode()))
    report["report_disk_sha256"] = "0" * 64
    (tmp_path / "summary.json").write_text(json.dumps(report))
    with pytest.raises(ValueError):
        host.replay(tmp_path)
