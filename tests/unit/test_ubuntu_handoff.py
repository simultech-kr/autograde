"""Distribution tests use tiny substitutes. The installation checks use real artifacts."""
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZIP_STORED, ZipFile

import pytest

from scripts import build_ubuntu_handoff as handout


@pytest.fixture
def bundles(tmp_path, monkeypatch):
    media = tmp_path.resolve() / "media"
    portals = media / handout.field.FOLDER
    checkers = media / ("Autograde-Ubuntu-Check-" + handout.VERSION)
    portals.mkdir(parents=True)
    checkers.mkdir()
    for edition in handout.EDITIONS:
        payload = b"portal " + edition.encode()
        (portals / f"Autograde-Portal-{edition}.zip").write_bytes(payload)
        monkeypatch.setitem(handout.field.app.PINS, edition, sha256(payload).hexdigest())
    for arch in handout.ARCHES:
        payload = b"checker " + arch.encode()
        (checkers / handout.field.app.PACKAGE.format(arch)).write_bytes(payload)
        monkeypatch.setitem(handout.field.PINS, arch, sha256(payload).hexdigest())
    (portals / "never-pack.csv").write_text("secret enrollment")
    catalog = media / "catalog"
    handout.catalog(media, catalog, check=False)
    return media, catalog


@pytest.mark.parametrize("edition", handout.EDITIONS)
@pytest.mark.parametrize("arch", handout.ARCHES)
def test_handoff_has_only_selected_edition_and_cpu(bundles, edition, arch):
    media, catalog = bundles
    assert not list(media.glob("*.zip"))
    handout.catalog(media, catalog, check=True)
    row = handout.pack(media, catalog, media, edition, arch)
    assert row["audience"] == "institution" and row["release"] == "08ca712571a0"
    path = media / row["name"]
    assert row == handout.pack(media, catalog, media, edition, arch, check=True)
    assert sha256(path.read_bytes()).hexdigest() == row["sha256"]
    assert path.stat().st_size == row["size"] and not path.stat().st_mode & 0o077
    with ZipFile(path) as archive:
        checker = f"Autograde-Check-ubuntu-{arch}.pyz"
        portal = f"Autograde-Portal-{edition}.zip"
        assert archive.namelist() == ["START.html", portal, checker, "SHA256SUMS"]
        assert all(i.compress_type == ZIP_STORED and i.external_attr >> 16 == 0o100600 for i in archive.infolist())
        assert archive.read(portal) == b"portal " + edition.encode()
        assert archive.read(checker) == b"checker " + arch.encode()
        assert archive.read("SHA256SUMS") == handout._sums({
            k: sha256(archive.read(k)).hexdigest() for k in (portal, checker, "START.html")})
    with pytest.raises(ValueError):
        handout.pack(media, catalog, media, edition, arch)
    assert not list(media.glob("*.part"))


@pytest.mark.parametrize("edition", handout.EDITIONS)
@pytest.mark.parametrize("arch", handout.ARCHES)
def test_offline_media_has_an_independent_catalog_and_reproducible_installer(bundles, edition, arch):
    from scripts import build_ubuntu_install as installer

    media, original = bundles
    before = {p.name: p.read_bytes() for p in original.iterdir()}
    catalog = media / "offline"
    handout.catalog(media, catalog, check=False, offline=True)
    for wrong, flag in ((original, True), (catalog, False)):
        with pytest.raises(ValueError):
            handout.pack(media, wrong, media, edition, arch, offline=flag)
        with pytest.raises(ValueError):
            handout.catalog(media, wrong, check=True, offline=flag)
    assert not list(media.glob("*.zip"))
    row = handout.pack(media, catalog, media, edition, arch, offline=True)
    assert row["name"] == f"Autograde-Ubuntu-Offline-{handout.VERSION}-{edition}-{arch}.zip"
    assert handout.pack(media, catalog, media, edition, arch, check=True, offline=True) == row
    portal = f"Autograde-Portal-{edition}.zip"
    checker = f"Autograde-Check-ubuntu-{arch}.pyz"
    with ZipFile(media / row["name"]) as archive:
        members = ["START.html", portal, checker, installer.NAME]
        assert archive.namelist() == [*members, "SHA256SUMS"]
        assert archive.read(installer.NAME) == installer.build()
        assert archive.read("SHA256SUMS") == handout._sums({
            name: sha256(archive.read(name)).hexdigest() for name in members})
    assert {p.name: p.read_bytes() for p in original.iterdir()} == before
    handout.catalog(media, original, check=True)


@pytest.mark.parametrize("defect", ("data", "link", "missing", "other", "stale-list"))
def test_pack_rejects_changed_input_without_partial_zip(bundles, defect):
    media, catalog = bundles
    path = media / handout.field.FOLDER / "Autograde-Portal-standard.zip"
    if defect == "data":
        path.write_bytes(b"changed")
    if defect == "link":
        target = path.with_name("copy.zip")
        path.rename(target)
        path.symlink_to(target)
    if defect == "missing":
        path.unlink()
    if defect == "other":
        path.write_bytes(path.with_name("Autograde-Portal-google.zip").read_bytes())
    if defect == "stale-list":
        doc = json.loads((catalog / "delivery.json").read_bytes())
        doc["artifacts"][0]["chunks"][0] = "1" * 64
        (catalog / "delivery.json").write_text(json.dumps(doc))
    with pytest.raises((ValueError, OSError)):
        handout.pack(media, catalog, media, "standard", "amd64")
    assert not list(media.glob("*.zip")) and not list(media.glob("*.part"))


def test_no_overwrite_even_if_destination_created_during_pack(bundles, monkeypatch):
    media, catalog = bundles
    dest = media / handout.filename("google", "amd64")
    original = handout.assemble

    def racing(*args):
        result = original(*args)
        dest.write_bytes(b"keep")
        return result

    monkeypatch.setattr(handout, "assemble", racing)
    with pytest.raises(FileExistsError):
        handout.pack(media, catalog, media, "google", "amd64")
    assert dest.read_bytes() == b"keep" and not list(media.glob("*.part"))


def test_mutation_same_size_and_extra_catalog_credentials_rejected(bundles):
    media, catalog = bundles
    row = handout.pack(media, catalog, media, "google", "arm64")
    file = media / row["name"]
    file.write_bytes(file.read_bytes()[:-1] + b"!")
    with pytest.raises(ValueError):
        handout.pack(media, catalog, media, "google", "arm64", check=True)
    (catalog / "secret").write_text("never deliver")
    with pytest.raises(ValueError):
        handout.catalog(media, catalog, check=True)


@pytest.mark.parametrize("length", [1, 7, 8, 9, 16, 17, 41])
def test_streamed_chunks_match_offline_reader(monkeypatch, length):
    monkeypatch.setattr(handout, "_CHUNK", 8)
    output = BytesIO()
    finger = handout.Fingerprint(output)
    data = bytes(range(length))
    for pos in range(0, length, 11):
        finger.write(data[pos:pos + 11])
    assert output.getvalue() == data
    assert finger.item("disk")["chunks"] == [sha256(data[i:i + 8]).hexdigest() for i in range(0, length, 8)]
    assert finger.item("disk")["sha256"] == sha256(data).hexdigest()


@pytest.mark.parametrize("change", ("identity", "manifest", "tools", "existing"))
def test_issue_does_not_prepare_a_zip_for_invalid_signing_input(bundles, change):
    media, catalog = bundles
    public_key = media / "untrusted.pub"
    public_key.write_bytes(b"untrusted")
    if change == "manifest":
        (catalog / "delivery.json").write_bytes(b"{}")
    if change == "tools":
        (catalog / "Verify.pyz").write_bytes(b"changed")
    folder = media / "dispatch"
    if change == "existing":
        folder.mkdir()
        (folder / "stay").write_bytes(b"original")
    with pytest.raises(ValueError):
        handout.issue(media, catalog, folder, "standard", "amd64",
                      signature=public_key, public_key=public_key, fingerprint="SHA256:" + "A" * 43)
    if change == "existing":
        assert (folder / "stay").read_bytes() == b"original"
    else:
        assert not folder.exists()


def test_output_must_not_damage_signing_or_installation_inputs(bundles):
    media, catalog = bundles
    for folder in (catalog, media / handout.field.FOLDER, media / ("Autograde-Ubuntu-Check-" + handout.VERSION)):
        before = set(folder.iterdir())
        with pytest.raises(ValueError):
            handout.pack(media, catalog, folder, "standard", "amd64")
        with pytest.raises(ValueError):
            handout.issue(media, catalog, folder / "new", "standard", "amd64",
                          signature=None, public_key=None, fingerprint=None)
        assert set(folder.iterdir()) == before
    handout.catalog(media, catalog, check=True)


@pytest.mark.parametrize("failure", ["catalog", "issue", "pack"])
def test_disk_failure_does_not_leave_an_apparently_complete_delivery(bundles, monkeypatch, failure):
    media, catalog = bundles
    output = media / "new"
    before = set(media.iterdir())

    def fail(*args):
        raise OSError("disk full")

    if failure == "catalog":
        monkeypatch.setattr(handout, "_verify_catalog", fail)
        with pytest.raises(OSError, match="disk full"):
            handout.catalog(media, output, check=False)
    elif failure == "pack":
        monkeypatch.setattr(handout, "_verify_bytes", fail)
        with pytest.raises(OSError, match="disk full"):
            handout.pack(media, catalog, media, "google", "arm64")
    else:
        monkeypatch.setattr(handout.trust, "_public_key", lambda *args: b"test")
        monkeypatch.setattr(handout.trust, "_signature", lambda *args: b"test")
        monkeypatch.setattr(handout.trust, "_authenticate", lambda *args: None)
        monkeypatch.setattr(handout.trust, "verify", fail)
        with pytest.raises(OSError, match="disk full"):
            handout.issue(media, catalog, output, "google", "arm64", signature=catalog / "SHA256SUMS",
                          public_key=catalog / "SHA256SUMS", fingerprint="test")
    assert set(media.iterdir()) == before
