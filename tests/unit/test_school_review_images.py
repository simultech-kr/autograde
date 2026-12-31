"""Check the boundary between native observations and package declarations."""
from hashlib import sha256
from io import BytesIO
import json
from struct import pack_into
import sys
import tarfile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School media readers use POSIX filesystem checks.", allow_module_level=True)

from scripts.school_review import images


def _tar(name, text):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as stream:
        info = tarfile.TarInfo("archive/" + name)
        info.size = len(text)
        stream.addfile(info, BytesIO(text))
    return buf.getvalue()


MARKER = b"Distinct error information for this component"
BLOB = b"\0" + MARKER + b"\0"
SOURCE = b'const char* message = "' + MARKER + b'";'


def test_marker_examples_are_hashed_and_scoped_by_target():
    matches = images._matches({"one": BLOB + BLOB, "two": b"\0extra" + BLOB[1:]},
                              [("lib", _tar("src/image.cc", SOURCE))])
    assert matches == {("one", "lib"): [dict(path="src/image.cc", sha256=sha256(MARKER).hexdigest())]}
    assert MARKER not in json.dumps(matches["one", "lib"]).encode()


@pytest.mark.parametrize("path", ["src/driver.js", "tests/app.c", "vendor/sample.rs", "example/demo.h"])
def test_ignore_noncode_and_auxiliary_trees(path):
    assert not images._matches({"one": BLOB}, [("lib", _tar(path, SOURCE))])


def test_duplicate_marker_in_two_projects_yields_no_attribution():
    assert not images._matches({"one": BLOB}, [("a", _tar("one.c", SOURCE)), ("b", _tar("two.c", SOURCE))])


@pytest.mark.parametrize("path", ["../x.c", "x//y.h", "x\\y.c", "/absolute.cc"])
def test_never_expose_unexpected_marker_paths(path):
    with pytest.raises(ValueError):
        images._matches({"one": BLOB}, [("lib", _tar(path, SOURCE))])


@pytest.mark.parametrize("target", ["ubuntu-arm64", "macos-arm64", "ubuntu-amd64"])
def test_ambiguous_numbers_and_recipe_conditions(target):
    keys = ("proxy-libintl", "highway", "zlib-ng", "nsgif-release", "png")
    sources = {key: dict(notice_name=key, declared_version=version)
               for key, version in zip(keys, ("0.5", "1.4.0", "2.3.3", None, "1.6.58"))}
    fake = b"\0GLIBC_2.3.3\0libpng version 1.6.589\n\0nsgif_create\0"
    highway, nsgif, png, proxy, zlib = images._rows(target, fake, set(), {}, "", sources)
    assert proxy["recipe_selected"] is (target == "macos-arm64")
    assert highway["recipe_selected"] is None and nsgif["recipe_selected"] is None
    assert not zlib["tagged_version"] and not png["tagged_version"]
    assert nsgif["version"] is None and not nsgif["defined_symbols"]
    rows = images._rows(target, b" zlib-ng 2.3.3\0libpng version 1.6.58\n", {"nsgif_data_scan"},
                        {}, "", sources)
    assert rows[2]["tagged_version"] and rows[4]["tagged_version"]
    assert rows[1]["defined_symbols"] == ["nsgif_data_scan"] and not rows[1]["tagged_version"]


def test_mach_definitions_ignore_undefined_names_debug_records_and_strings():
    blob = bytearray(256)
    pack_into("<I", blob, 16, 1)
    pack_into("<IIIIII", blob, 32, 2, 24, 56, 3, 128, 128)
    for i, flags in enumerate((0x0f, 0x01, 0xef)):
        pack_into("<IBBHQ", blob, 56 + i*16, 1 + i*24, flags, 1, 0, 481)
    for i, text in enumerate((b"_nsgif_create", b"_nsgif_data_scan", b"_vips_version", b"_unused")):
        start = 129 + i*24
        blob[start:start+len(text)] = text
    assert list(images._definitions(bytes(blob), True)) == ["nsgif_create"]


def test_elf_definitions_ignore_imports_and_nonfunction_symbols():
    blob = bytearray(512)
    pack_into("<Q", blob, 40, 64)
    pack_into("<H", blob, 60, 3)
    pack_into("<IIQQQQIIQQ", blob, 128, 0, 11, 0, 0, 256, 72, 2, 0, 0, 24)
    pack_into("<IIQQQQIIQQ", blob, 192, 0, 3, 0, 0, 352, 120, 0, 0, 0, 0)
    for i, (info, section) in enumerate(((0x12, 1), (0x12, 0), (0x11, 1))):
        pack_into("<IBBHQQ", blob, 256 + i*24, 1 + i*24, info, 0, section, 123, 10)
    for i, text in enumerate((b"vips_version", b"vips_version_string", b"nsgif_data_scan")):
        start = 353 + i*24
        blob[start:start+len(text)] = text
    assert list(images._definitions(bytes(blob), False)) == ["vips_version"]


@pytest.mark.parametrize("change", ["none", "edition", "core", "binding", "version"])
def test_edition_and_artifact_mismatch_requires_recheck(monkeypatch, change):
    target = "macos-arm64"
    package = "@img/sharp-libvips-darwin-arm64"
    binding = "@img/sharp-darwin-arm64"
    pinned = dict(sha256={package: "p", binding: "b"}, binary_sha256=sha256(b"core").hexdigest(),
                  binding_sha256=sha256(b"addon").hexdigest())
    inv = dict(packages={pin: dict(name=name, sha256=pin) for name, pin in pinned["sha256"].items()},
               profiles={ed + "-" + target: ed for ed in ("standard", "google")})
    info = dict(native="lib", package=package, native_sha256=pinned["binary_sha256"], version="1.3.4")

    def read(_, edition, row):
        if edition == "google" and change == "edition":
            return b"alternative"
        return row["sha256"].encode()

    def unpack(raw):
        if raw == b"p":
            return {"lib": b"core" if change != "core" else b"other"}
        deps = {package: "1.3.4" if change != "version" else "1.3.5"}
        return {"package.json": json.dumps(dict(optionalDependencies=deps)),
                "x.node": b"addon" if change != "binding" else b"other"}

    monkeypatch.setattr(images.school.vips_inventory, "_tarball", read)
    monkeypatch.setattr(images, "_tar", unpack)
    if change == "none":
        assert images._artifacts(None, inv, target, info, pinned) == (b"core", b"addon")
    else:
        with pytest.raises(ValueError):
            images._artifacts(None, inv, target, info, pinned)
