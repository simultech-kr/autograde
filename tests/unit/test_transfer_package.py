"""Test the Ubuntu transfer package with temporary media only, never a live server."""
from hashlib import sha256
from io import BytesIO
import json
import subprocess
import sys
import tarfile
from zipfile import ZipFile

import pytest

pytest.importorskip("pwd", reason="Ubuntu service checks require POSIX")

from scripts import build_transfer_check as kit, build_ubuntu_boot as boot


@pytest.fixture
def root(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    # Keep the real helper modules, but never invoke a transfer or need a server.
    entry = base / "transfer_check.py"
    entry.write_bytes(b"import portal_boot, reboot_check, relocation, transfer_content\n"
                      b"assert portal_boot.MANIFESTS == reboot_check.MANIFESTS\n"
                      b"assert transfer_content.SYNTHETIC\n"
                      b"print(len(portal_boot.MANIFESTS), relocation.Stop.__name__)\n")
    monkeypatch.setitem(kit.SOURCES, "__main__.py", entry)
    content = base / "transfer_content.py"
    content.write_bytes(b"SYNTHETIC = True\n")
    monkeypatch.setitem(kit.SOURCES, "transfer_content.py", content)
    guide = base / "ubuntu-transfer.md"
    guide.write_bytes("교체 서버 검사\r\npython3.12 -ISB Autograde-Transfer.pyz\r\n".encode())
    monkeypatch.setattr(kit, "DOC", guide)
    return base


@pytest.fixture
def media(root, monkeypatch):
    # Exercise the real boot release verifier against four synthetic pinned archives.
    inventory, manifests = {}, {}
    for release in boot.MEDIA:
        folder = root / release
        folder.mkdir()
        pins = []
        for edition in ("standard", "google"):
            content = (release + edition).encode()
            manifest = json.dumps({"example": sha256(content).hexdigest()}).encode()
            manifests[sha256(manifest).hexdigest()] = (release, edition)
            stream = BytesIO()
            with tarfile.open(fileobj=stream, mode="w:gz") as tar:
                for name, data in (("example", content), (".autograde-source-manifest.json", manifest)):
                    item = tarfile.TarInfo("app/source/" + name)
                    item.size = len(data)
                    tar.addfile(item, BytesIO(data))
            path = folder / f"Autograde-Portal-{edition}.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr(edition + ".tar.gz", stream.getvalue())
            pins.append(sha256(path.read_bytes()).hexdigest())
        inventory[release] = (release, *pins)
    monkeypatch.setattr(boot, "MEDIA", inventory)
    monkeypatch.setattr(boot.boot, "MANIFESTS", manifests)
    return root


def test_deterministic_standalone_zipapp_imports_in_isolated_mode(root):
    assert kit.TOOL == "Autograde-Transfer.pyz"
    program = kit.tool()
    assert kit.tool() == program
    with ZipFile(BytesIO(program)) as archive:
        assert archive.namelist() == ["__main__.py", "portal_boot.py", "reboot_check.py",
                                      "relocation.py", "transfer_content.py"]
        for name, path in kit.SOURCES.items():
            assert archive.read(name) == path.read_bytes()
    executable = root / kit.TOOL
    executable.write_bytes(program)
    (root / "portal_boot.py").write_bytes(b"raise RuntimeError('foreign module')")
    result = subprocess.run([sys.executable, "-ISB", executable.name], cwd=root, capture_output=True,
                            check=True, timeout=15)
    assert result.stdout == b"4 Stop\n"


def test_cli_reproduces_exact_guide_folder_zip_and_hashes(media, monkeypatch, capsys):
    folder, bundle = media / "kit", media / "Autograde-Ubuntu-Transfer.zip"
    monkeypatch.chdir(media)
    for operation in ("--output", "--verify"):
        monkeypatch.setattr(sys, "argv", ["builder", "--media", ".", operation, folder.name, "--zip", bundle.name])
        kit.main()
        assert capsys.readouterr().out == sha256((folder / "SHA256SUMS").read_bytes()).hexdigest() + "  SHA256SUMS\n"
    expected = {kit.TOOL: kit.tool(), "README.md": kit.DOC.read_bytes()}
    expected["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                      for name, raw in sorted(expected.items())).encode()
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == expected
    assert kit.package(expected) == bundle.read_bytes()
    with ZipFile(bundle) as archive:
        assert archive.namelist() == ["Autograde-Ubuntu-Transfer/" + key for key in sorted(expected)]
        for item in archive.infolist():
            assert item.external_attr >> 16 == 0o100600 and item.date_time == (1980, 1, 1, 0, 0, 0)
            assert archive.read(item) == expected[item.filename.split("/")[1]]


@pytest.mark.parametrize("release", tuple(boot.MEDIA))
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_each_server_archive_is_required_for_publication_and_recheck(media, release, edition):
    existing, new = media / "existing", media / "new"
    kit.publish(media, existing, verify=False)
    (media / release / f"Autograde-Portal-{edition}.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="portal ZIP"):
        kit.publish(media, new, verify=False)
    with pytest.raises(ValueError, match="portal ZIP"):
        kit.publish(media, existing, verify=True)
    assert not new.exists()


@pytest.mark.parametrize("change", ["extra", "directory", "program", "guide", "sums", "zip", "symlink"])
def test_verification_rejects_unexpected_or_modified_delivery_without_repair(media, change):
    folder, bundle = media / "kit", media / "Autograde-Ubuntu-Transfer.zip"
    kit.publish(media, folder, verify=False, bundle=bundle)
    if change == "directory":
        (folder / "scratch").mkdir()
    elif change == "symlink":
        (folder / "README.md").unlink()
        (folder / "README.md").symlink_to(kit.DOC)
    else:
        changed = {"extra": folder / "scratch", "program": folder / kit.TOOL, "guide": folder / "README.md",
                   "sums": folder / "SHA256SUMS", "zip": bundle}[change]
        changed.write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.publish(media, folder, verify=True, bundle=bundle)
    with pytest.raises(FileExistsError):
        kit.publish(media, folder, verify=False)
    if change == "directory":
        assert (folder / "scratch").is_dir()
    elif change == "symlink":
        assert (folder / "README.md").is_symlink()
    else:
        assert changed.read_bytes() == b"changed"


def test_existing_or_embedded_zip_is_refused_before_creating_folder(media):
    folder, bundle = media / "kit", media / "Autograde-Ubuntu-Transfer.zip"
    bundle.write_bytes(b"preserve")
    for target in (bundle, folder / bundle.name):
        with pytest.raises(ValueError):
            kit.publish(media, folder, verify=False, bundle=target)
        assert not folder.exists()
    assert bundle.read_bytes() == b"preserve"
