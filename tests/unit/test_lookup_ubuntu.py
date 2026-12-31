"""Offline .62 → .63 → .62 acceptance checks. No guest, disk image or socket is created."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Ubuntu guest verification uses POSIX file handling", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
VM = ROOT / "tests/isolated/classroom_vm"
_paths = sys.path[:]
try:
    sys.path[:0] = [str(VM), str(VM.parent)]
    import ide_rehearsal as suite
    import lookup_amd64 as amd
    import lookup_verify as lookup
    import receipt_amd64 as previous
finally:
    sys.path[:] = _paths

gate = suite.gate
EDITIONS = ("standard", "google")
TARGETS = ("ubuntu-arm64", "ubuntu-amd64")


def test_only_the_issued_update_is_available():
    assert gate.pair(63) == (lookup.prior, lookup.current)
    assert suite.scenarios(63, False) == ("update",)
    assert suite.scenarios(62, False) == ("update", "capacity40")
    assert gate.input_pin(63, "update") == lookup.INPUT_PIN != gate.input_pin(62, "update")
    assert len({lookup.INPUT_PIN, *amd.PINS.values(), *previous.PINS.values()}) == 5
    for mode in ("install", "capacity40", "final"):
        with pytest.raises(ValueError):
            gate.input_pin(63, mode)
        with pytest.raises(ValueError):
            gate.expected("standard", mode, 63)
        with pytest.raises(ValueError):
            list(lookup.inventory63(None, mode, None))
    with pytest.raises(ValueError):
        suite.scenarios(63, True)


@pytest.mark.parametrize("cli,arguments", [
    (suite.main, ["result", "--release", "63", "--final-only"]),
    (suite.main, ["result", "--release", "64"]),
    (suite.arm.main, ["install", "builder", "result", "--release", "63"]),
    (amd.main, ["--edition", "standard", "--output", "result", "--release", "62"]),
])
def test_cli_refuses_incompatible_release_before_boot(monkeypatch, cli, arguments, capsys):
    monkeypatch.setattr(sys, "argv", ["trial", "--media", "unused", "--verify", *arguments])
    with pytest.raises(SystemExit) as error:
        cli()
    assert error.value.code == 2
    # A generic refusal to run outside python3.12 -ISB would not exercise the version check.
    assert "python3.12 -ISB" not in capsys.readouterr().err


@pytest.mark.parametrize("edition", EDITIONS)
def test_guest_uses_the_matching_compact_and_lookup_driver(edition):
    shell = amd.guest(edition).decode()
    assert f'qa="media/$base/Autograde-Compact-{edition}-ubuntu-amd64.zip"' in shell
    assert f"for edition in {edition}; do" in shell and amd.profile.MARK in shell
    arm = (VM / "accounts_trial").read_bytes().replace(b"R10.49.55", b"R10.49.61")
    arm = arm.replace(b"check_account_release.py", b"receipt_vm_update.py")
    with pytest.raises(ValueError):
        lookup.guest(arm.replace(b"R10.49.61", b"R10.49.62"))
    for bootstrap in (shell, lookup.guest(arm).decode()):
        assert "base=Autograde-Compact-R10.49.62" in bootstrap
        assert 'unzip -p "$qa" server.tar.gz' in bootstrap and "qa.zip" not in bootstrap
        assert "exercise=tests/isolated/lookup_vm_update.py" in bootstrap
        assert "ls /sys/class/net" in bootstrap and "== lo" in bootstrap


def test_unreviewed_inputs_and_wrong_version_refused(monkeypatch):
    with pytest.raises(ValueError, match="guest inventory"):
        list(lookup.inventory63(None, "update", lambda *_: [("other", b"changed")]))
    with pytest.raises(ValueError):
        amd.guest("standard google")
    monkeypatch.setattr(amd.transport, "inventory", lambda *_: [("other", b"changed")])
    with pytest.raises(ValueError, match="inventory"):
        amd.manifest(None, "standard")
    monkeypatch.setattr(lookup.current, "VERSION", "R10.49.62")
    with pytest.raises(ValueError, match="release pair"):
        gate.pair(63)
    with pytest.raises(ValueError, match="upgrade pair"):
        next(amd.inventory(None, "standard"))


@pytest.mark.parametrize("edition", EDITIONS)
def test_contract_keeps_exact_ids_and_previous_backups(edition):
    arm = gate.expected(edition, "update", 63)
    x86 = amd.expected(edition)
    assert arm == lookup.expected(edition)
    assert {k for k in x86 if x86[k] != arm.get(k)} == {
        "target", "tcg", "offline_sha256", "grader", "interruption_recovery", "missing_css_recovery"}
    for target, row in zip(TARGETS, (arm, x86), strict=True):
        assert row["after"] == lookup.current.ARCHIVES[edition]
        assert row["before"] == lookup.prior.ARCHIVES[edition]
        assert row["offline_sha256"] == gate.base._compact(lookup.prior)[f"Autograde-Compact-{edition}-{target}.zip"]
        assert row["receipt_lookup"] == dict(confirmed=3, distinct_ide_uploads=2, missing_key_empty=True,
                                             older_and_latest_distinguished=True, history_unchanged=True,
                                             unsupported_before_and_after=True, rollback_original_ids_preserved=True)
        assert [item["lookup_enabled"] for item in row["account_checks"]["starts"]] == [False, False, True, False]
        assert [item["submission_receipts"] for item in row["restore_readers"]] == [2, 2, 2, 3, 3, 3]
        assert row["student_latest_and_previous_best"] == [[100, 60], [60, 100]]


@pytest.fixture(params=TARGETS)
def evidence(request, monkeypatch):
    """Exercise the real parsers against synthetic, checksum-consistent result slots in memory."""
    tcg = request.param == "ubuntu-amd64"
    home = Path("/synthetic-lookup")
    listing = amd.run.sums({"fast_update_trial": sha256(b"sample").hexdigest()})
    pin = sha256(listing).hexdigest()
    files = {"staged.sha256": listing}

    def read(path, limit):
        assert path.parent == home and len(files[path.name]) <= limit
        return files[path.name]

    if tcg:
        monkeypatch.setitem(amd.PINS, "standard", pin)
        monkeypatch.setattr(amd.verifier.run.x86_host, "private", lambda folder: None)
        monkeypatch.setattr(amd.verifier, "_read", read)
        monkeypatch.setattr(amd, "_read", read)
    else:
        monkeypatch.setattr(lookup, "INPUT_PIN", pin)
        monkeypatch.setattr(gate, "_read", read)

    def verify(edit=None, replace=None, extra=False):
        lines = ['PRETTY_NAME="Ubuntu 24.04 LTS"', "Python 3.12.1", "fast_update_trial: OK"]
        lines.extend(["QEMU emulator version 9", "Linux 6-generic x86_64", "Docker version 26",
                      "v24.18.0", amd.host.ARCH_CHECK, amd.profile.MARK] if tcg else
                     ["Linux 6-generic aarch64", "v26.15.1", "VZ OK"])
        disk = bytearray(gate.run.DISK_SIZE)
        disk[:10] = b"1234567890"
        if tcg:
            disk[10] = 10
        for index, edition in enumerate(("standard",) if tcg else EDITIONS, 1):
            row = amd.expected(edition) if tcg else lookup.expected(edition)
            row["elapsed_seconds"] = 1.5
            if edit and (tcg or edition == "google"):
                edit(row)
            raw = json.dumps(row).encode()
            start = index << 20
            disk[start:start + len(raw)] = raw
            lines.extend([f"START {edition}", f"{sha256(raw).hexdigest()}  {edition}.json", f"CLEAN {edition}"])
        lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine",
                      "reboot: Power down" if tcg else "STOP"])
        if replace:
            lines[lines.index(replace)] = "invalid"
        if extra:
            disk[-1] = 1
        files["guest.log"] = "\n".join(lines).encode()
        files["report.raw"] = bytes(disk)
        result = amd.collect(home, listing, "standard") if tcg else gate.collect(home, "update", listing, 63)
        return json.loads(result["verified.json"])

    return request.param, verify


def test_complete_shutdown_and_target_required(evidence):
    target, verify = evidence
    report = verify()
    assert report["release"] == "R10.49.63" and report["target"] == target
    assert report["synthetic"] and not report["production_approved"]
    tcg = target == "ubuntu-amd64"
    assert report["interruption_recovery_tested"] is not tcg
    for event in ([amd.profile.MARK, "v24.18.0", "reboot: Power down"] if tcg else
                  ["Linux 6-generic aarch64", "v26.15.1", "STOP"]):
        with pytest.raises(ValueError):
            verify(replace=event)
    with pytest.raises(ValueError):
        verify(extra=True)


@pytest.mark.parametrize("field,invalid", [
    ("receipt_lookup.confirmed", 2),
    ("receipt_lookup.older_and_latest_distinguished", False),
    ("receipt_lookup.distinct_ide_uploads", 3),
    ("receipt_lookup.history_unchanged", False),
    ("receipt_lookup.missing_key_empty", False),
    ("receipt_lookup.rollback_original_ids_preserved", False),
    ("account_checks.starts.2.lookup_enabled", False),
    ("account_checks.starts.3.lookup_enabled", True),
    ("restore_readers.5.submission_receipts", 2),
    ("backup_checks", 0),
    ("platform", "darwin"),
    ("update_sha256", "0" * 64),
])
def test_false_claim_rejected_even_with_correct_payload_hash(evidence, field, invalid):
    def mutate(row):
        keys = field.split(".")
        for key in keys[:-1]:
            row = row[int(key) if key.isdigit() else key]
        row[keys[-1]] = invalid

    _, verify = evidence
    with pytest.raises(ValueError, match=field.split(".")[0]):
        verify(edit=mutate)


@pytest.mark.parametrize("target,editions", [("ubuntu-arm64", EDITIONS), ("ubuntu-amd64", ("standard",)),
                                               ("ubuntu-amd64", ("google",))])
def test_official_archives_if_provided(target, editions):
    if not (source := os.getenv("AUTOGRADE_SOURCE_TEST_KITS")):
        pytest.skip("Requires the reviewed field, server, replacement and update media")
    media = Path(source).resolve(strict=True)
    if target == "ubuntu-arm64":
        listing = suite.arm.manifest(media, "update", release=63)
        pin = lookup.INPUT_PIN
    else:
        listing = amd.manifest(media, editions[0])
        pin = amd.PINS[editions[0]]
    files = gate.base._sums(listing, pin)
    folder = f"media/Autograde-Compact-{lookup.prior.VERSION}"
    update = lookup.current.UPDATE
    expected = {f"{folder}/SHA256SUMS": lookup.prior.SUMS_PIN,
                f"media/{Path(update).stem}/{update}": lookup.current.DELIVERIES[update]}
    for edition in editions:
        name = f"Autograde-Compact-{edition}-{target}.zip"
        expected[f"{folder}/{name}"] = gate.base._compact(lookup.prior)[name]
    assert {name: digest for name, digest in files.items() if name.startswith("media/")} == expected
    assert files["docs/testing/assets/compact62/SHA256SUMS"] == lookup.prior.SUMS_PIN
    for name in ("tests/isolated/lookup_vm_update.py", "scripts/portal_update/lookup_release.py",
                 "scripts/portal_update/receipt_install.py"):
        assert files[name] == sha256((ROOT / name).read_bytes()).hexdigest()
