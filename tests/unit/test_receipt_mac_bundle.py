"""Miniature signed-bundle stand-in, no desktop, installed programs or actual handoff."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

script = Path(__file__).resolve().parents[1] / "isolated/receipt_mac_bundle.py"
spec = importlib.util.spec_from_file_location("receipt_mac_bundle", script)
seat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seat)
pytestmark = pytest.mark.skipif(os.name != "posix" or os.getuid() == 0, reason="private POSIX test folders")


@pytest.fixture
def payload(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media = root / "media"
    output = root / "aglab.abcDEF39/ide"
    output.parent.mkdir(mode=0o700)
    # Keep the production basename rule but confine all paths to pytest's temporary directory.
    def fullmatch(pattern, s):
        return re.fullmatch(pattern, s.replace(str(root), "/private/tmp", 1))
    monkeypatch.setattr(seat, "re", SimpleNamespace(fullmatch=fullmatch))
    monkeypatch.setattr(seat, "sys", SimpleNamespace(platform="darwin"))
    bundle = media / seat.delivery.MAC
    checks = bundle / "mac-check"
    checks.mkdir(parents=True)
    (checks / "ad-hoc-demo.cdhash").write_text("f" * 64 + "\n")
    app = root / seat.builds.APP
    app.mkdir(mode=0o700)
    (app / "script").write_bytes(b"test")
    source = bundle / seat.delivery.ZIP
    with ZipFile(source, "x") as contents:
        contents.write(app, app.name)
        contents.write(app / "script", app.name + "/script")
    original = source.read_bytes()
    calls = []
    monkeypatch.setattr(seat.delivery, "MAC_PIN", sha256(original).hexdigest())

    def unpack(path, folder):
        assert path == source and path.read_bytes() == original
        assert not list(folder.iterdir())
        calls.append("unpack")
        (folder / "pinned.zip").write_bytes(original)
        target = folder / "extracted" / app.name
        target.parent.mkdir(mode=0o700)
        target.mkdir(mode=0o700)
        (target / "script").write_bytes(b"test")
        return target

    def verify(folder, kind):
        assert folder == media and kind == "both"
        return {"compared": True, "runtime_files": {"mac": 245, "vscode": 245}}

    monkeypatch.setattr(seat.delivery, "verify", verify)
    monkeypatch.setattr(seat, "_unpack", unpack)
    monkeypatch.setattr(seat, "_signature", lambda path: "f" * 64)
    for function in ("wait_idle", "idle", "check_metadata"):
        monkeypatch.setattr(seat.builds, function, lambda path: None)
    yield media, output, calls
    assert source.read_bytes() == original and (app / "script").read_bytes() == b"test"


@pytest.mark.parametrize("interruptions", [0, 1, 2])
def test_reuses_one_copy_and_keeps_small_proof(payload, interruptions):
    media, output, calls = payload
    for _ in range(interruptions):
        with pytest.raises(KeyboardInterrupt), seat.checked_bundle(media, output) as app:
            raise KeyboardInterrupt
        assert (app / "script").is_file() and not (output / "summary.json").exists()
    with seat.checked_bundle(media, output) as app:
        assert app.name == seat.builds.APP and (app / "script").read_bytes() == b"test"
    assert not (output / "work").exists() and calls == ["unpack"]
    result = json.loads((output / "summary.json").read_bytes())
    assert result["reused"] == bool(interruptions)
    assert result["passed"] and result["scratch_removed"] and not result["production_approved"]
    assert result["extension"] == "0.5.46" and result["matched_runtime_files"] == 245
    assert result["bytes"] == (media / seat.delivery.MAC / seat.delivery.ZIP).stat().st_size + 4
    assert result["mac_ide_sha256"] == seat.delivery.MAC_PIN and result["vsix_sha256"] == seat.delivery.RELEASE.pin
    assert result == dict(json.loads((output / "verified.json").read_text()), scratch_removed=True)
    with pytest.raises(ValueError), seat.checked_bundle(media, output):
        pytest.fail("completed output was reused")


@pytest.mark.parametrize("change", ["extra", "replaced", "modified", "new_marker", "pinned", "busy",
                                     "bad_signature", "linked", "hardlink", "rewritten", "wrong_kit"])
def test_never_cleans_changed_or_busy_copy(payload, change, monkeypatch):
    media, output, calls = payload

    def busy(_):
        raise seat.builds.StillOpen("busy")

    with pytest.raises(ValueError), seat.checked_bundle(media, output) as app:
        target = app / "script"
        if change == "extra":
            (app / "unexpected").write_text("preserve")
        elif change == "replaced":
            target.unlink()
            target.write_bytes(b"test")
        elif change == "modified":
            target.write_bytes(b"edit")
        elif change == "rewritten":
            target.write_bytes(b"test")
            os.utime(target, (12345, 12345))
        elif change == "new_marker":
            (output / "ready.json").write_text("{}")
        elif change == "pinned":
            (output / "work/pinned.zip").write_text("untrusted")
        elif change == "busy":
            monkeypatch.setattr(seat.builds, "wait_idle", busy)
        elif change == "bad_signature":
            monkeypatch.setattr(seat, "_signature", lambda path: "a" * 64)
        elif change == "linked":
            target.unlink()
            target.symlink_to(media.parent / seat.builds.APP / "script")
        elif change == "hardlink":
            (media.parent / "another").hardlink_to(target)
        elif change == "wrong_kit":
            monkeypatch.setattr(seat.delivery, "verify", lambda *_: {"compared": False})
    assert target.is_file() and not (output / "summary.json").exists()
    with pytest.raises(ValueError), seat.checked_bundle(media, output):
        pytest.fail("used a changed or busy bundle")
    assert target.is_file() and calls == ["unpack"] and not (output / "summary.json").exists()


@pytest.mark.parametrize("issue", ["name", "symlink", "permissions", "existing", "nested", "marker"])
def test_rejects_unowned_locations_without_unpacking(payload, issue):
    media, output, calls = payload
    if issue == "name":
        output = output.with_name("data")
    if issue == "symlink":
        output.symlink_to(media, target_is_directory=True)
    if issue == "permissions":
        output.parent.chmod(0o755)
    if issue == "existing":
        output.mkdir(mode=0o700)
    if issue == "nested":
        media = output.parent
    if issue == "marker":
        output.mkdir(mode=0o700)
        (output / "ready.json").write_text("unknown")
    with pytest.raises(ValueError), seat.checked_bundle(media, output):
        pytest.fail("used an unknown output path")
    assert not calls and not (output / "summary.json").exists()
