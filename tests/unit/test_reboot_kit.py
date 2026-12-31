"""Check the operator ZIP without any local deployment, server credentials or service changes."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile
from zipfile import ZipFile

import pytest

pytest.importorskip("pwd", reason="Ubuntu boot kit release builder requires POSIX")
from scripts import build_reboot_check as kit


def fixture_media(root, monkeypatch, *, replace_policy=False):
    # Mock the two portal editions only. The scripts, pins and diagnostics are real.
    manifest = {p: sha256((kit.ROOT / p).read_bytes()).hexdigest()
                for p in kit.seat.PORTAL_SOURCES.values() if p.startswith("src/autograde/")}
    if replace_policy:
        manifest["src/autograde/operations_portal.py"] = "0"*64
    sets = {}
    delivery = root / "release"
    delivery.mkdir()
    pins = []
    for edition in ("standard","google"):
        data = json.dumps(dict(manifest, edition=edition), sort_keys=True).encode()
        sets[sha256(data).hexdigest()] = ("release", edition)
        source = BytesIO()
        with tarfile.open(fileobj=source, mode="w:gz") as bundle:
            item = tarfile.TarInfo("package/source/.autograde-source-manifest.json")
            item.size = len(data)
            bundle.addfile(item, BytesIO(data))
        path = delivery / f"Autograde-Portal-{edition}.zip"
        with ZipFile(path, "x") as portal:
            portal.writestr(edition + ".tar.gz", source.getvalue())
        pins.append(sha256(path.read_bytes()).hexdigest())
    monkeypatch.setattr(kit.server, "MEDIA", {"release": ("release", *pins)})
    monkeypatch.setattr(kit.server.boot, "MANIFESTS", sets)
    monkeypatch.setattr(kit.check, "MANIFESTS", sets)
    return root / "reboot.zip"


def test_portable_check_contents_and_unauthenticated_login_match_current_portal(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    path = fixture_media(root, monkeypatch)
    receipt = kit.publish(root, path, verify=False)
    assert receipt == kit.publish(root, path, verify=True)
    assert receipt["sha256"] == sha256(path.read_bytes()).hexdigest()
    assert receipt["production_approved"] is False
    with ZipFile(path) as z:
        assert set(z.namelist()) == {"START.html", "README.md", kit.TOOL, "reboot_check.py", "SHA256SUMS"}
        assert z.read("reboot_check.py") == (kit.server.SOURCES / "reboot_check.py").read_bytes()
        assert z.read("START.html") == (kit.server.SOURCES / "reboot_start.html").read_bytes()
        assert sha256(z.read("SHA256SUMS")).hexdigest()==receipt["sums"]
        assert z.read("SHA256SUMS").decode().splitlines() == [
            f"{sha256(z.read(k)).hexdigest()}  {k}" for k in sorted(z.namelist()) if k!="SHA256SUMS"]
        assert sha256(z.read(kit.TOOL)).hexdigest() == kit.SEAT_PIN
        with ZipFile(BytesIO(z.read(kit.TOOL))) as app:
            assert b"autograde_instructor_entry" in app.read("autograde/operations_portal.py")


@pytest.mark.parametrize("fault", ["policy", "mixed", "archive", "diagnostic", "boot", "service", "routes"])
def test_source_and_edition_mismatch_refused(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    path = fixture_media(root, monkeypatch, replace_policy=fault=="policy")
    if fault == "mixed":
        monkeypatch.setattr(kit.check, "MANIFESTS", {})
    elif fault == "archive":
        (root/"release/Autograde-Portal-google.zip").write_bytes(b"changed")
    elif fault == "diagnostic":
        monkeypatch.setattr(kit, "SEAT_PIN", "0"*64)
    elif fault in ("boot", "service"):
        key = kit.check.BOOT if fault=="boot" else kit.check.UNIT
        monkeypatch.setitem(kit.check.PINS, key, "1"*64)
    elif fault == "routes":
        monkeypatch.setattr(kit.check, "ROUTES", ("api",))
    with pytest.raises(ValueError):
        kit.publish(root, path, verify=False)
    assert not path.exists()


@pytest.mark.parametrize("change", ["old", "link", "hard", "alias"])
def test_preexisting_targets_not_overwritten_or_trusted(tmp_path, monkeypatch, change):
    root=tmp_path.resolve()
    path=fixture_media(root,monkeypatch)
    original=root/"other.zip"
    original.write_bytes(b"preserve")
    if change=="old":
        path.write_bytes(b"old")
    elif change=="link":
        path.symlink_to(original)
    elif change=="hard":
        os.link(original, path)
    else:
        alias=root/"alias"
        alias.symlink_to(root)
        path=alias/path.name
    for verify in (True,False):
        with pytest.raises((ValueError,OSError)):
            kit.publish(root,path,verify=verify)
    assert original.read_bytes()==b"preserve"
    if change=="old":
        assert path.read_bytes()==b"old"
