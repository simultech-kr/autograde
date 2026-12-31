"""Synthetic two-machine transcript checks. No guest disks or student data."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu host checks use POSIX tooling", allow_module_level=True)

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import first_x86_verify as trial
    from first_x86_payload import common, controller, instrument
finally:
    sys.path[:] = old

PREFIX = ("[TCG] disk prepared\nQEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20)\n"
          "Copyright (c) 2003-2023 Fabrice Bellard and the QEMU Project developers\n")
MACHINE = "[guest] Ubuntu 24.04 x86_64 linux/amd64 v24.18.0 systemd lo 2"


def digest(doc):
    return sha256(trial.encode(doc)).hexdigest()


@pytest.mark.parametrize("action,script,serialized", [
    ("install", "INSTALL", True), ("install", "RESTORE", True),
    ("inspect", "RESTORE", False), ("preflight", "INSTALL", False),
    ("register-grader", "INSTALL", False), ("install", "PY", False),
])
def test_guest_serializes_only_vm_install_and_redacts_failure(capsys, action, script, serialized):
    from types import SimpleNamespace
    body = common.boot_program("standard")
    payload = {"boot_candidate.py": body, "Autograde-Install.pyz": b"unaltered"}
    guest = instrument(payload)
    assert guest["Autograde-Install.pyz"] == b"unaltered" and payload["boot_candidate.py"] == body
    space = {"__name__": "isolated_test"}
    exec(compile(guest["boot_candidate.py"], "guest", "exec"), space)
    calls = []

    def run(args, **kwargs):
        calls.append(list(args))
        assert kwargs["capture_output"] and kwargs["timeout"] == 2100
        return SimpleNamespace(returncode=1, stdout=b"private-output", stderr=b"SIGABRT private-log")

    space["subprocess"] = SimpleNamespace(run=run, DEVNULL=-3)
    argv = [space["PY"], "-ISB", space[script], action]
    with pytest.raises(RuntimeError):
        space["command"](argv)
    assert calls == [(["/usr/bin/taskset", "-c", "0"] if serialized else []) + argv]
    assert capsys.readouterr().err == "[diagnostic] exit 1\n[diagnostic] SIGABRT\n"


def pair(edition="standard", *, cpu="amd64", tamper=None):
    """Build a fresh independent chain, including fresh hashes for deliberately corrupt fields."""
    def change(phase, doc):
        if tamper and tamper[0] == phase:
            doc.update({tamper[1]: tamper[2]})
        return doc

    config = change("configuration", dict(configuration={
        "standard": "9907ee9a18d8aad33b682efa00c2a58cd99466afa82c26a92a3c3d83970436c3",
        "google": "8bbf2345b154584d5f8f422dab6f414cd4fa80d60b7362e5e8b5f83290ac6e63",
    }[edition], cpu=cpu, edition=edition, rubrics=False, release=trial.FIRST_CLASS))
    transfer = dict(schema=1, phase="source", installation=config, machine="a" * 64, origin="a" * 64,
                    counts=dict(published=1, results=1, receipts=1), production_approved=False,
                    archive="d" * 64, source_check="e" * 64, content="f" * 64)
    model = trial.emergency
    source = change("source", dict(version=2, transfer=transfer, publications=dict.fromkeys(model.review.GROUPS, "6"*64)))
    docs = dict(source=source)
    backup = dict(snapshot_id="20261229T121212Z-abcdef012345", created_at="2026-12-29T12:12:13Z")
    previous = digest(source)
    for phase in ("reserve", "rehearse", "restore"):
        machine = transfer["origin"] if phase == "reserve" else "b" * 64
        row = model.record(phase, source, backup, digest(source), "9"*64, machine, previous)
        docs[phase] = change(phase, dict(row, release=trial.FIRST_CLASS))
        previous = digest(docs[phase])
    docs["verify"] = change("verify", dict(docs["restore"]))
    first = change("first", dict(boot="1"*64, machine="2"*64, cert="3"*64, transfer="4"*64, proof=digest(source),
                                 archive=transfer["archive"], length=12345, score=100, docker="29.1.3", systemd=255))
    second = change("second", dict(boot="5"*64, machine="6"*64, cert="7"*64, transfer=first["transfer"],
                                   checked_receipts=2, score=60, docker="29.1.3", systemd=255))
    evidence, inputs = [], []
    for step, row in enumerate((first, second)):
        staged = controller({"boot_candidate.py": common.boot_program(edition), common.recovery.NAME: b"test"},
                            first if step else None, edition)
        pins = common.move.hashes(staged)
        pins.update({trial.installer.NAME: trial.PROFILE.installer, "Autograde-Runtime-amd64.zip": trial.installer.PINS["amd64"],
                     f"Autograde-Portal-{edition}.zip": trial.PROFILE.archives[edition]})
        inputs.append(pins)
        lines = [MACHINE, "[field] program-" + pins["controller.py"]]
        for event in trial.EVENTS[step]:
            if event.startswith("graded-"):
                lines.append("[lesson] " + trial.encode(trial.lesson(edition, step)).decode().strip())
            if event == "blocked-reserve":
                lines.append("Waiting for the offline clock 12")
            if event in trial.PHASES:
                phase = trial.PHASES[event]
                label = "report" if phase == "source" else "recovery"
                lines.append(f"[{label}] {phase} {digest(docs[phase])} {trial.encode(docs[phase]).decode().strip()}")
            lines.append("[boot] " + event)
        raw = trial.encode(row).rstrip()
        lines.extend(["[boot] proof-" + sha256(raw).hexdigest(), "[ 1234.123456] reboot: Power down"])
        evidence.append(dict(serial=PREFIX + "\r\n".join(lines) + "\r\n", raw=raw.decode()))
    return evidence, inputs


@pytest.mark.parametrize("edition", trial.EDITIONS)
def test_two_real_controller_hashes_and_five_linked_synthetic_receipts(edition):
    evidence, inputs = pair(edition)
    result = trial.verify(edition, evidence, inputs)
    assert result["arch"] == "amd64" and result["edition"] == edition and result["emulated"]
    assert not result["actual_google_signin"] and not result["production_approved"]
    assert result["current"] == 60 and result["previous_best"] == 100
    assert len(result["reports"]) == 5 and result["reports"]["restore"] == result["reports"]["verify"]
    for index, item in enumerate(result["evidence"]):
        assert trial.decode(item, index) == json.loads(evidence[index]["raw"])
        serial = item["serial"]
        assert trial.compact(serial) == serial and serial.endswith("reboot: Power down\n")
        assert "Copyright" not in serial and "1234.123456" not in serial and "VZ OK" not in serial
    assert trial.verify(edition, result["evidence"], inputs) == result
    with pytest.raises(ValueError):
        trial.verify("google" if edition == "standard" else "standard", evidence, inputs)


@pytest.mark.parametrize("old,new", [
    ("[TCG] disk prepared", ""), (trial.QEMU, trial.QEMU + " x"), ("linux/amd64", "linux/arm64"),
    (MACHINE, MACHINE + "\n" + MACHINE), ("[field] program-", "[field] program-pwd-"),
    ("[boot] pending", "[boot] pending\n[boot] pending"), ("clock 12", "clock 121"),
    ("[boot] blocked-review-mismatch", "[boot] restored"), ("[boot] ready", "[boot] ready\npassword"),
    ("[boot] blocked-closure", "[boot] blocked-closure\n[lesson] {}"), ('"prior_best":100', '"prior_best":60'),
    ('"private_column_hidden":true', '"private_column_hidden":1'), ("[boot] graded-60", "[boot] graded-100"),
    ("[ 1234.123456] reboot: Power down", "VZ OK\nSTOP"), ("Power down", "Power down\nsecret"),
    ("Power down\r\n", "Power down"),
])
def test_compaction_rejects_unknown_or_ambiguous_serial(old, new):
    serial = pair()[0][1]["serial"]
    assert old in serial
    with pytest.raises(ValueError, match="AMD64"):
        trial.compact(serial.replace(old, new))


@pytest.mark.parametrize("tamper", [
    ("first", "length", True), ("first", "score", 100.0), ("second", "score", 60.0),
    ("second", "checked_receipts", 2.0), ("second", "boot", "1"*64), ("second", "machine", "2"*64),
    ("second", "cert", "3"*64), ("second", "docker", "29.1.4"), ("second", "transfer", "0"*64),
    ("source", "version", 2.0), ("source", "unexpected", "personal details"),
    ("configuration", "configuration", "96985469349fca2c1a3d4ff931966357e51e730bbd97b987d6f4bc0f2f7f938c"),
    ("configuration", "rubrics", 0),
    ("reserve", "created_at", "2025-01-01T00:00:00Z"), ("rehearse", "closure_sha256", "c"*64),
    ("rehearse", "previous_sha256", "b"*64), ("rehearse", "machine", "a"*64),
    ("restore", "snapshot_id", "20261229T121212Z-abcde0123456"), ("restore", "access_review_confirmed", 1),
    ("verify", "machine", "0"*64), ("verify", "production_approved", True),
])
def test_changed_receipt_is_rejected_even_when_inner_digest_and_seal_are_recomputed(tamper):
    with pytest.raises(ValueError):
        trial.verify("standard", *pair(tamper=tamper))


@pytest.mark.parametrize("key", ["controller.py", "Autograde-Runtime-amd64.zip",
                                 "Autograde-Portal-standard.zip", trial.installer.NAME, "boot_candidate.py"])
def test_replay_is_bound_to_staged_inputs(key):
    evidence, pins = pair()
    pins[0][key] = "f" * 64
    with pytest.raises(ValueError):
        trial.verify("standard", evidence, pins)


def test_architecture_and_controller_are_not_inferred_from_edition():
    with pytest.raises(ValueError):
        trial.verify("standard", *pair(cpu="arm64"))
    evidence, pins = pair()
    with pytest.raises(ValueError):
        trial.verify("standard", evidence, pins[::-1])
    with pytest.raises(ValueError):
        trial.decode(evidence[0], 1)
    evidence[0]["raw"] += " "
    with pytest.raises(ValueError):
        trial.decode(evidence[0], 0)


@pytest.mark.parametrize("step,bad", [(0, "secret"), (1, "[]"), (1, "[" * 2000)])
def test_malformed_result_disk_never_leaks_into_the_error(step, bad):
    evidence, _ = pair()
    row = evidence[step]
    row["serial"] = row["serial"].replace(sha256(row["raw"].encode()).hexdigest(), sha256(bad.encode()).hexdigest())
    row["raw"] = bad
    with pytest.raises(ValueError) as failure:
        trial.decode(row, step)
    assert str(failure.value) == trial.ERROR
