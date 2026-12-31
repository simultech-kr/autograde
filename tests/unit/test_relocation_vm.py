"""Relocation protocol and cleanup with synthetic disks only. No VM, subprocess or delivery files."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("The Ubuntu VM host uses POSIX directory descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import relocation_vm as vm
finally:
    sys.path[:] = original


# Trailing NULs are part of an archive. Removing them silently breaks the handoff.
BLOB = b"\x1f\x8bsynthetic backup and comparison copy\x00\x00"
BOOTS = {"source": "12345678-1234-4234-8234-123456789abc",
         "target": "12345678-1234-4234-8234-123456789def"}


def _write(path, offset, raw):
    with path.open("r+b") as stream:
        stream.seek(offset)
        stream.write(raw)


def _snapshot(folder):
    return {p.name: (p.lstat().st_ino, p.lstat().st_mtime_ns, sha256(p.read_bytes()).digest())
            for p in folder.iterdir()}


@pytest.fixture
def pair(tmp_path, monkeypatch):
    root = tmp_path.resolve(strict=True)
    base, originals, code = (root / name for name in ("base", "originals", "code"))
    for folder in (base, originals, code):
        folder.mkdir(mode=0o700)
    kit = originals / "checker.pyz"
    kit.write_bytes(b"test dependencies")
    installers = {}
    for edition in ("standard", "google"):
        archive = originals / f"Autograde-Portal-{edition}.zip"
        archive.write_bytes(edition.encode())
        installers[edition, 2] = sha256(archive.read_bytes()).hexdigest()
    scripts = tuple(code / entry.name for entry in vm.CODES)
    for entry in scripts:
        entry.write_text("# synthetic " + entry.name)
    monkeypatch.setattr(vm, "KIT_PIN", sha256(kit.read_bytes()).hexdigest())
    monkeypatch.setattr(vm, "INSTALLERS", installers)
    monkeypatch.setattr(vm, "CODES", scripts)
    # Preserve the real offsets and shrink the unused tail in these disposable fixtures.
    monkeypatch.setattr(vm, "DISK_SIZE", vm.TRANSFER + 4096)
    idle = []
    monkeypatch.setattr(vm.verified_builds, "wait_idle", idle.append)
    run = SimpleNamespace(source=root / "first", target=root / "second", edition="standard", kit=kit,
                          media=originals, scripts=scripts, transforms={}, idle=idle, boots=[])

    def simulate(work, home, *, report_size, on_staged):
        phase = "source" if home == run.source else "target"
        assert home in (run.source, run.target) and work == base and report_size == vm.DISK_SIZE
        run.boots.append(phase)
        for name in vm.arm.run.ASSETS:
            (home / name).write_bytes((phase + " " + name).encode())
        disk = home / "report.raw"
        with disk.open("xb") as stream:
            stream.write(b"1798484700")
            stream.truncate(report_size)
        on_staged()
        with tarfile.open(home / "input.tar", "r:") as archive:
            members = archive.getmembers()
            assert all(item.isfile() and item.mode == 0o600 for item in members)
            contents = {item.name: archive.extractfile(item).read() for item in members}
            expected = {"server.zip", "checker.pyz", "fast_update_trial", "SHA256SUMS", *(s.name for s in scripts)}
            if phase == "target":
                expected.add("transfer.tar.gz")
                assert contents["transfer.tar.gz"] == BLOB
            assert len(members) == len(contents) and contents.keys() == expected
            listing = contents.pop("SHA256SUMS")
            assert listing == b"".join(f"{sha256(data).hexdigest()}  {name}\n".encode()
                                       for name, data in contents.items())
            assert contents["server.zip"] == run.edition.encode()
            assert f"relocation_guest.py {phase} {run.edition}\n".encode() in contents["fast_update_trial"]
        result = dict(phase=phase, edition=run.edition, boot_id=BOOTS[phase], passed=True,
                      synthetic=True, production_approved=False, transfer_bytes=len(BLOB),
                      transfer_sha256=sha256(BLOB).hexdigest())
        result.update(run.transforms.get(phase, {}))
        raw = json.dumps(result).encode()
        _write(disk, vm.REPORT, len(raw).to_bytes(4, "big") + raw)
        if phase == "source":
            _write(disk, vm.TRANSFER, BLOB)
        log = ["Linux 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04.5 LTS"',
               *(f"{name}: OK" for name in contents), "linux/arm64", "v26.15.1",
               f"AG-START {phase} {run.edition}", "AG-REPORT " + sha256(raw).hexdigest(),
               "FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"]
        (home / "guest.log").write_text("\r\n".join(log) + "\r\n")

    monkeypatch.setattr(vm.arm.run, "boot_arm", simulate)
    run.start = lambda: vm.boot(base, run.source, originals, kit, run.edition)
    run.finish = lambda: vm.boot(base, run.target, originals, kit, run.edition, source=run.source)
    return run


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_two_clones_transfer_only_the_checked_payload_and_retire_private_disks(pair, edition):
    pair.edition = edition
    originals = _snapshot(pair.media)
    source = pair.start()
    first = _snapshot(pair.source)
    target = pair.finish()
    assert source == vm.recover(pair.source) and target == vm.recover(pair.target)
    assert first == _snapshot(pair.source)
    assert source["boot_id"] != target["boot_id"]
    assert source["transfer_sha256"] == target["transfer_sha256"] == sha256(BLOB).hexdigest()
    assert pair.boots == ["source", "target"] and pair.idle == []
    for folder in (pair.target, pair.source):
        (folder / "unrelated").write_bytes(b"retain")
        disposable = {*vm.arm.run.ASSETS, "report.raw", "input.tar"}
        size = sum((folder / n).stat().st_size for n in disposable)
        assert vm.cleanup(folder) == size
        assert {p.name for p in folder.iterdir()} == {"guest.log", "staged.sha256", "staged.json", "unrelated"}
        assert (folder / "unrelated").read_bytes() == b"retain"
        assert all(BLOB not in p.read_bytes() for p in folder.iterdir())
    assert pair.idle == [pair.target, pair.source]
    assert _snapshot(pair.media) == originals


@pytest.mark.parametrize("line,message", [
    ("AG-ERROR DemoHTTPError\nAG-TRACE institution_capacity.py 123 _login", "학생 로그인"),
    ("AG-FAIL line=15 rc=1", "guest.log"),
    ("AG-INSPECTION stopped", "guest.log"),
])
def test_failed_guest_is_identified_before_decoding_an_empty_disk(pair, line, message):
    pair.start()
    with (pair.source / "guest.log").open("a") as log:
        log.write(line + "\n")
    _write(pair.source / "report.raw", vm.REPORT, b"\0" * 4)
    with pytest.raises(ValueError, match=message):
        vm.recover(pair.source)
    assert (pair.source / "root.img").exists()


@pytest.mark.parametrize("problem", ["kit", "installer", "wrong_edition", "source_payload", "guest_script"])
def test_reject_changed_inputs_before_booting_the_destination(pair, problem):
    pair.start()
    if problem == "kit":
        pair.kit.write_bytes(b"changed")
    elif problem == "installer":
        (pair.media / "Autograde-Portal-standard.zip").write_bytes(b"google")
    elif problem == "wrong_edition":
        pair.edition = "google"
    elif problem == "source_payload":
        _write(pair.source / "report.raw", vm.TRANSFER + 3, b"!")
    else:
        pair.scripts[0].write_text("changed")
    before = _snapshot(pair.source)
    with pytest.raises(ValueError):
        pair.finish()
    assert pair.boots == ["source"] and _snapshot(pair.source) == before


@pytest.mark.parametrize("change", [
    {"boot_id": BOOTS["source"]}, {"boot_id": "invalid"}, {"edition": "google"},
    {"transfer_bytes": len(BLOB) + 1}, {"transfer_sha256": "a" * 64},
    {"transfer_bytes": True}, {"transfer_bytes": 0}, {"transfer_bytes": 4097},
    {"passed": 1}, {"synthetic": False}, {"production_approved": True},
])
def test_target_must_match_source_and_report_an_independent_success(pair, change):
    pair.start()
    pair.transforms["target"] = change
    with pytest.raises(ValueError):
        pair.finish()
    assert pair.boots == ["source", "target"]
    assert all((p / "root.img").exists() for p in (pair.source, pair.target))
    assert not pair.idle


@pytest.mark.parametrize("problem", [
    "incomplete", "guest_error", "checksum", "duplicate", "shutdown", "containers", "manifest", "stamps",
    "clock", "size", "padding", "trailing", "transfer", "truncated", "link", "alias", "busy", "replaced",
])
def test_cleanup_preserves_interrupted_unverified_or_active_scratch(pair, problem, monkeypatch):
    pair.start()
    home = pair.source
    disk = home / "report.raw"
    log = home / "guest.log"
    replacements = {
        "incomplete": ("FINISHED", "interrupted"), "guest_error": ("trial result 0", "trial result 1"),
        "checksum": ("AG-REPORT ", "AG-REPORT 0"), "duplicate": ("FINISHED", "FINISHED\nFINISHED"),
        "shutdown": ("STOP", "HALT"), "containers": ("0\n[VM] complete", "1\n[VM] complete"),
    }
    if problem in replacements:
        log.write_text(log.read_text().replace(*replacements[problem]))
    elif problem == "manifest":
        (home / "staged.sha256").write_bytes(b"forged")
    elif problem == "stamps":
        (home / "staged.json").write_bytes(b"{}")
    elif problem == "clock":
        _write(disk, 1, b"?")
    elif problem == "size":
        _write(disk, vm.REPORT, (65533).to_bytes(4, "big"))
    elif problem == "padding":
        _write(disk, vm.REPORT - 1, b"!")
    elif problem == "trailing":
        _write(disk, vm.TRANSFER + len(BLOB), b"!")
    elif problem == "transfer":
        _write(disk, vm.TRANSFER, b"?")
    elif problem == "truncated":
        with disk.open("r+b") as stream:
            stream.truncate(vm.DISK_SIZE - 1)
    elif problem == "link":
        (home / "other").hardlink_to(disk)
    elif problem == "alias":
        disk.rename(home / "original")
        disk.symlink_to(home / "original")
    elif problem == "busy":
        def held(path):
            raise vm.verified_builds.StillOpen("in use")
        monkeypatch.setattr(vm.verified_builds, "wait_idle", held)
    elif problem == "replaced":
        def replace(path):
            disk.rename(home / "original")
            disk.write_bytes((home / "original").read_bytes())
        monkeypatch.setattr(vm.verified_builds, "wait_idle", replace)
    before = _snapshot(home)
    with pytest.raises((ValueError, OSError)):
        vm.cleanup(home)
    if problem == "replaced":
        assert (home / "original").stat().st_ino == before["report.raw"][0]
        assert (home / "report.raw").read_bytes() == (home / "original").read_bytes()
        assert (home / "input.tar").is_file() and (home / "root.img").is_file()
    else:
        assert before == _snapshot(home)


@pytest.mark.parametrize("size", [0, False, 1 << 20, 31 << 20, 33 << 20, 33554432.0])
def test_arbitrary_virtual_disk_sizes_refused_before_access(tmp_path, size, monkeypatch):
    monkeypatch.setattr(vm.arm.run.x86_host, "private", lambda *_: pytest.fail("unexpected staging"))
    with pytest.raises(ValueError):
        vm.arm.run.boot_arm(tmp_path / "base", tmp_path / "guest", report_size=size)
