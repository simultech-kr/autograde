"""Synthetic x86-64 update reports. No hypervisor, installation or Docker daemon is required."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest

if os.name != "posix":
    pytest.skip("The Ubuntu rehearsal host uses POSIX storage checks", allow_module_level=True)

from test_ubuntu_seat_update import report as arm_report

original = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_seat_x86 as host
    import seat_x86_inputs as stage
finally:
    sys.path[:] = original


PINS = {"old.zip": "1" * 64, "new.zip": "2" * 64, "checker.pyz": "3" * 64}


def report(edition="standard"):
    row = arm_report(edition)
    row["image"] = stage.image("amd64")
    row["guest"].update(node="v24.18.0", architecture="x86_64",
                        checker_sha256=stage.build_retry_field.PINS["amd64"])
    if edition == "google":
        row["guest"]["boot_id"] = "ac350000-1234-4234-a345-012345678902"
    return row


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_requires_the_right_cpu_and_edition_without_mutating_guest_report(edition, other):
    row = report(edition)
    before = deepcopy(row)
    host.validate(row, edition)
    assert row == before
    with pytest.raises(ValueError):
        host.validate(row, other)
    with pytest.raises(ValueError):
        host.validate(arm_report(edition), edition)
    trial = host.spec(edition)["ag-trial"]
    assert f"python3.12 -ISB seat_update_guest.py {edition}\n".encode() in trial
    assert b"@EDITION@" not in trial and b"sha256sum --strict -c SHA256SUMS" in trial


@pytest.mark.parametrize("path,wrong", [
    (("image",), stage.image("arm64")), (("guest", "architecture"), "aarch64"),
    (("guest", "checker_sha256"), host.seat.CHECKER), (("guest", "node"), "v26.15.1"),
    (("guest", "network_interfaces"), ["lo", "eth0"]), (("guest", "containers_remaining"), False),
    (("guest", "student_key"), "private"), (("current", 0), 100), (("previous_best", 1), 60.0),
    (("previous_student_cookies_rejected",), 1), (("final_backup_receipts",), 2),
    (("rollback", "stale_backup_rejected"), False), (("routes", 3, "https", "api"), False),
    (("interruption", "recovered"), "no-pending-upgrade"), (("interruption", "same_runtime"), False),
    (("interruption", "submission_receipts"), 4.0), (("scratch_removed",), False),
])
def test_amd64_requires_full_same_class_checks(path, wrong):
    row = node = report()
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = wrong
    with pytest.raises(ValueError):
        host.validate(row, "standard")


def console(raw):
    lines = ["QEMU emulator version 8", "Linux 6.8.0-generic x86_64", 'PRETTY_NAME="Ubuntu 24.04 LTS"',
             "linux/amd64", "v24.18.0", *(f"{name}: OK" for name in PINS), "AG-START standard",
             "AG-CACHE verified", "AG-REPORT " + sha256(raw).hexdigest(), "FINISHED", "[VM] trial result 0",
             "0", "[VM] complete", "[VM] stopping engine", "[ 123.45] reboot: Power down"]
    return ("\n".join(lines) + "\n").encode()


@pytest.fixture
def guest(tmp_path):
    """Only the report occupies space in the sparse, four MiB test disk."""
    folder = tmp_path.resolve()
    raw = host.canonical(report())
    (folder / "guest.log").write_bytes(console(raw))
    with (folder / "report.raw").open("xb") as stream:
        stream.write(b"1798302231\n")
        stream.seek(1 << 20)
        stream.write(raw)
        stream.truncate(4 << 20)
    return folder


def test_console_and_disk_agree(guest):
    row, digest = host.collect(guest, "standard", PINS)
    assert row == report()
    assert digest == sha256((guest / "guest.log").read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        host.collect(guest, "google", PINS)


def test_guest_point_release_and_emulator_package_label(guest):
    path = guest / "guest.log"
    log = path.read_bytes().replace(b"version 8", b"version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20)")
    path.write_bytes(log.replace(b'24.04 LTS"', b'24.04.5 LTS"\nNAME="Ubuntu"').replace(b"\n", b"\r\n"))
    assert host.collect(guest, "standard", PINS)[0] == report()


@pytest.mark.parametrize("extra", [
    b"QEMU emulator version 8", b"QEMU emulator version 9",
    b"Linux 6.8.0-generic x86_64", b"Linux 6.8.0-generic aarch64", b"  Linux 6.8.0-generic aarch64",
    b'PRETTY_NAME="Ubuntu 24.04 LTS"', b'PRETTY_NAME="Ubuntu 22.04 LTS"', b'NAME="Debian"',
    b"linux/arm64", b"linux/amd64",
])
def test_reject_duplicate_or_conflicting_boot_metadata(guest, extra):
    path = guest / "guest.log"
    path.write_bytes(path.read_bytes().replace(b"linux/amd64", extra + b"\nlinux/amd64"))
    with pytest.raises(ValueError):
        host.collect(guest, "standard", PINS)


@pytest.mark.parametrize("old,new", [
    (b"QEMU emulator version", b"unexpected emulator"), (b"x86_64", b"aarch64"),
    (b"Ubuntu 24.04", b"Ubuntu 22.04"), (b"linux/amd64", b"linux/arm64"),
    (b"Ubuntu 24.04", b"Ubuntu 24.040"),
    (b"v24.18.0", b"v24.18.0\nv26.15.1"), (b"new.zip: OK", b"unlisted.zip: OK"),
    (b"AG-START standard", b"AG-START google"), (b"AG-CACHE verified", b""),
    (b"AG-REPORT ", b"AG-REPORT 0"), (b"FINISHED", b"AG-ERROR RuntimeError\nFINISHED"),
    (b"FINISHED", b"AG-TRACE failed\nFINISHED"), (b"FINISHED", b"HALT\nFINISHED"),
    (b"FINISHED", b"extra: OK\nFINISHED"), (b"[VM] trial result 0", b"[VM] trial result 1"),
    (b"\n0\n[VM] complete", b"\n1\n[VM] complete"), (b"[VM] stopping engine", b""),
    (b"reboot: Power down", b"reboot: Restarting system"),
])
def test_partial_or_inconsistent_boot_cannot_pass(guest, old, new):
    path = guest / "guest.log"
    raw = path.read_bytes()
    assert raw.count(old) == 1
    path.write_bytes(raw.replace(old, new))
    with pytest.raises(ValueError):
        host.collect(guest, "standard", PINS)


@pytest.mark.parametrize("offset", [0, 10, 11, (1 << 20) - 1, (4 << 20) - 1])
def test_disk_header_including_newline_and_padding_are_strict(guest, offset):
    with (guest / "report.raw").open("r+b") as stream:
        stream.seek(offset)
        stream.write(b"X")
    with pytest.raises(ValueError):
        host.collect(guest, "standard", PINS)


@pytest.mark.parametrize("change", ["recovery", "duplicate", "noncanonical"])
def test_matching_checksum_cannot_cover_missing_recovery_or_ambiguous_json(guest, change):
    raw = host.canonical(report())
    if change == "recovery":
        raw = raw.replace(b'"after_source_move":true', b'"after_source_move":false')
    elif change == "duplicate":
        raw = b'{"passed":true,' + raw[1:]
    else:
        raw += b"\n"
    (guest / "guest.log").write_bytes(console(raw))
    with (guest / "report.raw").open("r+b") as stream:
        stream.seek(1 << 20)
        stream.write(raw)
    with pytest.raises(ValueError):
        host.collect(guest, "standard", PINS)


@pytest.fixture
def distribution(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    paths = {}
    for i, label in enumerate(("old.zip", "new.zip"), 1):
        release = root / f"Autograde-Portal-Review-{stage.COMMITS[i][:12]}"
        paths[label] = release / "candidate/portal/Autograde-Portal-standard.zip"
    paths["update.pyz"] = root / f"Autograde-Portal-Update-{stage.COMMITS[2][:12]}" / stage.seat.kit.NAME
    field = root / f"Autograde-Ubuntu-Check-{stage.build_retry_field.RELEASE}"
    paths["checker.pyz"] = field / "Autograde-Check-ubuntu-amd64.pyz"
    for name, path in paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    pins = {key: sha256(key.encode()).hexdigest() for key in paths}
    monkeypatch.setattr(stage, "INSTALLERS", {("standard", 1): pins["old.zip"], ("standard", 2): pins["new.zip"]})
    monkeypatch.setattr(stage.seat.kit, "PIN", pins["update.pyz"])
    monkeypatch.setattr(stage, "CHECKER", pins["checker.pyz"])
    return root, paths


def test_exact_tar_inventory_and_shared_exercise(distribution):
    folder, _ = distribution
    pins = stage.inputs(folder, "standard")
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        assert stage.inputs(folder, "standard", tar) == pins
    stream.seek(0)
    with tarfile.open(fileobj=stream, mode="r") as tar:
        assert tar.getnames() == [*pins, "SHA256SUMS"]
        assert all(row.isfile() and row.mode == 0o600 for row in tar)
        files = {name: tar.extractfile(name).read() for name in tar.getnames()}
    assert files.pop("SHA256SUMS") == stage.seat.vm.arm.run.sums(pins)
    assert {k: sha256(v).hexdigest() for k, v in files.items()} == pins
    code = files["seat_update_guest.py"]
    assert b'assert arch == "amd64"' in code and b'tools["field_cache"].extract' in code
    assert b'"arm64"' not in code and b"stream.read(1) == b\"\\n\"" in code
    assert files["seat_lesson.py"] == stage.seat.lesson().replace(host.seat.IMAGE.encode(), host.IMAGE.encode())


def test_guest_generation_refuses_an_unreviewed_trial_script(monkeypatch):
    source = (stage.HERE / "seat_update_guest.py").read_bytes()
    monkeypatch.setattr(stage, "_read", lambda *_: source + b"\n")
    with pytest.raises(ValueError):
        stage.guest()


@pytest.mark.parametrize("edition", ["both", "../standard", "google/..", None])
def test_unknown_edition_blocked_before_staging(edition, tmp_path):
    with pytest.raises(ValueError):
        stage.inputs(tmp_path, edition)
    with pytest.raises(ValueError):
        host.spec(edition)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("key", ["old.zip", "new.zip", "update.pyz", "checker.pyz"])
def test_changed_or_aliased_distribution_cannot_be_staged(distribution, key):
    folder, paths = distribution
    path = paths[key]
    original = path.rename(folder / "original")
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError):
        stage.inputs(folder, "standard")
    path.unlink()
    path.symlink_to(original)
    with pytest.raises(ValueError):
        stage.inputs(folder, "standard")


@pytest.fixture
def pair(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media, output, work, node = [root / n for n in ("media", "output", "work", "node")]
    for path in (media, output, work):
        path.mkdir(mode=0o700)
    node.write_bytes(b"placeholder")
    monkeypatch.setattr(host, "inputs", lambda *_: PINS)

    def no_boot(*args, **kwargs):
        pytest.fail("No VM, builder or cleanup should be invoked")

    monkeypatch.setattr(host.runner, "check_runtime", no_boot)
    monkeypatch.setattr(host.runner.profile.engine, "system", no_boot)
    monkeypatch.setattr(host.stable_run, "attempt", no_boot)
    for edition in ("standard", "google"):
        folder = output / edition
        folder.mkdir()
        proof = host.receipt(edition, PINS, host.spec(edition), report(edition), "b" * 64, 220 << 20)
        (folder / "verified.json").write_bytes(host.encode(proof))
        (folder / "summary.json").write_bytes(host.encode(dict(proof, scratch_removed=True)))
    return media, output, work, node


def snapshot(output):
    return [(p, p.lstat().st_ino, p.read_bytes() if p.is_file() else None) for p in sorted(output.rglob("*"))]


def test_verified_pair_reused_in_both_modes(pair):
    before = snapshot(pair[1])
    host.pair(*pair)
    host.pair(*pair[:2], verify=True)
    assert snapshot(pair[1]) == before


@pytest.mark.parametrize("change", [
    "unrelated", "work-in-progress", "busy", "partial", "boot-reused", "alias", "wrong-checker",
    "transcript", "digest", "size", "physical", "approval", "type",
])
def test_damaged_or_unknown_output_preserved(pair, change):
    _, root, _, _ = pair
    folder = root / "standard"
    path = folder / "verified.json"
    proof = json.loads(path.read_bytes())
    if change == "unrelated":
        (root / "notes").write_bytes(b"keep")
    elif change == "work-in-progress":
        (folder / "work-in-progress").mkdir()
    elif change == "partial":
        path.unlink()
    elif change == "alias":
        outside = path.rename(folder.parent.parent / "outside")
        path.symlink_to(outside)
    else:
        if change == "boot-reused":
            payload = proof["guest_result"]
            payload["guest"]["boot_id"] = report("google")["guest"]["boot_id"]
            proof["report_sha256"] = sha256(host.canonical(payload)).hexdigest()
        elif change == "wrong-checker":
            proof["inputs"]["checker.pyz"] = "a" * 64
        elif change == "transcript":
            proof["transcript_sha256"] = "!" * 64
        elif change == "digest":
            proof["report_sha256"] = "a" * 64
        elif change == "size":
            proof["temporary_file_bytes"] = 220.0 * (1 << 20)
        elif change == "physical":
            proof["physical_server"] = True
        elif change == "approval":
            proof["production_approved"] = True
        elif change == "type":
            proof["passed"] = 1
        path.write_bytes(host.encode(proof))
        (folder / "summary.json").write_bytes(host.encode(dict(proof, scratch_removed=change != "busy")))
    before = snapshot(root)
    with pytest.raises(ValueError):
        host.pair(*pair)
    assert snapshot(root) == before
