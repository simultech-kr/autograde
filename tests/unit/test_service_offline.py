"""Fresh school media must not accept an older installer or mutate the older builder."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("School media require POSIX file checks", allow_module_level=True)

from scripts import build_deadlines_offline as archived, build_service_offline as kit


def test_release_isolated_and_reproducible():
    current = kit.profiles()
    previous = json.loads((kit.ROOT / "docs/testing/assets/grade212/offline-profiles.json").read_bytes())["profiles"]
    assert current.keys() == previous.keys() == kit.lab.BOM_PINS.keys()
    assert len({row["sha256"] for row in current.values()}) == 6
    assert kit._engine is not archived._engine and kit.prior is archived.prior
    assert kit.VERSION == "81c570880dc0" and archived.VERSION == "3d1ca87cd4ba"
    for key, row in current.items():
        old = previous[key]
        assert all(old[name] != row[name] for name in ("sha256", "installer_sha256", "sums_sha256"))
        assert row["installer_sha256"] == kit.release.INSTALLERS[row["edition"], 2]
        assert row["bom_sha256"] == kit.lab.BOM_PINS[key]
        assert (row["python"], row["npm"]) == (old["python"], old["npm"])
        assert 90 << 20 < row["bytes"] < 120 << 20
    runtime = kit._source(kit.RUNTIME, 128 << 10)
    assert kit.VERSION.encode() in runtime and archived.VERSION.encode() not in runtime
    assert b"'standard': 504, 'google': 505" in runtime
    assert b"'standard': 502, 'google': 503" in archived._source(archived.RUNTIME, 128 << 10)


def test_runtime_and_receipt_pins_checked_before_use(tmp_path, monkeypatch):
    altered = tmp_path.resolve() / "altered"
    altered.write_bytes(kit.RUNTIME.read_bytes() + b" ")
    monkeypatch.setattr(kit, "RUNTIME", altered)
    with pytest.raises(ValueError):
        kit._source(altered, 128 << 10)
    altered.write_bytes(kit.PROFILES.read_bytes() + b" ")
    monkeypatch.setattr(kit, "PROFILES", altered)
    with pytest.raises(ValueError):
        kit.profiles()


@pytest.mark.parametrize("edition,target", [("python", "macos-arm64"), ("standard", "linux-x64")])
def test_no_unreviewed_combination(tmp_path, edition, target):
    root = tmp_path.resolve()
    with pytest.raises(ValueError):
        kit.build(root / "missing", edition, target, root / "new.pyz")
    assert not list(root.iterdir())


def test_destination_guard_before_assembly(tmp_path):
    root = tmp_path.resolve()
    media, original = root / "media", root / "keep.pyz"
    media.mkdir()
    original.write_bytes(b"original")
    alias = root / "alias"
    alias.symlink_to(media, target_is_directory=True)
    for candidate in (original, media / "new.pyz", root / "new.zip", alias / "new.pyz"):
        with pytest.raises(ValueError, match=kit.LOCATION):
            kit.build(media, "google", "ubuntu-arm64", candidate)
    assert original.read_bytes() == b"original" and not list(media.iterdir())


def test_no_publication_on_changed_assembled_bytes(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    receipt = kit.profiles()["standard-macos-arm64"]
    bundle = BytesIO()
    with ZipFile(bundle, "w"):
        pass
    raw = bundle.getvalue()
    pin = sha256(raw).hexdigest()
    monkeypatch.setattr(kit, "_selection", lambda *_: ({}, dict(receipt, bundle_sha256=pin)))
    monkeypatch.setattr(kit._engine, "_bundle", lambda *_: (raw, pin))
    monkeypatch.setattr(kit._engine, "_packages", lambda *_: {})

    def changed(stage, *_):
        stage.write_bytes(b"changed")
        return "0" * 64, receipt["bytes"]

    monkeypatch.setattr(kit._engine, "_assemble", changed)
    with pytest.raises(ValueError, match=kit.ERROR):
        kit.build(root / "media", "standard", "macos-arm64", root / "fresh.pyz")
    assert not list(root.iterdir())


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_no_previous_portal_required(tmp_path, edition):
    location = os.environ.get("AUTOGRADE_ASSISTED_MEDIA") or os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    media = (Path(location) if location else kit.ROOT.parent / "output").resolve()
    components = Path(kit.lab.school.base.FOLDER)
    portal = Path("Autograde-Portal-Review-" + kit.VERSION, "candidate", "portal",
                  f"Autograde-Portal-{edition}.zip")
    if not location and not (media / portal).is_file():
        pytest.skip("Supply the field inventory and current review installers.")
    # Copy only the small dependency records and the one current installer.
    root = tmp_path.resolve()
    for path in [components / "inventory.json", *(
            p.relative_to(media) for p in (media / components / "sbom").glob("*.cdx.json")), portal]:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes((media / path).read_bytes())
    packs, profile = kit._selection(root, edition, "macos-arm64")
    assert profile["installer_sha256"] == kit.release.INSTALLERS[edition, 2]
    assert profile["source_commit"] == kit.release.COMMITS[2]
    assert len(profile["dependencies"]) == kit.PYTHON[edition] + 68 and profile["dependencies"][0] in packs
    (root / portal).write_bytes((root / portal).read_bytes() + b" ")
    with pytest.raises(ValueError):
        kit._selection(root, edition, "macos-arm64")
