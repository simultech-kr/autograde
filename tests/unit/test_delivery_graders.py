"""Test the distribution review on synthetic CPU-specific images without Docker."""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import stat
import zipfile

import pytest


HERE = Path(__file__).resolve().parent
MODULE = runpy.run_path(str(HERE.parents[1] / "scripts/delivery_graders.py"))
inspect_graders = MODULE["inspect_graders"]
synthetic_builder = runpy.run_path(str(HERE / "test_build_python_runtime.py"))["synthetic_builder"]
PRESENTER = MODULE["PRESENTER_IMAGE"]
ARM = "Autograde-Python-Grader-linux-arm64.pyz"
AMD = "Autograde-Python-Grader-linux-amd64.pyz"


def _pack(items):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name, value in items.items():
            package.writestr(name, value)
    return data.getvalue()


def _inspect(presenter, institution, **options):
    with zipfile.ZipFile(io.BytesIO(_pack(presenter))) as offline, \
            zipfile.ZipFile(io.BytesIO(_pack(institution))) as package:
        return inspect_graders(offline, package, **options)


@pytest.fixture
def kits(tmp_path, monkeypatch):
    institution, presenter = {}, {}
    for arch, filename in (("arm64", ARM), ("amd64", AMD)):
        build, _, reference = synthetic_builder(arch)
        builder = build.__globals__
        source = tmp_path / "source.tar"
        source.write_bytes(reference)
        output = tmp_path / filename
        result = build(source, arch, output)
        monkeypatch.setitem(MODULE["GRADERS"], filename, result["sha256"])
        monkeypatch.setitem(MODULE["BUILDER"]["PINS"], arch, builder["PINS"][arch])
        institution[filename] = output.read_bytes()
        if arch == "arm64":
            presenter[PRESENTER] = reference
    return presenter, institution


def test_shipped_inventory_keeps_original_paths_and_bytes_without_executables(kits):
    report, files = _inspect(*kits)
    assert report["presenter_matches_arm64"] is True
    assert [item["arch"] for item in report["images"]] == ["arm64", "amd64"]
    assert len(files) == 8
    for image in report["images"]:
        root = f"notices/graders/{image['arch']}/"
        assert image["inventory_path"] == root + "inventory.json"
        assert image["sha256"] == sha256(kits[1][image["path"]]).hexdigest()
        assert image["missing_notices"] == []
        assert image["debian_package_count"] == image["pip_vendored_count"] == 1
        assert image["notice_count"] == 3
        with zipfile.ZipFile(io.BytesIO(kits[1][image["path"]])) as original:
            assert files[image["inventory_path"]] == original.read("inventory.json")
            catalog = json.loads(files[image["inventory_path"]])
            assert image["notices"] == sorted(root + name for name in catalog["notices"])
            for path, digest in catalog["notices"].items():
                assert files[root + path] == original.read(path)
                assert sha256(files[root + path]).hexdigest() == digest


def test_grade_image_pins_are_scoped_to_the_selected_release(kits, monkeypatch):
    # The R8.9 fixture's pins must not silently become R9.0 pins, even though
    # both official deliveries currently have the same two images.
    with pytest.raises(ValueError, match="Unreviewed"):
        _inspect(*kits, release="R9.0")
    with pytest.raises(ValueError, match="Unsupported grader"):
        _inspect(*kits, release="R9.1")
    for path in (ARM, AMD):
        monkeypatch.setitem(MODULE["EVALUATION_FILES"]["R9.0"], path, MODULE["GRADERS"][path])
    assert _inspect(*kits, release="R9.0") == _inspect(*kits)


@pytest.mark.parametrize("defect", [
    "presenter", "alias", "link", "missing", "swapped", "modified", "limit",
])
def test_refuses_incomplete_ambiguous_or_mismatched_delivery(kits, monkeypatch, defect):
    presenter, institution = kits
    if defect == "presenter":
        presenter[PRESENTER] = b"a different image"
    elif defect == "alias":
        institution["./" + ARM.upper()] = institution[ARM]
    elif defect == "link":
        link = zipfile.ZipInfo(PRESENTER)
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        presenter[link] = presenter.pop(PRESENTER)
    elif defect == "missing":
        del institution[AMD]
    elif defect == "swapped":
        institution[ARM], institution[AMD] = institution[AMD], institution[ARM]
    elif defect == "modified":
        institution[AMD] += b"unapproved"
    else:
        monkeypatch.setitem(inspect_graders.__globals__, "MAX_GRADER", 100)
    with pytest.raises(ValueError):
        _inspect(presenter, institution)


@pytest.mark.parametrize("defect", [
    "manifest", "wrong-arch", "altered", "forged-index", "missing", "extra", "unsafe", "malformed",
])
def test_rechecks_image_inventory_and_texts_even_after_pyz_is_repinned(kits, defect):
    presenter, institution = kits
    with zipfile.ZipFile(io.BytesIO(institution[AMD])) as original:
        items = {name: original.read(name) for name in original.namelist()}
    path = "notices/debian/tiny.txt"
    catalog = json.loads(items["inventory.json"])
    if defect == "manifest":
        catalog["manifest_sha256"] = "0" * 64
    elif defect == "wrong-arch":
        items["python.tar"] = presenter[PRESENTER]
    elif defect in ("altered", "forged-index"):
        items[path] += b"footnote"
        if defect == "forged-index":
            catalog["notices"][path] = sha256(items[path]).hexdigest()
    elif defect == "missing":
        del items[path]
    elif defect == "extra":
        items["notices/debian/extra.txt"] = b"unexpected"
    elif defect == "unsafe":
        items["../tiny.txt"] = items.pop(path)
    items["inventory.json"] = MODULE["BUILDER"]["encode"](catalog) + b"\n"
    institution[AMD] = _pack(items) if defect != "malformed" else b"invalid"
    MODULE["GRADERS"][AMD] = sha256(institution[AMD]).hexdigest()
    with pytest.raises(ValueError):
        _inspect(presenter, institution)
