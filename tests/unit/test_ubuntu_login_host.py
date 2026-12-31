"""Offline regression tests for guest-to-host evidence transfer, without starting VMs."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX storage checks", allow_module_level=True)

from test_login_update_proof import fixture

original = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_ubuntu_login_update as host
    import publish_ubuntu_login as reader
finally:
    sys.path[:] = original

PINS = {"old.zip": "0" * 64, "new.zip": "1" * 64, "update.pyz": "2" * 64}


def transcript(result):
    return [
        "VZ OK", "Linux ag 6.8.0 aarch64", 'PRETTY_NAME="Ubuntu 24.04 LTS"',
        *[f"{key}: OK" for key in PINS], "linux/arm64", "v26.15.1", "AG-START standard",
        "AG-CACHE verified", "AG-REPORT " + sha256(host._raw(result)).hexdigest(),
        "FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "STOP",
    ]


def test_report_disk_and_console_must_agree(tmp_path):
    home, result = tmp_path.resolve(), fixture()
    raw = host._raw(result)
    (home / "guest.log").write_text("\n".join(transcript(result)))
    disk = home / "report.raw"
    with disk.open("xb") as stream:
        stream.write(b"1785000000")
        stream.seek(host.OFFSET)
        stream.write(raw)
        stream.truncate(host.arm.run.DISK_SIZE)
    assert host.recover(home, PINS, "standard") == result
    with pytest.raises(ValueError):
        host.recover(home, PINS, "google")
    with disk.open("r+b") as stream:
        stream.seek(12)
        stream.write(b"!")
    with pytest.raises(ValueError):
        host.recover(home, PINS, "standard")
    with disk.open("r+b") as stream:
        stream.seek(12)
        stream.write(b"\0")
        stream.seek(host.OFFSET)
        stream.write(b'{"passed":true,' + raw[1:])
    with pytest.raises(ValueError):
        host.recover(home, PINS, "standard")


@pytest.mark.parametrize("line", ["VZ OK", "new.zip: OK", "AG-START standard", "AG-CACHE verified",
                                  "linux/arm64", "FINISHED", "0", "[VM] complete", "STOP"])
def test_missing_marker_never_authorizes_release(line):
    result = fixture()
    lines = transcript(result)
    lines.remove(line)
    with pytest.raises(ValueError):
        host.transcript(lines, PINS, result)


@pytest.mark.parametrize("extra", ["HALT", "AG-ERROR class DemoHTTPError", "AG-FAIL line=9 rc=1",
                                   "[VM] trial result 0", "other: OK", "AG-REPORT " + "f" * 64])
def test_conflicting_console_result_or_extra_stage(extra):
    result = fixture()
    lines = transcript(result)
    lines.insert(6, extra)
    with pytest.raises(ValueError):
        host.transcript(lines, PINS, result)


def test_unchanged_receipt_requires_matching_current_media(tmp_path, monkeypatch):
    result = fixture()
    path = tmp_path.resolve() / "trial.json"
    path.write_bytes(host.encode(host.receipt(PINS, result)))
    monkeypatch.setattr(host, "manifest", lambda *_: PINS)
    assert host.verify(tmp_path, "standard", path) == result
    monkeypatch.setattr(host, "manifest", lambda *_: {**PINS, "old.zip": "f" * 64})
    with pytest.raises(ValueError):
        host.verify(tmp_path, "standard", path)


def test_only_explicit_editions_with_recognized_originals(tmp_path):
    media = tmp_path.resolve()
    with pytest.raises(ValueError):
        host.manifest(media, "../test")
    folder = media / ("Autograde-Portal-Python-" + host.COMMITS[1][:12])
    folder.mkdir()
    wrong = folder / "Autograde-Portal-standard.zip"
    wrong.write_bytes(b"not an original operator ZIP")
    with pytest.raises(ValueError):
        host.manifest(media, "standard")
    (folder / "Autograde-Portal-google.zip").symlink_to(wrong)
    with pytest.raises(ValueError):
        host.manifest(media, "google")


def test_result_requires_independent_boot_and_no_overwrite(tmp_path, monkeypatch):
    parent = tmp_path.resolve()
    dst = parent / "result.html"
    a, b = fixture(), fixture("google")

    def check(media, edition, path):
        assert media == parent and path == parent / edition
        return {"standard": a, "google": b}[edition]

    monkeypatch.setattr(reader, "verify", check)
    args = (parent, parent / "standard", parent / "google", dst)
    with pytest.raises(ValueError):
        reader.publish(*args, read_only=False)
    assert not dst.exists()
    b["guest"]["boot_id"] = "a0034512-91d2-49f0-aace-220000000000"
    pin = reader.publish(*args, read_only=False)
    assert reader.publish(*args, read_only=True) == pin
    assert sha256(dst.read_bytes()).hexdigest() == pin
    with pytest.raises(ValueError):
        reader.publish(*args, read_only=False)
    dst.write_bytes(b"do not replace")
    with pytest.raises(ValueError):
        reader.publish(*args, read_only=True)
    assert dst.read_bytes() == b"do not replace"


@pytest.mark.parametrize("state", ["ok", "repeat", "failed", "replaced"])
def test_sequential_editions_share_one_blank_base_but_not_a_guest(tmp_path, monkeypatch, state):
    parent = tmp_path.resolve()
    node = parent / "node.tgz"
    node.write_bytes(b"input")
    run = parent / "trial"
    sequence = []
    monkeypatch.setattr(host.sys, "platform", "darwin")
    monkeypatch.setattr(host.os, "uname", lambda: type("Host", (), {"machine": "arm64"})())
    monkeypatch.setattr(host, "manifest", lambda media, edition: {edition: "pinned"})
    monkeypatch.setattr(host.plan, "_command", lambda *a: sequence.append("prepare"))
    monkeypatch.setattr(host.plan, "inventory", lambda path: ({}, 10))
    monkeypatch.setattr(host, "release_disks", lambda *_: sequence.append("retire") or 7)
    from scripts.maintenance import verified_builds
    monkeypatch.setattr(verified_builds, "idle", lambda _: None)

    def exercise(base, media, edition, pins, out, inventory):
        sequence.append(edition)
        assert pins == {edition: "pinned"} and out.name == edition
        if state == "failed":
            raise ValueError("halt")
        result = {"guest": {"boot_id": "same" if state == "repeat" else edition}}
        (out / "update.json").write_bytes(host.encode(host.receipt(pins, result)))
        if edition == "google" and state == "replaced":
            (run / "standard/update.json").write_bytes(b"changed between trials")
        return result, 3

    monkeypatch.setattr(host, "exercise", exercise)
    args = (parent / "media", "both", node, run)
    if state == "ok":
        assert list(host.run(*args)) == ["standard", "google"]
        assert sequence == ["prepare", "standard", "google", "retire"]
        assert not list(run.glob("work-*"))
    else:
        with pytest.raises(ValueError):
            host.run(*args)
        assert sequence == (["prepare", "standard"] if state == "failed" else ["prepare", "standard", "google"])
        assert list(run.glob("work-*")) and not (run / "summary.json").exists()
