"""Checks for the independent, read-only institutional review kits."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in {"darwin", "linux"}:
    pytest.skip("Institution media inspection uses POSIX", allow_module_level=True)

from scripts import build_portal_components as builder
from scripts.portal_components import cyclonedx as cdx, evidence
from scripts.portal_intake import catalog, intake, notices


def test_screen_binds_payload_and_content_security_policy():
    data = b'{"release":"sample","title":"</script>"}'
    page = builder.screen(data)
    assert b64encode(data) in page and data not in page
    assert sha256(data).hexdigest().encode() in page
    assert b"connect-src 'none'" in page and b"unsafe-inline" not in page
    for tag in ("style", "script"):
        block, = re.findall(f"<{tag}>(.*?)</{tag}>".encode(), page, re.S)
        assert b"sha256-" + b64encode(sha256(block).digest()) in page


def test_unknown_versions_and_notice_digests_are_not_package_metadata():
    a = cdx.Assembly(None, "sample", {})
    items = [a.library(dict(reference_id=key, name="one", version="", declared="",
                            notices=[], evidence="a"*64), "LICENSE", "notice-text", "prior-reference")
             for key in ("nested-a", "nested-b")]
    for row in items:
        assert not {"hashes", "licenses", "version"}.intersection(row)
        assert {"name": "autograde:version:source", "value": "unknown"} in row["properties"]
    doc = cdx.document("sample", "b"*64, "sample", items)
    assert doc["compositions"] == [dict(aggregate="incomplete", assemblies=["delivery", "nested-a", "nested-b"])]
    with pytest.raises(ValueError, match="중복"):
        cdx.document("sample", "b"*64, "sample", [items[0], items[0]])


def test_wrong_pin_rejected_before_reading_container(tmp_path):
    path = tmp_path.resolve() / "invalid.zip"
    path.write_bytes(b"invalid archive")
    with pytest.raises(ValueError, match="지문"):
        evidence.pinned(path, "0"*64, 500)


@pytest.mark.parametrize("fault", ["missing", "unexpected", "changed", "alias", "hardlink"])
def test_final_kit_must_be_complete_and_unmodified(tmp_path, fault):
    folder = tmp_path.resolve() / "review"
    folder.mkdir()
    path = folder / "one.txt"
    path.write_bytes(b"hello")
    expected = {"one.txt": path.read_bytes()}
    builder.check(folder, expected)
    if fault in {"missing", "alias", "hardlink"}:
        path.unlink()
    if fault in {"alias", "hardlink"}:
        other = folder.parent / "outside"
        other.write_bytes(b"hello")
        (path.symlink_to if fault == "alias" else path.hardlink_to)(other)
    elif fault == "changed":
        path.write_bytes(b"other")
    elif fault == "unexpected":
        (folder / "x").write_bytes(b"x")
    with pytest.raises(ValueError):
        builder.check(folder, expected)


def test_no_output_published_if_write_fails(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "new"
    (target.parent / (evidence.BOARD + "-corrected")).mkdir()
    monkeypatch.setattr(builder, "bundle", lambda *_: {"one.txt": b"a", "two.txt": b"b"})

    def fail(path, data):
        path.write_bytes(data)
        if path.name == "two.txt":
            raise OSError("disk full")

    monkeypatch.setattr(builder.receive, "_write", fail)
    with pytest.raises(OSError, match="disk full"):
        builder.run(target.parent, target, False)
    assert not target.exists() and not list(target.parent.glob(".ag-receive-*"))


def test_output_cannot_be_placed_in_an_input_kit(tmp_path):
    target = tmp_path.resolve()
    with pytest.raises(ValueError, match="원본"):
        builder.run(target, catalog.source(target, intake.UPDATE).parent / "new", False)


def test_comparison_rejects_unverified_predecessor_and_different_bytes(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="이전 판"):
        evidence.compare_dependencies(tmp_path, 52)
    monkeypatch.setattr(evidence, "_dependencies", lambda root, number, *args: (bytes([number]), []))
    with pytest.raises(ValueError, match="의존성 파일"):
        evidence.compare_dependencies(tmp_path, 54)


def test_fit_release_preserves_the_external_inputs_not_the_own_wheel():
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", builder.ROOT.parent / "output")).resolve()
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not all(
        catalog.source(media, name, number).exists() for number in (53, 54) for name in catalog.names(number)
    ):
        pytest.skip("Provide .53 and .54 installation and update media")
    report = evidence.compare_dependencies(media, 54)
    assert report["previous"] == "R10.49.53" and report["release"] == "R10.49.54"
    assert report["packages_byte_identical"] and report["server_inputs_byte_identical"]
    assert report["server_wheel_changed"] and report["unique_packages"] == 96
    assert {key: row["packages"] for key, row in report["profiles"].items()} == {
        f"{ed}/{target}": (86 if ed == "google" else 78) for ed in intake.EDITIONS for target in intake.TARGETS
    }
    assert set(report["server_inputs"]) == set(intake.EDITIONS)
    assert all(len(files) == 8 and evidence.LAB_PIN in files.values() for files in report["server_inputs"].values())
    assert all(report[k] is v for k, v in notices.FLAGS.items())


@pytest.mark.parametrize("number", [52, 53, 54])
def test_release_zip_composition_matches_all_seven_inputs(number):
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", builder.ROOT.parent / "output")).resolve()
    version = catalog.version(number)
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and (
        not (media / (evidence.BOARD + "-corrected")).exists()
        or not catalog.source(media, catalog.update(number), release=number).parent.exists()
    ):
        pytest.skip(f"Provide {version} delivery media and corrected R10.49.50 references")
    files = builder.bundle(media, number)
    archive = f"Autograde-Review-{version}.zip"
    with ZipFile(BytesIO(files[archive])) as z:
        assert set(z.namelist()) == files.keys() - {archive}
        assert all(z.read(k) == files[k] for k in z.namelist())
    idx = json.loads(files["index.json"])
    assert idx["release"] == version and version.encode() in files["README.md"]
    assert idx["unique_packages"] == 96 and idx["counts"] == dict(missing=6, version=8, source=24, extra=5)
    assert all(idx[k] is v for k, v in notices.FLAGS.items())
    assert len([f for f in files if f.startswith("prior/reference/")]) == 360
    assert len([f for f in files if f.startswith("prior/notices/")]) == 189
    assert len({row["id"] for row in idx["rows"]}) == 43
    for row in idx["rows"]:
        assert all(path in files for path in row["sources"] + row["notices"])
        record = json.loads(files[row["path"]])
        assert record["item"] == row and record["release"] == version
        assert record["evidence"]["sha256"] == row["sha256"]
        if row["id"] == evidence.SERVER:
            assert row["sha256"] == evidence.select_release(number).WHEEL != record["previous_sha256"]
        if record["comparison_only"]:
            assert row["notices"] == [] and all(t.endswith("/ubuntu-arm64") for t in row["targets"])
    pins = catalog.expected(number)
    assert set(pins) == {p["file"] for p in [*idx["profiles"], idx["update"]]}
    for profile in [*idx["profiles"], idx["update"]]:
        assert sha256(files[profile["bom"]]).hexdigest() == profile["bom_sha256"]
        doc = json.loads(files[profile["bom"]])
        assert doc["metadata"]["component"]["version"] == version
        assert doc["metadata"]["component"]["hashes"][0]["content"] == pins[profile["file"]]
        parts = list(cdx.flatten(doc["components"]))
        servers = [p for p in parts if p["name"] == "school-autograde"]
        assert len(servers) == (1 if "key" in profile else 2)
        assert {s["hashes"][0]["content"] for s in servers} == {evidence.select_release(number).WHEEL}
        assert len(parts) == profile["components"]
        assert doc["compositions"][0]["aggregate"] == "incomplete"
        assert not any(p["name"] in {"pytest", "iniconfig", "@emnapi/runtime", "@img/sharp-wasm32"} for p in parts)
        if "key" not in profile:
            assert len(profile["cases"]) == 8 and not any(p["name"] == "packages.zip" for p in parts)
            assert sum(p["name"] == "school-autograde" for p in parts) == 2
            continue
        key = profile["key"]
        reviews = {r["id"] for r in idx["rows"] if key in r["targets"]}
        assert reviews == {r["id"] for r in json.loads(files[f"current/{key}/review.json"])["rows"]}
        assert reviews <= {p["bom-ref"] for p in parts}
        assert profile["version_sources"]["unknown"] == 8 and profile["version_sources"]["prior-reference"] == 144
        assert sum("purl" in p for p in parts) == (86 if key.startswith("google/") else 78)
        assert sum(p["name"] == "semver" for p in parts) == 2
        assert sum(p["bom-ref"].startswith("file-") for p in parts) == (5 if key.endswith("/ubuntu-arm64") else 0)
