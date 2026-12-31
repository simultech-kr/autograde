"""Check the static, pre-signing and preserved-payload inventories with inert data."""
from pathlib import Path
import os
from struct import pack_into
import sys

import pytest

if sys.version_info < (3, 11):
    pytest.skip("Mac packaging uses hashlib.file_digest", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import bicycle_mac_payload as payload, bicycle_mac_records as records
finally:
    sys.path.pop(0)


def thin(signature=b"small", *, intel=False):
    # Only the load commands consumed by the fingerprint routine. This is
    # a byte fixture, never a loadable or executable program.
    size = (116656 if signature else 116648) if intel else 512
    image = bytearray(size)
    cpu, subtype = (payload._INTEL, 3) if intel else (payload._ARM64, 0)
    count = 2 if signature else 1
    pack_into("<4s6I", image, 0, payload._MH64, cpu, subtype, 8, count, 72 + (count - 1) * 16, 0)
    file_size = size + len(signature) - 256
    page = 16384 if signature else 4096
    pack_into("<2I16s4Q", image, 32, 0x19, 72, b"__LINKEDIT", 0,
              (file_size + page - 1) // page * page, 256, file_size)
    if signature:
        pack_into("<4I", image, 104, 0x1D, 16, size, len(signature))
    image[160:166] = b"lesson"
    return bytes(image) + signature


def universal(signature=b""):
    intel = thin(signature, intel=True)
    arm = thin()
    first = 16384 if signature else 8192
    second = (first + len(intel) + 16383) // 16384 * 16384
    result = bytearray(second + len(arm))
    pack_into(">4sI", result, 0, payload._FAT, 2)
    pack_into(">5I", result, 8, payload._INTEL, 3, first, len(intel), 14 if signature else 13)
    pack_into(">5I", result, 28, payload._ARM64, 0, second, len(arm), 14)
    result[first:first + len(intel)] = intel
    result[second:] = arm
    return result


def test_immutable_hash_computes_all_slices_even_if_intel_gets_its_first_signature():
    assert payload._native(thin()) == payload._native(thin(b'x' * 18000))
    assert payload._native(universal()) == payload._native(universal(b'signed'))
    baseline = payload._native(universal())
    for offset in (8192 + 162, 131072 + 162):
        data = universal()
        data[offset] ^= 1
        assert payload._native(data) != baseline


@pytest.mark.parametrize("offset", [0, 4, 8, 12, 16, 20, 24, 28, 36, 40, 44, 56, 8192, 131072])
def test_fat_metadata_padding_and_each_header_are_checked(offset):
    data = universal()
    data[offset] ^= 1
    with pytest.raises(ValueError):
        payload._native(data)


@pytest.mark.parametrize("offset", [0, 4, 16, 20, 32, 36, 40, 64, 72, 80, 104, 108, 112, 116])
def test_malformed_slice_tables_rejected(offset):
    data = bytearray(thin())
    data[offset] ^= 1
    with pytest.raises(ValueError):
        payload._native(data)


@pytest.mark.parametrize("size", [1, 7, 10, 31, 43, 100, 256, 512, 516])
def test_truncated_thin_and_fat_rejected(size):
    for data in (thin(), universal()):
        with pytest.raises(ValueError):
            payload._native(data[:size])


@pytest.fixture
def app(tmp_path, monkeypatch):
    if not hasattr(os, "fwalk"):
        pytest.skip("The staging directory requires POSIX descriptor traversal")
    app = tmp_path / payload.APP
    entries = {payload.LAUNCHER: thin(), payload.NODE: thin(), payload.SEAL: b"resource seal",
               "Contents/Faculty.html": b"faculty", records.RECORDS[0]: b"old record"}
    for name, data in entries.items():
        target = app / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(0o700 if name in (payload.LAUNCHER, payload.NODE) else 0o600)
    folders = [p for p in app.rglob("*") if p.is_dir()]
    for folder in [app, *folders]:
        folder.chmod(0o700)
    fixture = payload.RELEASES[0]._replace(files=len(entries), directories=len(folders) + 1)
    monkeypatch.setattr(payload, "RELEASES", (fixture,))
    exact, preserved, names = payload._fingerprints(payload._files(app, False), records.RECORDS)
    assert names == [payload.LAUNCHER, payload.NODE]
    monkeypatch.setattr(payload, "RELEASES", (fixture._replace(original=exact, payload=preserved),))
    monkeypatch.setattr(payload, "_TARGETS", payload._pin(names))
    monkeypatch.setattr(records, "verify", lambda _: None)
    return app


def test_exact_and_preserved_must_belong_to_same_release(app, monkeypatch):
    release, = payload.RELEASES
    wrong_original = release._replace(original='0' * 64)
    wrong_tree = release._replace(payload='1' * 64)
    monkeypatch.setattr(payload, 'RELEASES', (wrong_original, wrong_tree))
    with pytest.raises(ValueError, match='original'):
        payload.identify(app, original=True)
    monkeypatch.setattr(payload, 'RELEASES', (release, wrong_original))
    with pytest.raises(ValueError, match='payload'):
        payload.identify(app)


def test_original_and_signed_are_separate_and_records_verified(app, monkeypatch):
    calls = []
    monkeypatch.setattr(records, "verify", calls.append)
    names = payload.audit(app, original=True)
    (app / payload.LAUNCHER).write_bytes(thin(b"other signature"))
    with pytest.raises(ValueError, match="original"):
        payload.audit(app, original=True)
    (app / payload.SEAL).write_bytes(b"new seal")
    (app / records.RECORDS[0]).write_bytes(b"new record")
    assert payload.audit(app) == names
    assert calls == [app, app]

    def stale(_):
        raise ValueError("stale record")

    monkeypatch.setattr(records, "verify", stale)
    with pytest.raises(ValueError, match="stale record"):
        payload.audit(app)


@pytest.mark.parametrize("change", [
    "link", "hardlink", "dirlink", "fifo", "dangling", "exec", "world_write", "file",
    "extra", "directory", "native", "moved_native", "mode", "rootlink", "oversize",
])
def test_tree_changes_fail_closed(app, change):
    path = app / "Contents/Faculty.html"
    if change in {"link", "hardlink", "fifo", "dangling"}:
        outside = app.parent / "keep"
        path.rename(outside)
        if change == "hardlink":
            path.hardlink_to(outside)
        elif change == "fifo":
            os.mkfifo(path)
        else:
            path.symlink_to(outside if change == "link" else app.parent / "missing")
    elif change == "rootlink":
        moved = app.rename(app.parent / "real")
        app.symlink_to(moved, target_is_directory=True)
    elif change == "dirlink":
        (app / "extra").symlink_to(app.parent, target_is_directory=True)
    elif change == "mode":
        (app / payload.NODE).chmod(0o600)
    elif change == "file":
        path.write_bytes(b"changed")
    elif change == "extra":
        (app / "extra").write_bytes(b"extra")
    elif change == "directory":
        (app / "extra").mkdir()
    elif change == "exec":
        path.chmod(0o700)
    elif change == "world_write":
        path.chmod(0o606)
    elif change == "native":
        (app / payload.NODE).write_bytes(thin().replace(b"lesson", b"alter!"))
    elif change == "oversize":
        with path.open("wb") as f:
            f.truncate((160 << 20) + 1)
    else:
        (app / payload.NODE).rename(app / "renamed")
    with pytest.raises(ValueError):
        payload.audit(app)


def test_ticket_is_allowed_only_in_stapled_mode_and_is_required_there(app):
    with pytest.raises(ValueError, match="ticket"):
        payload.audit(app, stapled=True)
    ticket = app / payload.TICKET
    ticket.write_bytes(b"test ticket")
    ticket.chmod(0o600)
    assert len(payload.audit(app, stapled=True)) == 2
    with pytest.raises(ValueError):
        payload.audit(app)
    with pytest.raises(ValueError):
        payload.audit(app, original=True, stapled=True)


@pytest.mark.parametrize("kind", ["link", "empty", "exec", "oversize", "other_path"])
def test_only_a_bounded_regular_ticket_can_follow_stapling(app, kind):
    ticket = app / payload.TICKET
    if kind == "link":
        ticket.symlink_to(app / payload.SEAL)
    elif kind == "other_path":
        (app / "CodeResources").write_bytes(b"x")
    else:
        ticket.write_bytes(b"" if kind == "empty" else b"x")
        if kind == "exec":
            ticket.chmod(0o700)
        if kind == "oversize":
            with ticket.open("wb") as f:
                f.truncate((1 << 20) + 1)
    with pytest.raises(ValueError):
        payload.audit(app, stapled=True)
