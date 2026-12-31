"""One installation per request, no overwrite and deterministic transfer metadata."""
from hashlib import sha256
import os
from zipfile import ZipFile

import pytest

from scripts import build_classroom61 as kit


@pytest.mark.parametrize(("target", "edition"), [
    ("ubuntu-x64", "standard"), ("macos-amd64", "google"), ("windows-x64", "standard"),
    ("ubuntu-arm64", "free"), ("ubuntu-amd64", None), (True, "standard"),
])
def test_unknown_device_or_edition_does_not_create_output(tmp_path, target, edition):
    dest = tmp_path.resolve() / "unselected"
    with pytest.raises(ValueError):
        kit.build(tmp_path, dest, target, edition)
    assert not dest.exists()


@pytest.mark.parametrize("extra", [0, 1, 13, 14, 22, 23, 34, 49, 55])
def test_chunk_stream_is_independent_of_zip_writer_boundaries(monkeypatch, extra):
    monkeypatch.setattr(kit.delivery, "_CHUNK", 11)
    data = bytes(range(extra))
    stream = kit.ChunkDigests()
    for segment in (data[:1], data[1:3], data[3:48], data[48:]):
        assert stream.write(segment) == len(segment)
    expected = [sha256(data[i:i + 11]).hexdigest() for i in range(0, len(data), 11)]
    assert stream.chunks() == expected == stream.chunks()


def test_catalog_has_no_large_file_side_effects(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    monkeypatch.setattr(kit, "assemble", lambda media, t, ed: {"START.html": (t + ed).encode()})
    report = kit.inventory(folder)
    assert len(report["archives"]) == 6
    assert not list(folder.iterdir())
    raw = kit.delivery_bytes(report)
    for archive in report["archives"]:
        row = kit.delivery._select(raw, archive["name"], "institution")
        assert row["sha256"] == archive["sha256"] and row["size"] == archive["bytes"]
        assert row["chunks"] == [row["sha256"]]
    report["archives"][0] = report["archives"][1]
    with pytest.raises(ValueError):
        kit.delivery_bytes(report)


def test_missing_sources_leave_nothing(tmp_path):
    dest = tmp_path.resolve() / "absent"
    with pytest.raises((ValueError, OSError)):
        kit.build(tmp_path.resolve(), dest, "ubuntu-amd64", "standard")
    assert not os.path.lexists(dest)


def test_existing_directory_and_links_are_not_targets(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    dest = root / "live"
    dest.mkdir()
    private = dest / "keep"
    private.write_bytes(b"existing")
    alias = root / "alias"
    alias.symlink_to(dest, target_is_directory=True)
    monkeypatch.setattr(kit, "assemble", lambda *_: pytest.fail("Unexpected source read"))
    for path in [dest, alias, alias / "new", root / "Autograde-Practice-R10.49.55"]:
        with pytest.raises(ValueError):
            kit.build(root, path, "macos-arm64", "standard")
    assert private.read_bytes() == b"existing" and list(dest.iterdir()) == [private]


@pytest.mark.parametrize("case", ["trailing", "member", "hardlink", "extra", "wrong", "missing"])
def test_recheck_does_not_repair_damaged_media(tmp_path, monkeypatch, case):
    root = tmp_path.resolve()
    dest = root / "trial"
    target = "ubuntu-amd64"
    monkeypatch.setattr(kit, "approved_bytes", lambda _: None)
    monkeypatch.setattr(kit, "assemble", lambda media, t, ed: {"START.html": (t + ed).encode()})
    result = kit.build(root, dest, target, "standard")
    assert dict(result, checked=True) == kit.build(root, dest, target, "standard", check=True)
    archive = dest / result["archive"]
    with ZipFile(archive) as z:
        assert z.read("START.html") == b"ubuntu-amd64standard"
    if case == "trailing":
        with archive.open("ab") as handle:
            handle.write(b"other")
    elif case == "member":
        (dest / "manifest.json").write_bytes(b"changed")
    elif case == "hardlink":
        os.link(archive, root / "copy")
    elif case == "extra":
        (dest / "classroom.json").write_bytes(b"private")
    elif case == "missing":
        archive.unlink()
    else:
        target = "macos-arm64"
    before = {x.name: x.read_bytes() for x in dest.iterdir()}
    with pytest.raises((ValueError, OSError)):
        kit.build(root, dest, target, "standard", check=True)
    assert before == {x.name: x.read_bytes() for x in dest.iterdir()}


def test_fail_during_assembly_does_not_leave_a_partial_archive(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(kit, "approved_bytes", lambda _: None)
    monkeypatch.setattr(kit, "assemble", lambda *_: {"START.html": b"new"})
    def fail(dest, _):
        dest.write_bytes(b"interrupted")
        raise OSError("out of space")
    monkeypatch.setattr(kit.common, "output_zip", fail)
    with pytest.raises(OSError):
        kit.build(root, root / "new", "macos-arm64", "google")
    assert not list(root.iterdir())


def test_changed_template_cannot_be_passed_off_as_reviewed_material(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(kit, "assemble", lambda *_: {"START.html": b"another page"})
    with pytest.raises(ValueError, match="수령 도구"):
        kit.build(root, root / "new", "macos-arm64", "google")
    assert not list(root.iterdir())


@pytest.mark.parametrize("folder", ["Autograde-Seats-R10.49.61", "Autograde-Practice-R10.49.55"])
def test_receipt_does_not_publish_inside_source_kits(tmp_path, monkeypatch, folder):
    from scripts import build_classroom55_receipt as receiver
    root = tmp_path.resolve()
    (root / folder).mkdir()
    monkeypatch.setattr(receiver, "package", lambda *_: pytest.fail("unexpected package generation"))
    with pytest.raises(ValueError):
        receiver.prepare(root, root / folder / "receiver", release=61)
    assert not list((root / folder).iterdir())


def test_reject_a_copied_chunk_from_another_edition():
    import json
    from scripts import build_classroom55_receipt as receiver
    catalogs = receiver.manifests(61)
    assert kit.common.digest(catalogs["classroom"]) == kit.DELIVERY_PIN
    assert kit.common.digest(catalogs["server"]) == kit.release.INTAKE_MANIFEST_PIN
    rows = json.loads(catalogs["classroom"])["artifacts"]
    first = rows[0]
    archive = dict(first, bytes=first["size"])
    kit.approved_bytes(archive)
    with pytest.raises(ValueError):
        kit.approved_bytes(dict(archive, chunks=rows[1]["chunks"]))


def test_selected_complete_source_archive_is_exact(tmp_path):
    from pathlib import Path
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Internal release media not mounted")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    root = tmp_path.resolve()
    output = root / "single"
    result = kit.build(media, output, "ubuntu-amd64", "standard")
    assert kit.build(media, output, "ubuntu-amd64", "standard", check=True) == dict(result, checked=True)
    assert result["archive"] == kit.BASENAME + "-standard-ubuntu-amd64.zip"
    assert {entry.name for entry in output.iterdir()} == {result["archive"], "manifest.json", "SHA256SUMS"}
    with ZipFile(output / result["archive"]) as archive:
        assert len(archive.namelist()) == 19
        assert kit.common.digest(archive.read("server/Autograde-Setup.pyz")) == kit.release.SETUP_PIN
        assert kit.common.digest(archive.read("server/Autograde-Operate.pyz")) == kit.release.OPERATIONS_PIN
        assert kit.common.digest(archive.read("grader/Autograde-Python-Grader-linux-amd64.pyz")) == kit.GRADERS["amd64"]
        assert kit.image_for("ubuntu-amd64").encode() in archive.read("server/START.html")
        assert "seats/PAIR.html" in archive.namelist()
