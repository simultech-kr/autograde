"""Check the .63 transfer package at the release boundary, including the operator's checklist."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Recovery operators require POSIX permissions", allow_module_level=True)

from scripts import build_lookup_continuity as kit
from scripts import build_receipt_continuity as original


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not path:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to .62 and .63 recovery media")
    return Path(path).resolve(strict=True)


@pytest.mark.parametrize("name", original.SOURCES)
def test_specialization_changes_only_the_release_heading(name):
    old = original._module(name)
    assert old.count(b".62 ") == 1
    assert original._module(name, kit.release) == old.replace(b".62 ", b".63 ")
    with pytest.raises(ValueError):
        original._module(name, SimpleNamespace(VERSION="R10.49.64"))


def test_old_replacement_renamed_to_new_is_rejected(media, tmp_path):
    folder = tmp_path.resolve() / kit.REPLACEMENT
    folder.mkdir()
    old = media / original.REPLACEMENT / (original.REPLACEMENT + ".zip")
    (folder / (kit.REPLACEMENT + ".zip")).write_bytes(old.read_bytes())
    with pytest.raises(ValueError):
        kit.build(folder.parent, folder.parent / "new")
    assert not (folder.parent / "new").exists()


def test_independent_pin_for_each_tool(media, monkeypatch):
    packages = original.tools(media, kit.release)
    assert packages == kit.tools(media)
    for key in (kit.COPY, kit.TOOL):
        monkeypatch.setattr(original, "tools", lambda *args: {**packages, key: packages[key] + b"x"})
        with pytest.raises(ValueError):
            kit.tools(media)


@pytest.mark.parametrize("part", ["README.md", "CHECKLIST.html"])
def test_no_publication_when_instruction_or_checklist_changes(media, tmp_path, monkeypatch, part):
    path = tmp_path.resolve() / "output"
    read = kit._read

    def altered(source, limit):
        raw = read(source, limit)
        return raw + b"\n" if source.suffix == Path(part).suffix else raw

    monkeypatch.setattr(kit, "_read", altered)
    with pytest.raises(ValueError):
        kit.build(media, path)
    assert not path.exists()


def test_independent_recheck_is_read_only_and_detects_mixed_files(media, tmp_path):
    path = tmp_path.resolve() / "output"
    received = kit.build(media, path)
    assert received["release"] == "R10.49.63"
    assert not any(received[key] for key in ("checked", "signed", "production_approved"))
    assert kit.build(media, path, check=True) == dict(received, checked=True)
    files = {p.name: p.read_bytes() for p in path.iterdir()}
    assert received["sha256"] == {k: sha256(v).hexdigest() for k, v in files.items()}
    assert received["sha256"][kit.NAME] == kit.ARCHIVE_PIN
    with ZipFile(BytesIO(files.pop(kit.NAME))) as z:
        assert sorted(z.namelist()) == sorted(files)
        assert all(z.read(name) == body for name, body in files.items())
    assert files.pop("SHA256SUMS") == original.sums({k: sha256(v).hexdigest() for k, v in files.items()})
    assert set(files) == {kit.COPY, kit.TOOL, "CHECKLIST.html", "README.md"}
    old = original.tools(media)[kit.COPY]
    (path / kit.COPY).write_bytes(old)
    for check in (True, False):
        with pytest.raises(ValueError):
            kit.build(media, path, check=check)
        assert (path / kit.COPY).read_bytes() == old
