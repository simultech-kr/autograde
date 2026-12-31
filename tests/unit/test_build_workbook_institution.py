"""The selection of a build or kit fails closed before installing anything."""
from hashlib import sha256
from io import BytesIO
import tarfile

import pytest

from scripts import build_score_catalog_institution as catalog
from scripts import build_workbook_institution as release


@pytest.mark.parametrize("version", [release, catalog])
def test_verify_the_selected_edition_before_reading_the_lab(tmp_path, monkeypatch, version):
    server = tmp_path.resolve()
    path = server / "standard.tar.gz"
    with tarfile.open(path, mode="w:gz") as tar:
        member = tarfile.TarInfo("Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip")
        member.size = 3
        tar.addfile(member, BytesIO(b"lab"))
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    with pytest.raises(ValueError):
        version.read_verified(server, "standard")
    monkeypatch.setitem(version.ARCHIVES, "standard", digest)
    assert version.read_verified(server, "standard") == (data, b"lab", digest)
    other = catalog if version is release else release
    with pytest.raises(ValueError, match="원본"):
        other.read_verified(server, "standard")
    (server / "google.tar.gz").write_bytes(data)
    with pytest.raises(ValueError):
        version.read_verified(server, "google")
    with pytest.raises(ValueError):
        version.read_verified(server, "../standard")
    path.write_bytes(data + b"tampered")
    with pytest.raises(ValueError):
        version.read_verified(server, "standard")


def test_catalog_refuses_a_modified_previous_release_before_touching_sources(tmp_path):
    server = tmp_path.resolve()
    target = server / "checkout"
    target.mkdir()
    (server / "standard.tar.gz").write_bytes(b"wrong issued kit")
    with pytest.raises(ValueError, match="원본"):
        catalog._assemble(target, None, None, None, server)
    assert not list(target.iterdir())


def test_catalog_refuses_a_different_parent_even_with_matching_files(monkeypatch, tmp_path):
    target = tmp_path.resolve()
    monkeypatch.setattr(release, "_patch", lambda root, issued: "0" * 40)
    with pytest.raises(ValueError, match="기준 소스"):
        catalog._assemble(target, None, None, None, target)
    assert not list(target.iterdir())


def test_builder_refuses_other_source_and_never_replaces_an_existing_output(tmp_path):
    work = tmp_path.resolve()
    vault = work / "source.zip"
    vault.write_bytes(b"not the reviewed source")
    target = work / "new"
    with pytest.raises(ValueError, match="원본"):
        release.build(vault, vault, work, target)
    assert list(work.iterdir()) == [vault]
    target.mkdir()
    marker = target / "previous"
    marker.write_bytes(b"keep")
    with pytest.raises(ValueError, match="기존 자료"):
        release.build(vault, vault, work, target)
    assert marker.read_bytes() == b"keep"


def test_unreviewed_changes_abort_before_writes(monkeypatch, tmp_path):
    work = tmp_path.resolve()
    (work / "scripts").mkdir()
    monkeypatch.setattr(release, "HERE", work / "scripts")
    folder = work / "src/autograde"
    folder.mkdir(parents=True)
    for filename in release.CHANGES:
        (folder / filename).write_bytes(b"altered candidate")
    target = work / "checkout"
    target.mkdir()
    with pytest.raises(ValueError, match="검토"):
        release._patch(target)
    assert not list(target.iterdir())
