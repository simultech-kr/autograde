"""The R10.49.19 preparation wrapper must keep the reviewed R18 inputs immutable."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import runpy
import sys
from zipfile import ZipFile

import pytest

from test_institution_setup import package, zipped

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import build_vendor_setup as vendor
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac or Ubuntu institutional edition")


@pytest.fixture
def release(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "기관 검증 (전산실)"
    folder.mkdir()
    files = {
        "README.md": (ROOT / "docs/operations/python-r1049-19.md").read_bytes(),
        "OFFLINE.md": (ROOT / "docs/operations/python-offline-r1049-19.md").read_bytes(),
        "SHA256SUMS": b"approved archive",
        "UPDATE.md": b"INSTALL.md R10.49.18 R10.49.19 upgrade-plan backup",
        **{"inventory/" + name: b"Notices and changes" for name in vendor.setup.OFFLINE},
    }
    for edition in vendor.KITS:
        body = package(edition)
        files[f"{edition}/{vendor.setup.PACKAGE}.tar.gz"] = body
        monkeypatch.setitem(vendor.KITS, edition, sha256(body).hexdigest())
    for name in vendor.CHECKS:
        raw = zipped(files) if name == vendor.SERVER else name.encode()
        (folder / name).write_bytes(raw)
        monkeypatch.setitem(vendor.CHECKS, name, sha256(raw).hexdigest())
    return folder


def test_operator_archive_is_deterministic_and_preserves_reviewed_inputs(release, tmp_path):
    path = tmp_path / vendor.NAME
    digest = vendor.make(release, path)
    assert path.stat().st_mode & 0o777 == 0o600
    assert vendor.make(release, path, check=True) == digest == sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        vendor.make(release, path)
    with ZipFile(path) as archive:
        assert set(archive.namelist()) == set(vendor.CHECKS) | {"START.html", "setup.py", "SHA256SUMS", "README.md"}
        for name in vendor.CHECKS:
            assert archive.read(name) == (release / name).read_bytes()
        assert archive.read("SHA256SUMS").decode() == "".join(
            f"{sha256(archive.read(name)).hexdigest()}  {name}\n"
            for name in sorted(archive.namelist()) if name != "SHA256SUMS")
        for name in ("README.md", "START.html"):
            text = archive.read(name).decode()
            for phrase in ("server/INSTALL.md", "server/UPDATE.md", "신규 설치", "기존 서버 갱신", vendor.RELEASE):
                assert phrase in text
            assert "R10.49.17" not in text
        page = archive.read("START.html").decode()
        assert page.count(vendor.NAME) == 2 and page.count(vendor.SERVER) == 1
        for tag in ("script", "style"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert ("'sha256-" + b64encode(sha256(code.encode()).digest()).decode() + "'") in page
    assert vendor.setup.RELEASE == "R10.49.18"
    assert vendor.SERVER not in vendor.setup.CHECKS
    assert vendor.previous.NAME == "Autograde-Python-Setup-R10.49.18.zip"
    path.write_bytes(path.read_bytes() + b"incorrect")
    with pytest.raises(ValueError, match="원본"):
        vendor.make(release, path, check=True)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("target", ["macos-arm64", "ubuntu-amd64"])
@pytest.mark.parametrize("offline", [False, True])
def test_packaged_wrapper_keeps_the_choice_for_the_entire_install(release, tmp_path, monkeypatch,
                                                                 edition, target, offline):
    kit = tmp_path / vendor.NAME
    vendor.make(release, kit)
    dest = tmp_path.resolve() / "수령 원본"
    with ZipFile(kit) as archive:
        archive.extractall(dest)
    installer = runpy.run_path(str(dest / "setup.py"))
    assert installer["CHECKS"] == vendor.CHECKS
    assert installer["OFFLINE"] == vendor.setup.OFFLINE
    assert installer["RELEASE"] == vendor.RELEASE
    system, arch = ("Darwin", "arm64") if target == "macos-arm64" else ("Linux", "x86_64")
    monkeypatch.setattr(installer["platform"], "system", lambda: system)
    monkeypatch.setattr(installer["platform"], "machine", lambda: arch)
    for name in installer["OFFLINE"]:
        path = dest / "offline" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(name.encode())
        monkeypatch.setitem(installer["OFFLINE"], name, sha256(name.encode()).hexdigest())
    args = dict(edition=edition, target=target, offline=offline)
    run = installer["run"]
    run(dest, **args, prepare=False)
    server = dest / "server"
    assert not server.exists()
    run(dest, **args, prepare=True)
    guide = (server / "INSTALL.md").read_text()
    assert f"\nedition={edition}\n" in guide and "tar -xzf" not in guide
    assert ("Web-Class.pyz --run" in guide) == (target == "macos-arm64")
    assert ("Autograde-Ubuntu.pyz\" --edition" in guide) == (target == "ubuntu-amd64")
    assert "R10.49.18" in (server / "UPDATE.md").read_text()
    other = "standard" if edition == "google" else "google"
    for bad in (dict(args, edition=other), dict(args, offline=not offline)):
        with pytest.raises(ValueError, match="INSTALL.md"):
            run(dest, **bad, prepare=False, install=True)
    update = server / "UPDATE.md"
    original = update.read_bytes()
    update.write_bytes(b"changed guide")
    with pytest.raises(ValueError, match="UPDATE.md"):
        run(dest, **args, prepare=False, install=True)
    assert not (server / "installation").exists()
    update.write_bytes(original)
    run(dest, **args, prepare=False, install=True)
    assert (server / "installation" / vendor.setup.PACKAGE / "START-HERE.md").read_text() == edition
    with pytest.raises(ValueError, match="기존 파일"):
        run(dest, **args, prepare=False, install=True)


@pytest.mark.parametrize("name", list(vendor.CHECKS))
@pytest.mark.parametrize("damage", ["changed", "missing", "link", "hardlink"])
def test_invalid_source_never_publishes_an_operator_zip(release, tmp_path, name, damage):
    path = release / name
    if damage == "changed":
        path.write_bytes(path.read_bytes() + b"unreviewed")
    elif damage == "missing":
        path.unlink()
    elif damage == "link":
        path.symlink_to(path.rename(path.with_suffix(".bin")))
    else:
        os.link(path, release / "extra")
    with pytest.raises(ValueError, match="R10.49.19"):
        vendor.make(release, tmp_path / vendor.NAME)
    assert not (tmp_path / vendor.NAME).exists()


@pytest.mark.parametrize("name", list(vendor.TEMPLATES))
def test_unreviewed_template_is_rejected(release, tmp_path, monkeypatch, name):
    monkeypatch.setitem(vendor.TEMPLATES, name, "0" * 64)
    with pytest.raises(ValueError):
        vendor.make(release, tmp_path / vendor.NAME)
    assert not (tmp_path / vendor.NAME).exists()


@pytest.mark.parametrize("key", ["README.md", "UPDATE.md", "OFFLINE.md", "inventory/google/ubuntu-amd64.zip",
                                 "standard/Autograde-Institution-Python.tar.gz"])
def test_missing_guide_or_conflicting_install_kit_is_rejected_even_if_container_is_pinned(
        release, tmp_path, monkeypatch, key):
    path = release / vendor.SERVER
    with ZipFile(BytesIO(path.read_bytes())) as archive:
        items = {name: archive.read(name) for name in archive.namelist()}
    if key in ("OFFLINE.md", "inventory/google/ubuntu-amd64.zip"):
        items.pop(key)
    else:
        items[key] = b"wrong edition"
    raw = zipped(items)
    path.write_bytes(raw)
    monkeypatch.setitem(vendor.CHECKS, vendor.SERVER, sha256(raw).hexdigest())
    with pytest.raises(ValueError):
        vendor.make(release, tmp_path / vendor.NAME)
    assert not (tmp_path / vendor.NAME).exists()


def test_builder_cli_checks_without_replacing_the_supplied_file(release, tmp_path, capsys):
    out = tmp_path / vendor.NAME
    args = ["--release-dir", str(release)]
    vendor.main([*args, "--output", str(out)])
    message = capsys.readouterr().out
    assert message.split() == [sha256(out.read_bytes()).hexdigest(), vendor.NAME]
    info = out.stat()
    vendor.main([*args, "--check", str(out)])
    assert capsys.readouterr().out == message
    assert out.stat().st_ino == info.st_ino and out.stat().st_mtime_ns == info.st_mtime_ns
    out.write_bytes(b"changed by operator")
    with pytest.raises(SystemExit, match="2"):
        vendor.main([*args, "--check", str(out)])
    assert out.read_bytes() == b"changed by operator"


@pytest.mark.parametrize("alias", ["source", "destination"])
def test_linked_build_paths_must_not_redirect_reads_or_publication(release, tmp_path, alias):
    folder = tmp_path / "alias"
    folder.symlink_to(release, target_is_directory=True)
    with pytest.raises(ValueError, match="실제 경로"):
        if alias == "source":
            vendor.make(folder, tmp_path / vendor.NAME)
        else:
            vendor.make(release, folder / vendor.NAME)
    assert not (release / vendor.NAME).exists() and not (tmp_path / vendor.NAME).exists()
