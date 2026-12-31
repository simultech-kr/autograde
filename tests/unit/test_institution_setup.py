"""A read-only release check must never become an implicit institution upgrade."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_setup as setup, build_institution_setup as builder
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac and Ubuntu institutional edition")


def zipped(names):
    raw = BytesIO()
    with ZipFile(raw, "w") as z:
        for name in names:
            z.writestr(name, names[name] if isinstance(names, dict) else b"verified sample")
    return raw.getvalue()


README = (Path(__file__).resolve().parents[2] / "docs/operations/python-r1049-18.md").read_bytes()


def package(edition, *, bad=None):
    raw = BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as archive:
        for filename in ["START-HERE.md", "scripts/run.sh"] + ([bad] if bad else []):
            member = tarfile.TarInfo(f"{setup.PACKAGE}/{filename}")
            member.mode = 0o700 if filename.endswith(".sh") else 0o600
            member.size = len(edition)
            if filename == "symlink":
                member.type = tarfile.SYMTYPE
                member.linkname = "../other"
                member.size = 0
            archive.addfile(member, BytesIO(edition.encode()))
    return raw.getvalue()


def institution(*, bad=None):
    return zipped({
        "README.md": README,
        "google/classroom-20.html": b"verified sample",
        f"standard/{setup.PACKAGE}.tar.gz": package("standard", bad=bad),
        f"google/{setup.PACKAGE}.tar.gz": package("google"),
    })


@pytest.fixture
def folder(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "수업 평가 (Mac)"
    source = root / "release"
    source.mkdir(parents=True)
    monkeypatch.setattr(setup.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(setup.platform, "system", lambda: "Darwin")
    for name in setup.CHECKS:
        data = institution() if name == setup.SERVER else name.encode()
        (source / name).write_bytes(data)
        monkeypatch.setitem(setup.CHECKS, name, sha256(data).hexdigest())
    for name in setup.OFFLINE:
        path = source / "offline" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(name.encode())
        monkeypatch.setitem(setup.OFFLINE, name, sha256(name.encode()).hexdigest())
    for name in builder.EVIDENCE:
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(name.encode())
        monkeypatch.setitem(builder.EVIDENCE, name, sha256(name.encode()).hexdigest())
    return source


def run(root, *, prepare=True, offline=True, edition="standard", target="macos-arm64"):
    setup.run(root, edition=edition, target=target, offline=offline, prepare=prepare)


def stage(root, *, offline=True, edition="standard", target="macos-arm64"):
    setup.run(root, edition=edition, target=target, offline=offline, prepare=False, install=True)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("target", ["macos-arm64", "ubuntu-amd64"])
@pytest.mark.parametrize("offline", [False, True])
def test_preparation_requires_explicit_host_and_never_replaces_user_data(folder, edition, target, offline, monkeypatch):
    params = dict(edition=edition, target=target, offline=offline)
    run(folder, prepare=False, **params)
    server = folder / "server"
    assert not server.exists()
    if target == "ubuntu-amd64":
        with pytest.raises(ValueError, match="CPU"):
            run(folder, **params)
        monkeypatch.setattr(setup.platform, "machine", lambda: "x86_64")
        monkeypatch.setattr(setup.platform, "system", lambda: "Linux")
    run(folder, **params)
    assert (server / "README.md").read_bytes() == README
    assert (server / "google/classroom-20.html").is_file()
    assert server.stat().st_mode & 0o077 == 0
    guide = (server / setup.GUIDE).read_text()
    assert f"\nedition={edition}\n" in guide and 'read -r -p "설치판' not in guide
    assert "tar -xzf" not in guide and "--stage-install" in guide
    assert f"--target {target}" + (" --offline" if offline else "") + "\n" in guide
    assert ("Autograde-Ubuntu.pyz\" --edition" in guide) == (target == "ubuntu-amd64")
    assert ("Web-Class.pyz --run" in guide) == (target == "macos-arm64")
    assert not (server / "installation").exists()
    stage(folder, **params)
    installed = server / "installation" / setup.PACKAGE
    assert (installed / "START-HERE.md").read_text() == edition
    assert (installed / "scripts/run.sh").stat().st_mode & 0o777 == 0o700
    with pytest.raises(ValueError, match="이미"):
        stage(folder, **params)
    (server / "README.md").write_bytes(b"school content")
    with pytest.raises(ValueError, match="이미"):
        run(folder, **params)
    run(folder, prepare=False, **params)
    assert (server / "README.md").read_bytes() == b"school content"


def test_stage_rejects_changed_inputs_and_copied_selection(folder, monkeypatch):
    run(folder)
    server = folder / "server"
    guide = server / setup.GUIDE
    with pytest.raises(ValueError, match="INSTALL.md"):
        stage(folder, edition="google")
    with pytest.raises(ValueError, match="INSTALL.md"):
        stage(folder, offline=False)
    with pytest.raises(ValueError, match="CPU"):
        stage(folder, target="ubuntu-amd64")
    another = folder / "copy"
    another.mkdir()
    with ZipFile(folder / setup.SERVER) as archive:
        other_guide = setup.installation_guide(archive, another, edition="google", target="macos-arm64", offline=True)
    original = guide.read_bytes()
    guide.write_bytes(other_guide)
    with pytest.raises(ValueError, match="INSTALL.md"):
        stage(folder, edition="google")
    guide.write_bytes(original)
    for path in (guide, server / "README.md", server / f"standard/{setup.PACKAGE}.tar.gz",
                 folder / setup.SERVER, folder / "offline/standard/macos-arm64.zip"):
        backup = path.rename(folder / "backup")
        for method in ["missing", "modified", "symlink", "hardlink"]:
            if method == "modified":
                path.write_bytes(b"changed")
            if method == "symlink":
                path.symlink_to(backup)
            if method == "hardlink":
                os.link(backup, path)
            with pytest.raises(ValueError):
                stage(folder)
            assert not (server / "installation").exists()
            path.unlink(missing_ok=True)
        backup.rename(path)
    stage(folder)


def test_existing_installation_link_or_failed_extraction_preserves_originals(folder, monkeypatch):
    run(folder)
    server = folder / "server"
    dest = server / "installation"
    dest.symlink_to(folder / "missing")
    with pytest.raises(ValueError, match="이미"):
        stage(folder)
    assert dest.is_symlink() and not (folder / "missing").exists()
    dest.unlink()
    before = set(server.iterdir())
    original = Path.chmod
    def fail(path, mode, **kwargs):
        if path.name == "run.sh":
            raise OSError("disk full")
        return original(path, mode, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "chmod", fail)
        with pytest.raises(OSError, match="disk full"):
            stage(folder)
    assert set(server.iterdir()) == before
    stage(folder)


@pytest.mark.parametrize("invalid", ["symlink", "../../outside", "nested\\escape", "bad//file"])
def test_stage_rejects_nonregular_or_unsafe_paths(folder, monkeypatch, invalid):
    data = institution(bad=invalid)
    (folder / setup.SERVER).write_bytes(data)
    monkeypatch.setitem(setup.CHECKS, setup.SERVER, sha256(data).hexdigest())
    run(folder)
    with pytest.raises(ValueError, match="경로나 형식"):
        stage(folder)
    assert not (folder / "server/installation").exists()


@pytest.mark.parametrize("name", [*setup.CHECKS, "offline/standard/macos-arm64.zip"])
@pytest.mark.parametrize("damage", ["modify", "delete", "link", "hardlink"])
def test_changed_files_never_publish(folder, name, damage):
    path = folder / name
    original = path.rename(folder / "original")
    if damage == "modify":
        path.write_bytes(b"wrong")
    if damage == "link":
        path.symlink_to(original)
    if damage == "hardlink":
        os.link(original, path)
    with pytest.raises(ValueError):
        run(folder)
    assert not (folder / "server").exists()


def test_wrong_edition_cache_is_rejected(folder):
    offline = folder / "offline"
    (offline / "google/macos-arm64.zip").write_bytes((offline / "standard/macos-arm64.zip").read_bytes())
    with pytest.raises(ValueError, match="google/macos"):
        run(folder, edition="google")
    run(folder, edition="standard")


def test_existing_symlink_not_followed(folder):
    (folder / "server").symlink_to(folder / "missing")
    with pytest.raises(ValueError):
        run(folder)
    assert (folder / "server").is_symlink() and not (folder / "missing").exists()


@pytest.mark.parametrize("bad", ["../leak", "bad/../../parent", "bad//name", "bad\\name", "/absolute"])
def test_rejects_unsafe_members_before_publishing(folder, bad):
    with pytest.raises(ValueError):
        setup.unpack(zipped(["sample", bad]), folder / "server")
    assert not (folder / "server").exists() and not (folder / "leak").exists()


def test_operator_archive_is_reproducible_and_ignores_local_credentials(folder):
    root = folder.parent
    (folder / "config.local").write_text("secret")
    file = root / builder.NAME
    first = builder.make(root, file, check=False)
    with pytest.raises(ValueError):
        builder.make(root, file, check=False)
    assert first == builder.make(root, file, check=True)
    with ZipFile(file) as z:
        assert "config.local" not in z.namelist()
        assert {"START.html", "setup.py", "SHA256SUMS", *setup.CHECKS} <= set(z.namelist())
        for line in z.read("SHA256SUMS").decode().splitlines():
            pin, name = line.split("  ", 1)
            assert sha256(z.read(name)).hexdigest() == pin
    file.write_bytes(b"truncated")
    with pytest.raises(ValueError):
        builder.make(root, file, check=True)


def test_repack_uses_only_pinned_kit_and_preserves_original(folder, monkeypatch):
    dest = folder / builder.NAME
    previous = folder.parent / builder.NAME
    builder.make(folder.parent, previous, check=False)
    with ZipFile(previous, "a") as archive:
        archive.writestr("other/private-data.txt", b"excluded")
    original = previous.read_bytes()
    monkeypatch.setattr(builder, "PREVIOUS_SETUP", sha256(original).hexdigest())
    pin = builder.make(previous, dest, check=False, from_kit=True)
    assert pin == builder.make(folder.parent, dest, check=True)
    assert previous.read_bytes() == original
    previous.write_bytes(original + b"bad")
    with pytest.raises(ValueError):
        builder.make(previous, dest, check=True, from_kit=True)

