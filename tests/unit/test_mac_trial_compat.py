"""Synthetic Mach-O fixtures exercise the release check on non-Mac hosts too."""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from struct import pack
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.mac_trial_compat import audit_member, audit_payload, audit_tree, inspect_macho
finally:
    sys.path.pop(0)


ARM64 = 0x0100000C
X64 = 0x01000007
SDK = 27 << 16


def thin(version=15 << 16, *, cpu=ARM64, order="<", legacy=False, platform=1, raw=None):
    if raw is not None:
        commands = raw
    elif legacy:
        commands = pack(order + "4I", 0x24, 16, version, SDK)
    else:
        commands = pack(order + "8I", 0x32, 32, platform, version, SDK, 1, 3, 1)
    return pack(order + "8I", 0xFEEDFACF, cpu, 0, 6, 1, len(commands), 0, 0) + commands


def payload(embedded):
    wheel, package = BytesIO(), BytesIO()
    with ZipFile(wheel, "w") as inner:
        inner.writestr("playwright/driver/node", embedded)
    with ZipFile(package, "w") as outer:
        outer.writestr(".local/nginx/bin/nginx", thin())
        outer.writestr("wheels/driver.whl", wheel.getvalue())
    return ZipFile(package)


def test_macos_floor_also_covers_binaries_inside_wheels():
    with payload(thin(13 << 16 | 5 << 8)) as archive:
        assert audit_payload(archive, archive.namelist()) == {
            ".local/nginx/bin/nginx": "15.0", "wheels/driver.whl!playwright/driver/node": "13.5",
        }
    with payload(thin(15 << 16 | 1)) as archive, pytest.raises(ValueError, match="node"):
        audit_payload(archive, archive.namelist())


def universal(slices, *, order=">", wide=False):
    table = pack(order + "2I", 0xCAFEBABF if wide else 0xCAFEBABE, len(slices))
    offset = 8 + len(slices) * (32 if wide else 20)
    for cpu, content in slices:
        args = (cpu, 0, offset, len(content), 0)
        table += pack(order + ("IIQQI4x" if wide else "5I"), *args)
        offset += len(content)
    return table + b"".join(content for _, content in slices)


@pytest.mark.parametrize("data", [
    b"", b"PK\x03\x04", b"#!/bin/sh\n", b"\x7fELF", b"!<arch>\n",
    bytes.fromhex("cafebabe0000003d00010a"), bytes.fromhex("cafebabeffff004100010a"),
])
def test_skip_non_macho_including_java_bytecode(data):
    assert inspect_macho(data) is None
    assert audit_member("readme", data) is None


def test_archive_rejection_names_only_the_binary():
    assert audit_member("app/lib.so", thin()) == "15.0"
    for path in ("/private/home/lib.so", r"C:\private\home\lib.so"):
        for data in (thin(0x0F0001), thin()[:-1], thin(cpu=X64)):
            with pytest.raises(ValueError, match="lib.so") as error:
                audit_member(path, data)
            assert "private" not in str(error.value)


@pytest.mark.parametrize("order", [">", "<"])
@pytest.mark.parametrize("legacy", [False, True])
def test_uses_minimum_instead_of_the_sdk(order, legacy):
    assert inspect_macho(thin(order=order, legacy=legacy)) == "15.0"
    assert inspect_macho(thin(0x0D0500, order=order, legacy=legacy)) == "13.5"
    assert inspect_macho(thin(0x0F0001, order=order, legacy=legacy)) == "15.0.1"


@pytest.mark.parametrize("order", [">", "<"])
@pytest.mark.parametrize("wide", [False, True])
def test_fat_slices_independent_of_table_width_or_byte_order(order, wide):
    slices = [(X64, thin(SDK, cpu=X64)), (ARM64, thin(0x0E0100))]
    for entries in (slices, slices[::-1]):
        assert inspect_macho(universal(entries, order=order, wide=wide)) == "14.1"


@pytest.mark.parametrize("data", [
    thin(cpu=X64), universal([(X64, thin(cpu=X64))]), universal([(ARM64, thin(cpu=X64))]),
    b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", thin()[:-1], universal([(ARM64, thin())])[:-1],
    pack(">II", 0xCAFEBABF, 0), pack(">II", 0xCAFEBABE, 50000),
    pack(">7I", 0xCAFEBABE, 1, ARM64, 0, 0, 64, 0) + thin(),
    thin(0), thin(platform=2), thin(platform=6), thin(raw=b""), thin(raw=pack("<II", 0x1B, 8)),
    thin(raw=pack("<II", 0x24, 0)), thin(raw=pack("<II", 0x32, 8)),
    thin(raw=pack("<6I", 0x32, 24, 1, 14 << 16, SDK, 2)),
    thin(raw=pack("<4I", 0x24, 16, 14 << 16, SDK) + b"extra"),
])
def test_no_malformed_unsupported_or_unversioned_binary_passes(data):
    with pytest.raises(ValueError):
        inspect_macho(data)


def test_tree_checks_extensionless_tools_and_nested_modules_without_leaking_host_paths(tmp_path):
    root = tmp_path / "faculty"
    module = root / ".local/versions/renderer.node"
    module.parent.mkdir(parents=True)
    module.write_bytes(thin(0x0F0001))
    (root / "nginx").write_bytes(thin(0x0D0500))
    (root / "notes").write_text("not a binary")
    with pytest.raises(ValueError, match=r"renderer.node.*15\.0\.1") as error:
        audit_tree(root)
    assert str(tmp_path) not in str(error.value)
    assert audit_tree(root, "15.0.1") == {".local/versions/renderer.node": "15.0.1", "nginx": "13.5"}
    module.write_bytes(thin(cpu=X64))
    with pytest.raises(ValueError, match="renderer.node") as error:
        audit_tree(root)
    assert str(tmp_path) not in str(error.value)


def test_tree_ignores_linked_files_and_subdirectories(tmp_path):
    outside = tmp_path / "private"
    outside.mkdir()
    invalid = outside / "unsupported"
    invalid.write_bytes(thin(SDK))
    root = tmp_path / "install"
    root.mkdir()
    try:
        (root / "linked").symlink_to(invalid)
        (root / "linked-dir").symlink_to(outside, target_is_directory=True)
        (root / "cycle").symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks is unavailable on this host")
    assert audit_tree(root) == {}


@pytest.mark.parametrize("minimum", ["", "15.x", "15.256", "15.0.1.0", "0.0", None])
def test_invalid_target_refused_even_without_binaries(tmp_path, minimum):
    with pytest.raises(ValueError):
        audit_tree(tmp_path, minimum)
