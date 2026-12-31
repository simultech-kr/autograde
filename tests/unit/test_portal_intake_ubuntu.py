"""Exercise release selection and input pinning without contacting Docker or APT."""
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Institution rehearsal uses POSIX", allow_module_level=True)

from scripts import build_portal_intake as builder
from scripts.portal_intake import catalog

ROOT = Path(__file__).resolve().parents[2]
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tests/isolated"))
    import check_compact_ubuntu as compact
    import check_portal_intake_ubuntu as receiver
    return compact, receiver


@pytest.mark.parametrize("number", [51, 52, 53, 54])
def test_ubuntu_compact_accepts_the_reviewed_indices_only(tools, number, tmp_path):
    compact, receiver = tools
    data = (ROOT / f"docs/testing/assets/compact{number}/SHA256SUMS").read_bytes()
    assert compact.RELEASES[sha256(data).hexdigest()] == f"R10.49.{number}"
    if number >= 52:
        assert receiver.COMPACT_INDICES[number] == sha256(data).hexdigest()
    (tmp_path / "SHA256SUMS").write_bytes(data + b"\n")
    with pytest.raises(ValueError, match="original"):
        compact.inputs(SimpleNamespace(kits=tmp_path.resolve()))


@pytest.mark.parametrize("number", [52, 53, 54])
def test_ubuntu_intake_pins_cli_and_manifest_and_rejects_wrong_release(tools, number, tmp_path):
    _, receiver = tools
    raw = builder.manifest(number)
    pins = {
        "delivery.json": catalog.manifest_pin(number),
        "Autograde-Receive.pyz": sha256(builder.terminal(raw, number)).hexdigest(),
    }
    if number >= 53:
        pins[builder.REBUILD] = builder.operator_files(number)[builder.REBUILD]
    assert receiver.PINS[number] == pins
    target = tmp_path.resolve()
    other = number - 1 if number >= 53 else 53
    (target / f"Autograde-Intake-R10.49.{number}.zip").write_bytes(builder.manifest(other))
    with pytest.raises(ValueError, match="intake ZIP"):
        receiver.receiver(target, number)


@pytest.mark.parametrize("number", [52, 53, 54])
def test_ubuntu_rehearsal_reads_only_matching_receiver_files(tools, number, tmp_path):
    _, receiver = tools
    stem = f"Autograde-Intake-R10.49.{number}"
    override = os.environ.get(f"AUTOGRADE_INTAKE{number}_TEST_KIT")
    root = Path(override).resolve() if override else MEDIA / stem
    if not root.is_dir() and not override and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply the independent intake kits in AUTOGRADE_SOURCE_TEST_KITS")
    checked = receiver.receiver(root, number)
    assert checked["delivery.json"] == builder.manifest(number)
    target = tmp_path.resolve()
    (target / f"{stem}.zip").write_bytes((root / f"{stem}.zip").read_bytes())
    (target / "delivery.json").write_bytes(checked["delivery.json"])
    (target / "Autograde-Receive.pyz").write_bytes(checked["Autograde-Receive.pyz"] + b" ")
    with pytest.raises(ValueError, match="reviewed CLI"):
        receiver.receiver(target, number)
    if number >= 53:
        (target / builder.CLI).write_bytes(checked[builder.CLI])
        (target / builder.REBUILD).write_bytes(checked[builder.REBUILD] + b" ")
        with pytest.raises(ValueError, match="reviewed CLI"):
            receiver.receiver(target, number)


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_only_selected_compact_build_can_validate_reconstruction(tools, arch, tmp_path, monkeypatch):
    _, receiver = tools
    root = tmp_path.resolve()
    name = f"Autograde-Compact-standard-ubuntu-{arch}.zip"
    package = root / name
    monkeypatch.setattr(receiver, "ROOT", root)
    for number in (53, 54):
        index = root / f"docs/testing/assets/compact{number}/SHA256SUMS"
        index.parent.mkdir(parents=True)
        contents = f"fixture-{number}".encode()
        package.write_bytes(contents)
        index.write_text(f"{sha256(contents).hexdigest()}  {name}\n")
        monkeypatch.setitem(receiver.COMPACT_INDICES, number, sha256(index.read_bytes()).hexdigest())
        assert receiver.compact_archive(root, number, arch) == (name, contents)
    with pytest.raises(ValueError, match="inspection kit"):
        receiver.compact_archive(root, 53, arch)
    index.write_bytes(index.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="kit list"):
        receiver.compact_archive(root, 54, arch)
