"""Regression tests for the local evidence checks. No Docker or network required."""

import json
import shutil
from io import BytesIO
from pathlib import Path
from tarfile import TarInfo
from tarfile import open as open_tar

import pytest

from scripts.portal_provenance import image_packages as image


def fixture(*items):
    raw = BytesIO()
    with open_tar(fileobj=raw, mode="w:gz") as archive:
        for key, data in items:
            header = TarInfo("example/" + key)
            header.size = len(data)
            archive.addfile(header, BytesIO(data))
    return raw.getvalue()


@pytest.mark.parametrize("mutate", ["symlink", "long", "changed"])
def test_inspect_rejects_untrusted_input(tmp_path, mutate):
    body = b"source"
    original = tmp_path / "source"
    original.write_bytes(body)
    current = tmp_path / "current"
    if mutate == "symlink":
        current.symlink_to(original)
    else:
        current.write_bytes(body + b"!" if mutate == "long" else b"Source")
    with pytest.raises(ValueError):
        image.read(current, image.digest(body), len(body))


@pytest.mark.parametrize("name", ["../foo", "/x", ".git/file", "a/../../thing", "a/b c"])
def test_prevents_path_escape(name):
    with pytest.raises(ValueError):
        image.apply_patch(b"", {name: b"keep"})


@pytest.mark.skipif(shutil.which("git") is None, reason="requires git apply")
def test_patch_rejects_divergent_original_and_preserves_terminator_note():
    patch = b"--- a/test.txt\n+++ b/test.txt\n@@ -1 +1 @@\n-before\n+after"
    result = image.apply_patch(patch, {"test.txt": b"before\n"})
    assert result["files"]["test.txt"]["after"] == image.digest(b"after\n")
    assert result["added_final_lf_for_git"]
    with pytest.raises(ValueError):
        image.apply_patch(patch, {"test.txt": b"wrong\n"})


@pytest.mark.parametrize("items", [[("COPYING", b"1"), ("COPYING", b"2")], [("not-a-licence", b"x")]])
def test_requires_nonduplicated_notices(items):
    with pytest.raises(ValueError):
        image.inventory(fixture(*items), "webp", None)


def test_gif_no_partial_sources():
    raw = fixture(("COPYING", b"1"), ("src/gif.c", b"gif"))
    with pytest.raises(ValueError):
        image.inventory(raw, "nsgif-release", None)


@pytest.mark.parametrize(
    "field,bad",
    [
        ("cpu", "x64"),
        ("gif_input", 1),
        ("gif_output", False),
        ("node", "v26.0.0"),
        ("real", ["/tmp/run/shadow/lib.so"]),
        ("sha256", ["changed"]),
        ("version", {"semver": "8.18.7", "isGlobal": True, "isWasm": False}),
        ("version", {"semver": "8.18.7", "isGlobal": False, "isWasm": True}),
    ],
)
def test_wrong_runtime_dependency_rejected(field, bad):
    data = {
        "real": ["/tmp/run/lib.so"],
        "sha256": ["pin"],
        "version": {"semver": "8.18.7", "isGlobal": False, "isWasm": False},
        "node": "v26.15.1",
        "cpu": "arm64",
        "gif_input": True,
        "gif_output": True,
    }
    image.validate_load(data, "ubuntu-arm64", "lib.so", "pin")
    with pytest.raises(ValueError):
        image.validate_load({**data, field: bad}, "ubuntu-arm64", "lib.so", "pin")


def test_release_and_sources_are_individually_bound():
    report = json.loads(
        (
            Path(__file__).resolve().parents[2] / "docs/testing/assets/provenance56/image/report.json"
        ).read_text()
    )
    assert report["inputs"] == image.inputs() and report["index_sha256"] == image.INDEX
    assert not report["original_build_reproduced"] and not report["redistribution_approved"]
    assert len({r["id"] for r in report["cases"]}) == 4
    assert len(report["inputs"]) == 35
    libs = report["library_sources"]
    assert len(libs) == 29 and len({x["notice_name"] for x in libs.values()}) == 29
    assert sum(len(row["notice_candidates"]) for row in libs.values()) == 46
    assert libs["vips"]["gif_inputs"] == libs["nsgif-release"]["gif_inputs"]
    assert libs["nsgif-release"]["declared_version"] is None
    assert len(libs["vips"]["gif_inputs"]) == 5
    assert {k: v["patch"] for k, v in libs.items() if v["patch"]} == image.PATCHES
    assert sum(len(row["patch_check"]["files"]) for row in libs.values() if row["patch"]) == 23
    assert report["bundles"]["macos-arm64"]["runtime_check"] is None
    for target in image.RUNTIME:
        row = report["bundles"][target]
        check = row["runtime_check"]
        assert check["probe_sha256"] == image.digest(image.PROBE)
        assert check["runtime"] == image.RUNTIME[target] and check["environment"] == image.IMAGE
        assert check["sha256"] == [row["binary_sha256"]]
