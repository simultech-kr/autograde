"""Rebuild the sealed download independently of any teacher's saved work."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_bulk_studio as kit
finally:
    sys.path.pop(0)


@pytest.fixture
def demo(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    source = root / "lab.zip"
    source.write_bytes(b"template")

    def template(path, *, packaged):
        assert path == source and packaged
        return source.read_bytes()

    def page(data, *, bulk):
        assert bulk and data == b"template"
        return b"strict editor"

    monkeypatch.setattr(kit.lab, "read_template", template)
    monkeypatch.setattr(kit.studio, "_from_lab", page)
    monkeypatch.setattr(kit.studio, "BULK_STUDIO_SHA256", sha256(page(b"template", bulk=True)).hexdigest())
    monkeypatch.setattr(kit, "studio_evidence", lambda html: b"notices")
    return source, root / "python-tests"


def test_instructor_bundle_is_self_contained_and_reproducible(demo):
    source, folder = demo
    sums = kit.build(source, folder)
    assert sums == kit.build(source, folder, check=True)
    with pytest.raises(FileExistsError):
        kit.build(source, folder)
    assert kit._manifest({f.name: f.read_bytes() for f in folder.iterdir()}).decode() == sums
    with ZipFile(BytesIO((folder / kit.ZIP).read_bytes())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
        assert files.pop("SHA256SUMS") == kit._manifest(files)
        assert set(files) == {kit.HTML, "Browser-Notices.zip", "00-START-HERE.txt"}
        assert files[kit.HTML] == (folder / kit.HTML).read_bytes() == b"strict editor"
        assert files["Browser-Notices.zip"] == b"notices"
        assert "학생에게 보내지 마세요" in files["00-START-HERE.txt"].decode()


@pytest.mark.parametrize("name", [kit.HTML, kit.ZIP, "grades.xlsx"])
def test_drift_does_not_rewrite_or_bundle_personal_data(demo, name):
    source, folder = demo
    kit.build(source, folder)
    (folder / name).write_bytes(b"unknown data")
    with pytest.raises(ValueError):
        kit.build(source, folder, check=True)
    assert (folder / name).read_bytes() == b"unknown data"


def test_invalid_input_or_changed_editor_never_emitted(demo, monkeypatch):
    source, folder = demo
    monkeypatch.setattr(kit.studio, "BULK_STUDIO_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="편집기"):
        kit.build(source, folder)
    assert not folder.exists()


def test_unverified_input_stops_before_archive_processing(tmp_path):
    source = tmp_path.resolve() / "lab.zip"
    source.write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="Python Lab"):
        kit.assemble(source)


def test_symlinks_to_source_or_destination_never_followed(demo):
    source, folder = demo
    alias = source.with_name("other")
    alias.symlink_to(source)
    with pytest.raises(ValueError, match="ZIP"):
        kit.assemble(alias)
    destination = folder.with_name("linked")
    destination.symlink_to(folder, target_is_directory=True)
    with pytest.raises(ValueError, match="출력 폴더"):
        kit.build(source, destination)
    assert not folder.exists()
