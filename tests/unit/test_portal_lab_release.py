"""Reassemble the .49 operator ZIP and check the host-side VM selectors without booting a VM."""
from hashlib import sha256
import os
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import assemble_lab_delivery as delivery
from scripts.portal_update import lab_release, next_release


vm = SimpleNamespace(**run_path(str(delivery.ROOT / "tests/isolated/classroom_vm/fast_update.py")))
KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", delivery.ROOT.parent / "output")).resolve()
FOLDER = "Autograde-Portal-R10.49.49"
OPERATOR = FOLDER + "-Operator.zip"
OPERATOR_SHA = "8a0b977d621b7892dbb901e658583bc4d20576985e8bf2e40a5e865efd085449"
FILES = {
    "Autograde-Portal-standard.zip", "Autograde-Portal-google.zip", "Autograde-Portal-Check.zip",
    "Autograde-Portal-Lab-Proxy-R10.49.48.zip", "Autograde-Portal-Update-R10.49.49.zip",
    "START.html", "release.json", "index.html", "SHA256SUMS",
}


def digest(data):
    return sha256(data).hexdigest()


def assemble(source, dest):
    delivery.assemble(source, source / delivery.UPDATE, source / delivery.CHECK, source / delivery.PROXY, dest)


@pytest.fixture(scope="module")
def issued():
    folder = KITS / FOLDER
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (folder.exists() or (KITS / OPERATOR).exists()):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the directory containing the issued .49 delivery")
    assert {path.name for path in folder.iterdir()} == FILES
    return folder


def test_nine_file_delivery_reproduces_the_issued_operator_zip(issued, tmp_path):
    work = tmp_path.resolve()
    folder, operator = work / FOLDER, work / OPERATOR
    assemble(issued, folder)
    assert {path.name for path in folder.iterdir()} == FILES
    for name in FILES:
        assert (folder / name).read_bytes() == (issued / name).read_bytes()
    assert delivery.archive(folder, operator) == OPERATOR_SHA
    assert operator.read_bytes() == (KITS / OPERATOR).read_bytes()
    with ZipFile(operator) as archive:
        assert archive.namelist() == [f"{FOLDER}/{name}" for name in sorted(FILES)]
        assert all(info.external_attr >> 16 == 0o100600 for info in archive.infolist())


def test_landing_separates_existing_proxy_review_from_the_update():
    page = delivery.landing().decode()
    assert "기관 평가판 · R10.49.49" in page and "R10.49.48 기관 평가판" in page
    assert "R10.49.47" not in page and "{{CHECKSUMS}}" not in page
    assert "Nginx 설정은 자동으로 바뀌지 않습니다" in page
    for name in (delivery.UPDATE, delivery.CHECK, delivery.PROXY):
        assert page.count(f'download href="{name}"') == 1
    for name in FILES:
        if name.endswith(".zip"):
            assert page.count(f"{name}<code>{delivery.PINS[name]}</code>") == 1


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    work = tmp_path.resolve()
    source = work / "input"
    source.mkdir()
    pins = {}
    for name in delivery.PINS:
        data = name.encode()
        (source / name).write_bytes(data)
        pins[name] = digest(data)
    monkeypatch.setattr(delivery, "PINS", pins)
    return source, work / FOLDER, work / OPERATOR


@pytest.mark.parametrize("fault", [delivery.UPDATE, delivery.CHECK, delivery.PROXY])
def test_assembly_rejects_substitution_without_publishing_partial_folder(synthetic, fault):
    source, folder, _ = synthetic
    (source / fault).write_bytes(b"other release")
    with pytest.raises(ValueError):
        assemble(source, folder)
    assert not folder.exists()


@pytest.mark.parametrize("fault", ["extra.txt", "index.html", "SHA256SUMS", delivery.PROXY])
def test_archive_rechecks_the_complete_folder_before_creating_zip(synthetic, fault):
    source, folder, operator = synthetic
    assemble(source, folder)
    (folder / fault).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        delivery.archive(folder, operator)
    assert not operator.exists()


def test_delivery_does_not_replace_existing_outputs_or_nest_its_archive(synthetic):
    source, folder, operator = synthetic
    assemble(source, folder)
    with pytest.raises(ValueError):
        assemble(source, folder)
    with pytest.raises(ValueError):
        delivery.archive(folder, folder / OPERATOR)
    assert {path.name for path in folder.iterdir()} == FILES
    operator.write_bytes(b"reserved")
    with pytest.raises(FileExistsError):
        delivery.archive(folder, operator)
    assert operator.read_bytes() == b"reserved"


def test_vm_requires_the_reviewed_transition_for_both_editions(issued):
    path = issued / delivery.UPDATE
    pin = delivery.PINS[delivery.UPDATE]
    data, receipts = vm.portal_upgrade(path, pin, portal49=True)
    assert digest(data) == pin
    assert receipts == {
        edition: dict(before=next_release.ARCHIVES[edition], after=lab_release.ARCHIVES[edition],
                      transition="portal-r10.49.48-r10.49.49",
                      classroom_sha256="dfa735a2b2178c9e69942e9fc84d859e9737fdabf0290b77c8caa450c33acdb6",
                      maintenance_sha256="2c5c558242caf9ebd427943e488bfd43f4c01855c660110acff536e47f471514")
        for edition in ("standard", "google")
    }
    with pytest.raises(ValueError, match="archive mismatch"):
        vm.portal_upgrade(path, pin, portal48=True)


def test_vm_rejects_bad_selection_and_hash_before_reading_zip_members(tmp_path):
    path = tmp_path / "test.zip"
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="Choose one"):
        vm.portal_upgrade(path, "0" * 64, portal48=True, portal49=True)
    with pytest.raises(ValueError, match="R10.49.49"):
        vm.portal_upgrade(path, "invalid", portal49=True)
    with pytest.raises(ValueError, match="hash mismatch"):
        vm.portal_upgrade(path, "0" * 64, portal49=True)
    target = tmp_path / "input.tar"
    for options in (dict(before48=tmp_path), dict(before48=tmp_path, upgrade_sha="0" * 64, before47=tmp_path),
                    dict(before48=path, upgrade_sha="0" * 64)):
        with pytest.raises(ValueError, match="portal49-upgrade"):
            vm.inputs(target, tmp_path, path, **options)
        assert not target.exists()


@pytest.mark.parametrize("wrong", ["standard", "google"])
def test_vm_rejects_wrong_server_even_with_matching_outer_digest(tmp_path, monkeypatch, wrong):
    path = tmp_path / "test.zip"
    servers = {"standard": b"standard", "google": b"google"}
    monkeypatch.setattr(lab_release, "ARCHIVES", {name: digest(data) for name, data in servers.items()})
    with ZipFile(path, "x") as archive:
        archive.writestr("classroom.py", b"sample")
        archive.writestr("maintain.py", b"sample")
        for name, data in servers.items():
            archive.writestr(f"server/{name}.tar.gz", b"wrong" if name == wrong else data)
    with pytest.raises(ValueError, match=f"archive mismatch for {wrong}"):
        vm.portal_upgrade(path, digest(path.read_bytes()), portal49=True)
