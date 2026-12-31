"""Receipt checks only. No Docker engine, VM launch, network, or live classroom."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import tarfile

import pytest


if os.name != "posix":
    pytest.skip("The receipt reader uses POSIX path checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
VM = ROOT / "tests/isolated/classroom_vm/practice"
SPEC = spec_from_file_location("practice_room_vm", VM / "run.py")
vm = module_from_spec(SPEC)
SPEC.loader.exec_module(vm)


def digest(payload):
    return sha256(payload).hexdigest()


@pytest.fixture
def media(tmp_path):
    path = tmp_path.resolve() / "media"
    path.mkdir()
    inventory = ["START.html", "manifest.json", "components-amd64.json", "components-arm64.json"]
    for cpu in vm.CPU:
        inventory.extend(vm.filenames(cpu, vm.EDITION))
    for name in inventory:
        (path / name).write_bytes(name.encode())
    listing = vm.sums({name: digest(name.encode()) for name in sorted(inventory)})
    (path / "SHA256SUMS").write_bytes(listing)
    return path, digest(listing)


@pytest.mark.parametrize("cpu", vm.CPU)
@pytest.mark.parametrize("editions", [vm.EDITION, ("standard",), ("google",)])
@pytest.mark.parametrize("full", [True, False])
def test_serial_transport_contains_only_selected_pyz_and_test_script(media, cpu, editions, full):
    path, pin = media
    script = vm.trial_bytes(cpu, editions, full)
    subprocess.run(["bash", "-n"], input=script, check=True)
    pins = vm.input_pins(path, pin, cpu, editions, script)
    target = path.parent / "trial"
    vm.stage(target, path, pins, script)
    with tarfile.open(target / "input.tar") as bundle:
        expected = ["media54/" + k for k in vm.filenames(cpu, editions)]
        assert bundle.getnames() == [*expected, "fast_update_trial", "SHA256SUMS"]
        assert bundle.extractfile("SHA256SUMS").read() == vm.sums(pins)
        for key, value in pins.items():
            assert digest(bundle.extractfile(key).read()) == value
    assert not any("R10.49.46" in name for name in pins)
    with pytest.raises(FileExistsError):
        vm.stage(target, path, pins, script)
    with pytest.raises(ValueError):
        vm.stage(path / "within-media", path, pins, script)


@pytest.mark.parametrize("issue", ["pin", "listing", "duplicate", "package", "hardlink", "symlink"])
def test_refuse_ambiguous_or_untrusted_media(media, issue):
    path, pin = media
    listing = path / "SHA256SUMS"
    selected = path / vm.filenames("arm64", vm.EDITION)[0]
    if issue == "pin":
        pin = "0" * 64
    elif issue == "listing":
        listing.write_bytes(listing.read_bytes().replace(b"arm64", b"amd64"))
    elif issue == "duplicate":
        rows = listing.read_bytes().splitlines()
        listing.write_bytes(b"\n".join(rows + [rows[0]]) + b"\n")
        pin = digest(listing.read_bytes())
    elif issue == "package":
        selected.write_bytes(b"other release")
    elif issue == "hardlink":
        os.link(selected, path / "extra.pyz")
    else:
        moved = selected.rename(path / "other.pyz")
        selected.symlink_to(moved)
    with pytest.raises(ValueError):
        vm.input_pins(path, pin, "arm64", vm.EDITION, b"test")


def setup_guest(media, cpu, full, *, bad_status=None):
    path, pin = media
    home = path.parent / "guest"
    home.mkdir(mode=0o700)
    editions = ("standard",)
    pins = vm.input_pins(path, pin, cpu, editions, vm.trial_bytes(cpu, editions, full))
    (home / "staged.sha256").write_bytes(vm.sums(pins))
    disk = bytearray(vm.DISK_SIZE)
    disk[:10] = b"1234567890"
    if cpu == "amd64":
        disk[10] = 10
    lines = ['PRETTY_NAME="Ubuntu 24.04 LTS"', "Linux 6.8 " + ("x86_64" if cpu == "amd64" else "aarch64")]
    lines.extend(key + ": OK" for key in pins)
    lines.extend(["v26.15.1", "linux/" + cpu, "OFFLINE local-engine " + cpu, "PREFLIGHT standard"])

    def save(n, key, raw, *, json_status=False):
        if json_status:
            lines.append(raw.decode().rstrip("\n"))
        lines.append(f"{digest(raw)}  {key}")
        offset = n * vm.SLOT
        disk[offset:offset + len(raw)] = raw

    status = dict(ok=True, action="preflight", ready=False, rehearsal_passed=False, release=vm.RELEASE,
                  target="ubuntu-" + cpu, edition="standard", code="needs_grader", message="test only",
                  production_approved=False, external_google_account_tested=False, synthetic=True)
    if bad_status:
        status.update(bad_status)
    save(1, "preflight-standard.json", (json.dumps(status) + "\n").encode(), json_status=True)
    lines.append("COLD OK standard")
    if full:
        lines.append("START standard")
        # The previously verified official station schema is a fixture, never an actual VM run.
        evidence = ROOT / "docs/testing/assets/x86-room54/ubuntu-arm64-field.json"
        previous = json.loads(evidence.read_bytes())["trials"]["standard"]["trial"]
        archive = "Autograde-Server-R10.49.54-standard-ubuntu-arm64.zip"
        status.update(action="rehearse", ready=True, code="passed", scores=[60, 100, 60], previous_best=100,
                      grader_installed=True, rehearsal_passed=True, clean_stops=2, services_started=True, restored=True,
                      archive_sha256=vm.station.release.DELIVERIES[archive])
        save(2, "summary-standard.json", (json.dumps(status) + "\n").encode(), json_status=True)
        save(3, "result-standard/rehearsal.json", json.dumps(previous).encode())
        save(4, "result-standard/RESULT.html", vm.station.render_summary(previous))
        lines.append("CLEAN standard")
    lines.extend(["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"])
    lines.extend(["QEMU emulator version test", "reboot: Power down"] if cpu == "amd64" else ["VZ OK", "STOP"])
    (home / "guest.log").write_bytes("\r\n".join(lines).encode())
    (home / "report.raw").write_bytes(disk)
    return home, pins, cpu, editions, full


@pytest.mark.parametrize("cpu,full", [("amd64", False), ("arm64", False), ("arm64", True)])
def test_preflight_and_rehearsal_have_distinct_scope(media, cpu, full):
    data = vm.collect(*setup_guest(media, cpu, full))
    assert data["tcg"] is (cpu == "amd64")
    assert data["preflights"]["standard"]["ready"] is False
    assert data["rehearsal_passed"] is full
    assert data["production_approved"] is data["external_google_account_tested"] is False
    if full:
        assert data["trials"]["standard"]["trial"]["portal_and_api_history"] == [60, 100, 60]
    else:
        assert not data["trials"]


@pytest.mark.parametrize("changed", [{"ok": 1}, {"release": "R10.49.53"}, {"target": "ubuntu-amd64"},
                                      {"production_approved": True}, {"ready": True}, {"unknown": "private"}])
def test_consistent_but_false_status_is_rejected(media, changed):
    args = setup_guest(media, "arm64", False, bad_status=changed)
    with pytest.raises(ValueError):
        vm.collect(*args)


@pytest.mark.parametrize("before,after", [
    (b"STOP", b"HALT"), (b"OFFLINE", b"ONLINE"), (b"COLD OK", b"COLD FAIL"),
    (b"trial result 0", b"trial result 1"), (b"\n0\r", b"\n1\r"), (b"CLEAN", b"UNFINISHED"),
    (b"test only", b"altered log"), (b"  result-standard/RESULT.html", b"  another.html"),
])
def test_mismatch_or_incomplete_shutdown_is_rejected(media, before, after):
    args = setup_guest(media, "arm64", True)
    log = args[0] / "guest.log"
    assert before in log.read_bytes()
    log.write_bytes(log.read_bytes().replace(before, after))
    with pytest.raises(ValueError):
        vm.collect(*args)


@pytest.mark.parametrize("offset", [0, 11, vm.SLOT, 2 * vm.SLOT, 3 * vm.SLOT, 4 * vm.SLOT, -1])
def test_changed_result_disk_is_rejected(media, offset):
    args = setup_guest(media, "arm64", True)
    disk = args[0] / "report.raw"
    payload = bytearray(disk.read_bytes())
    payload[offset] ^= 0x80
    disk.write_bytes(payload)
    with pytest.raises(ValueError):
        vm.collect(*args)


def test_verification_reads_existing_evidence_without_prepared_guest(media, monkeypatch):
    args = setup_guest(media, "amd64", False)
    home = args[0]
    path, pin = media
    receipt = home / "verified.json"
    receipt.write_text(json.dumps(vm.collect(*args), indent=2, sort_keys=True) + "\n")

    def blocked(*args):
        pytest.fail("Verification must not prepare or start a VM")

    monkeypatch.setattr(vm, "boot_x86", blocked)
    monkeypatch.setattr(vm, "stage", blocked)
    monkeypatch.setattr(vm, "sys", SimpleNamespace(platform="linux", version_info=(3, 12), dont_write_bytecode=True,
                                                  flags=SimpleNamespace(isolated=True, no_site=True)))
    # Simulate the CLI account locally. Path and receipt readers still see the actual platform.
    monkeypatch.setattr(vm, "os", SimpleNamespace(getuid=lambda: 1000, geteuid=lambda: 1000))
    command = ["amd64", str(path.parent / "unprepared"), str(home), "--media", str(path), "--sha256", pin, "--verify",
               "--edition", "standard"]
    original = {p.name: p.read_bytes() for p in home.iterdir()}
    vm.main(command)
    assert {p.name: p.read_bytes() for p in home.iterdir()} == original
    receipt.write_text("{}")
    with pytest.raises(ValueError):
        vm.main(command)
    assert receipt.read_text() == "{}"


def test_restore_failure_never_copies_guest_message_or_accepts_result():
    failure = dict(ok=False, release=vm.RELEASE, edition="standard", target="ubuntu-amd64", ready=False,
                   synthetic=True, production_approved=False, external_google_account_tested=False,
                   rehearsal_passed=False, code="restore", message="private guest details")
    lines = ['PRETTY_NAME="Ubuntu 24.04.5 LTS"', "Linux 6.8 x86_64", json.dumps(failure),
             "[VM] trial result 1", "[VM] complete"]
    with pytest.raises(ValueError, match=r"amd64 · standard .*\[restore\]") as err:
        vm.check_transcript(lines, {}, "amd64", vm.EDITION, True)
    assert "private" not in str(err.value)
    for bad in (dict(ready=True), dict(code="private guest details"), dict(extra="private"),
                dict(synthetic=1), dict(edition="unknown"), dict(target="ubuntu-arm64")):
        lines[2] = json.dumps(dict(failure, **bad))
        assert vm._reported_failure(lines, "amd64", vm.EDITION) is None
        with pytest.raises(ValueError, match="offline guest sequence"):
            vm.check_transcript(lines, {}, "amd64", vm.EDITION, True)
