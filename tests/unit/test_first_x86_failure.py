"""Small in-memory stand-ins for the AMD64 failure archive. No guest or release media."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from types import SimpleNamespace
import zlib

import pytest

if os.name != "posix":
    pytest.skip("The rehearsal host uses POSIX metadata", allow_module_level=True)

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import first_x86_failure as codec
    import first_x86_payload as x86
finally:
    sys.path[:] = old


def tar(payload):
    result = BytesIO()
    with tarfile.open(fileobj=result, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, body in payload.items():
            entry = tarfile.TarInfo(name)
            entry.mode, entry.size = 0o600, len(body)
            archive.addfile(entry, BytesIO(body))
    return result.getvalue()


def digest(value):
    return sha256(value).hexdigest()


def seal(data):
    return codec.VERSION + sha256(data).digest() + data


@pytest.fixture
def trial(tmp_path, monkeypatch):
    small = {name: name.encode() for name in codec.MACHINE}
    files = {name: name.encode() for name in codec.ORDER[1:]}
    media = {name: files[name] for name in codec.PINS}
    monkeypatch.setattr(codec, "PINS", {name: digest(data) for name, data in media.items()})
    monkeypatch.setattr(codec, "PROFILE", SimpleNamespace(installer=digest(files[codec.installer.NAME])))
    monkeypatch.setattr(codec, "DISK", 4096)
    monkeypatch.setattr(codec, "_media", lambda _: media)
    monkeypatch.setattr(x86, "materials", lambda *_: files.copy())
    monkeypatch.setattr(x86, "machine", lambda: small.copy())
    node = tmp_path.resolve() / "node.tgz"
    blob = b"Node fixture"
    node.write_bytes(blob)
    monkeypatch.setattr(codec, "NODE_SIZE", len(blob))
    monkeypatch.setattr(codec, "NODE_PIN", digest(blob))
    source = node.parent / "work-0123456789abcdef" / "source"
    for folder in (source.parent, source, source / "seed"):
        folder.mkdir(mode=0o700)
    # Both scripts are allowed to differ. These are data, never programs to run.
    controller = b'raise RuntimeError("controller should never execute")'
    payload = {"controller.py": controller, **files, "boot_candidate.py": b"invalid Python for old boot"}
    seal = (codec.MARK + digest(controller).encode() + b"\n").ljust(codec.DISK, b"\0")
    log = (b"[TCG] disk prepared\n[field] program-" + digest(controller).encode()
           + b"\r\n[boot] installing\r\n[  42.000000] reboot: Power down\r\n")
    contents = {**small, "node.tgz": blob, "report.raw": seal, "seed/report.raw": seal,
                "input.tar": tar(payload), "guest.log": log}
    for name, body in contents.items():
        (source / name).write_bytes(body)
        (source / name).chmod(0o600)
    return (source, media, node), contents, payload


def test_lossless_restore_ignores_current_qa_driver_changes(trial, monkeypatch):
    args, contents, _ = trial
    raw = codec.encode(*args)
    assert raw == codec.encode(*args) and len(raw) < 256 << 10
    monkeypatch.setattr(x86, "machine", None)
    monkeypatch.setattr(x86, "materials", None)
    monkeypatch.setattr(codec.installer, "build", None)
    assert codec.read_restore(raw, *args[1:]) == contents
    for name, data in contents.items():
        assert (args[0] / name).read_bytes() == data


@pytest.mark.parametrize("name", sorted(codec.PATHS))
def test_altered_source_is_never_retired(trial, name):
    args, contents, _ = trial
    path = args[0] / name
    path.write_bytes(contents[name][:-1] + b"X")
    with pytest.raises(ValueError):
        codec.encode(*args)


@pytest.mark.parametrize("name", ["../replacement", "backup.tar.gz", "data", "seed/closure", "transfer.tar.gz"])
def test_unexpected_data_stays_untouched(trial, name):
    args, _, _ = trial
    extra = args[0] / name
    extra.write_bytes(b"preserve")
    with pytest.raises(ValueError):
        codec.encode(*args)
    assert extra.read_bytes() == b"preserve"


@pytest.mark.parametrize("kind", ["hard", "symlink", "folder", "permission"])
def test_aliases_and_non_private_locations_are_rejected(trial, kind):
    args, _, _ = trial
    path = args[0] / "seed/report.raw"
    if kind == "hard":
        os.link(path, args[2].with_name("external"))
    elif kind == "symlink":
        path.unlink()
        path.symlink_to(args[0] / "report.raw")
    elif kind == "folder":
        outside = args[2].with_name("outside")
        path.parent.rename(outside)
        path.parent.symlink_to(outside)
    else:
        path.chmod(0o644)
    with pytest.raises(ValueError):
        codec.encode(*args)


@pytest.mark.parametrize("extra", ["transfer.tar.gz", "../../outside", "source.json", "data/state.sqlite3"])
def test_tar_member_cannot_be_extracted_or_smuggled(trial, extra):
    args, _, payload = trial
    (args[0] / "input.tar").write_bytes(tar({**payload, extra: b"preserve"}))
    with pytest.raises(ValueError):
        codec.encode(*args)
    assert not args[2].with_name("outside").exists()


def test_changed_embedded_installer_fails_even_with_new_packet_digest_and_matching_tar_hash(trial):
    args, _, payload = trial
    raw = codec.encode(*args)
    data = json.loads(zlib.decompress(raw[len(codec.VERSION) + 32:]))
    payload[codec.installer.NAME] = b"other installer"
    data["embedded"][codec.installer.NAME] = b64encode(payload[codec.installer.NAME]).decode()
    data["files"]["input.tar"] = digest(tar(payload))
    with pytest.raises(ValueError):
        codec.read_restore(seal(zlib.compress(codec._encode(data))), *args[1:])


def test_node_identity_matches_the_approved_runtime_pin(monkeypatch):
    assert (codec.NODE_PIN, codec.NODE_SIZE) == (x86.runtime.NODE_PIN, x86.runtime.NODE_SIZE)


def test_both_disks_must_be_empty_after_the_controller_seal(trial):
    args, contents, _ = trial
    for name in ("report.raw", "seed/report.raw"):
        (args[0] / name).write_bytes(contents[name][:-1] + b"t")
    with pytest.raises(ValueError):
        codec.encode(*args)


@pytest.mark.parametrize("event", [b"[boot] sealed", b"[boot] checked-source", b"[boot] pending",
                                   b"[report] source", b"[recovery] reserve", b"[boot] proof-"])
def test_even_an_empty_report_cannot_override_a_nonfailure_log(trial, event):
    args, contents, _ = trial
    (args[0] / "guest.log").write_bytes(contents["guest.log"].replace(b"installing", b"installing\n" + event))
    with pytest.raises(ValueError):
        codec.encode(*args)


@pytest.mark.parametrize("name", [*codec.PINS, "node.tgz"])
def test_restore_checks_current_media_before_returning_any_bytes(trial, name):
    args, _, _ = trial
    raw = codec.encode(*args)
    if name == "node.tgz":
        args[2].write_bytes(b"Node revised")
    else:
        args[1][name] += b"!"
    with pytest.raises(ValueError):
        codec.read_restore(raw, *args[1:])


@pytest.mark.parametrize("mutation", ["trailing", "chained", "bomb", "checksum", "truncated", "oversized",
                                      "extra", "digest", "private"])
def test_invalid_or_oversize_packet_cannot_supply_data(trial, mutation):
    args, _, _ = trial
    raw = codec.encode(*args)
    body = raw[len(codec.VERSION) + 32:]
    if mutation == "trailing":
        raw = seal(body + b"x")
    elif mutation == "chained":
        raw = seal(body * 2)
    elif mutation == "bomb":
        raw = seal(zlib.compress(b"Y" * (codec.EXPANDED + 1)))
    elif mutation == "checksum":
        raw = raw[:-1] + bytes((raw[-1] ^ 1,))
    elif mutation == "truncated":
        raw = seal(body[:-1])
    elif mutation == "oversized":
        raw = raw.ljust(codec.LIMIT, b"0")
    else:
        data = json.loads(zlib.decompress(body))
        if mutation == "extra":
            data["embedded"]["../log"] = b64encode(b"data").decode()
        elif mutation == "digest":
            data["files"]["input.tar"] = "0" * 64
        else:
            data["embedded"]["boot_candidate.py"] = b64encode(b"changed!").decode()
        raw = seal(zlib.compress(codec._encode(data)))
    with pytest.raises(ValueError):
        codec.read_restore(raw, *args[1:])
