"""Offline portal rehearsal invariants. No service, VM or network access."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Offline classroom VM requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    from practice import engine_portal83 as portal
    from practice import engine_portal83_guest as guest
finally:
    sys.path[:] = original


def recording(data):
    payload = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    disk = (portal.unit.HEADER.ljust(512, b"\0") + payload).ljust(portal.unit.DISK_SIZE, b"\0")
    log = "\n".join(portal.events(sha256(payload).hexdigest()) + ["VZ OK", "STOP", ""]).encode()
    return disk, log


def test_only_qa_controller_and_outer_limits_change():
    before = portal.unit.template()
    after = portal.programs()
    assert guest.FIXTURE_SHA is None
    assert set(after) - set(before) == {"engine-portal83.py"}
    assert {k for k in before if before[k] != after[k]} == {"assemble", "engine-unit83.service"}
    assert b"truncate -s 16G root.img" in after["assemble"]
    assert b"networkDevices" not in after["boot.swift"] and b"directorySharingDevices" not in after["boot.swift"]
    assert portal.QA.encode() in after["engine-portal83.py"]
    assert "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip" in guest.BOOTSTRAP
    assert "google" not in guest.BOOTSTRAP and "--no-index" in guest.BOOTSTRAP
    assert portal.approved()["media/" + portal.unit.CLASSROOM] == portal.unit.PINS[portal.unit.CLASSROOM]


def test_first_class_checks_preserved_with_single_installation():
    source = dict(portal.FRESH._fixtures())[portal.SOURCE]
    body = portal.focus(source)
    for command in (b'verify_grader(target, env, stage)', b'run("start")', b'run("stop")',
                    b'_course(source, root, env, web, api, owner, image)', b'restart_engine(root)',
                    b'verify_recovered(trial, web, api)', b'operations.status("ready")'):
        assert body.count(command) == 1
    assert body.count(b"with running():") == 2
    assert body.index(b"restart_engine(root)") > body.index(b"trial = _course(")
    assert b'operations.restore(' not in body and b'root.rename(' not in body
    with pytest.raises(ValueError):
        portal.focus(source + b"\n")


def test_existing_or_unrelated_folder_never_starts_a_vm(tmp_path):
    with pytest.raises(ValueError):
        portal.exercise(tmp_path / "trial", tmp_path / "node", tmp_path, tmp_path / portal.unit.TOOL)


def test_controller_rejects_early_or_unknown_responses(capsys):
    for row in (b"second-clean\n", b"unexpected private-value\n", b""):
        read, write = os.pipe()
        with os.fdopen(write, "wb") as stream:
            stream.write(row)
        with os.fdopen(read, "rb", buffering=0) as stream, pytest.raises(ValueError):
            guest.notice(SimpleNamespace(stdout=stream), "first-clean")
    assert "private-value" not in capsys.readouterr().out


def test_receipt_tracks_real_restart_and_old_scores():
    payload = portal.profile()
    observed = portal.receipt(*recording(payload))
    assert observed["passed"] is True
    assert observed["production_approved"] is observed["detached_restore"] is observed["browser_tested"] is False
    assert payload["scores"] == [60, 100, 60] and payload["previous_best"] == [60, 100]
    assert payload["engine_status"].count("installed") == payload["engine_status"].count("passed") == 2


@pytest.mark.parametrize("key,other", [
    ("engine_starts", 1), ("portal_clean_stops", 1), ("setup_installations", 2), ("operator_uid", 0),
    ("docker_group", True), ("residual_mounts", 1), ("orphan_containers", False), ("mount_bytes", 512 << 20),
    ("private_mount", False), ("managed_case_events_on_both_engines", False), ("network_interfaces", ["en0", "lo"]),
    ("engine_status", portal.CYCLE), ("engine_image_sha256", "0"*64), ("history_source_hashes_verified", 2),
    ("scores", [100, 100, 60]), ("previous_best", [60, 60]), ("existing_scores_after_restart", [60, 100]),
    ("mfa", 1), ("student_claims", 1), ("logout_verified", False),
    ("sqlite_same_inode_and_digest_during_engine_restart", False), ("qa_sha256", "0"*64), ("unknown", "x"),
])
def test_modified_records_fail_even_with_recomputed_hash(key, other):
    payload = deepcopy(portal.profile())
    payload[key] = other
    with pytest.raises(ValueError):
        portal.receipt(*recording(payload))


@pytest.mark.parametrize("anchor", [b"[PORTAL83] setup", b"state-intact", b"managed-grading", b"first-clean",
                                    b"second-clean", b"installed", b"STOP"])
def test_missing_steps_rejected(anchor):
    disk, log = recording(portal.profile())
    with pytest.raises(ValueError):
        portal.receipt(disk, log.replace(anchor, b"missing", 1))


def test_both_evidence_formats_recheck_device_identities(tmp_path):
    home = tmp_path / "private"
    home.mkdir(mode=0o700)
    disk, log = recording(portal.profile())
    record = dict(portal.receipt(disk, log), temporary_file_bytes=17 << 30)
    summary = dict(record, scratch_removed=True)
    (home / "report.raw").write_bytes(disk)
    (home / "guest.log").write_bytes(log)
    (home / "verified.json").write_text(json.dumps(record))
    (home / "summary.json").write_text(json.dumps(summary))
    (tmp_path / "console.json").write_text(json.dumps(log.decode()))
    (tmp_path / "summary.json").write_text(json.dumps(summary))
    assert portal.verify(home) == portal.verify(tmp_path, replay=True) == summary
    (tmp_path / "console.json").write_text(json.dumps("\n" + log.decode()))
    with pytest.raises(ValueError):
        portal.verify(tmp_path, replay=True)
    (home / "leftover").write_text("preserve")
    with pytest.raises(ValueError):
        portal.verify(home)
    assert (home / "leftover").read_text() == "preserve"
