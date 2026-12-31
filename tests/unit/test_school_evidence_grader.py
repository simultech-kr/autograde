"""The two active school grader identities must bind every generated attachment."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery requires a POSIX host", allow_module_level=True)

from scripts.school_evidence import grader
from test_history_delivery import media  # noqa: F401


BOMS = {
    "amd64": "cec2d1347980929e8e9f5f2448d468e8b928ed2f7c558d0a4ce8818eb6502903",
    "arm64": "7246b6d0e2bcdb04073164b86fd67d91311e5e9c7ce509921a7076e0a8ca0fa6",
}


@pytest.fixture(scope="module")
def evidence(media):
    vendor = grader.school_grader.review.vendor
    original, comparisons = vendor._image, {}

    def read_layers(folder, cpu, expected):
        result = original(folder, cpu, expected)
        assert cpu not in comparisons and len(expected) == result["matched_files"] == 280
        comparisons[cpu] = folder
        return result

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(vendor, "_image", read_layers)
        result = grader.collect(media)
    assert comparisons.keys() == BOMS.keys() and not any(p.exists() for p in comparisons.values())
    return result


def props(component):
    return {p["name"].removeprefix("autograde:"): p["value"] for p in component["properties"]}


@pytest.mark.parametrize("cpu", BOMS)
def test_documents_bind_each_current_school_artifact_and_the_embedded_code(media, evidence, cpu):
    record, files = evidence
    assert record["release"] == "3d1ca87cd4ba"
    assert all(record[k] is False for k in ("full_sbom", "redistribution_approved", "license_review_complete",
                                            "production_approved"))
    assert set(files) == {f"grader-linux-{c}.{ext}" for c in BOMS for ext in ("txt", "cdx.json")}
    assert record["targets"].keys() == BOMS.keys()
    row = record["targets"][cpu]
    reference = json.loads(grader.SCHOOL.read_bytes())["profile"]
    assert row["name"] == f"Autograde-Python-Grader-linux-{cpu}.pyz"
    assert row["runtime"]["runner_image"] == reference["images"][cpu]
    assert dict(size=row["size"], sha256=row["sha256"]) == reference["graders"][cpu][row["name"]]
    text = files[row["notice"]]
    assert row["notice_sha256"] == sha256(text).hexdigest() == reference["graders"][cpu]["grader-notices.txt"]["sha256"]
    assert row["totals"] == dict(components=125, debian_packages=105, source_pairs=73, dependency_edges=249,
                                 pip_vendored=18, pip_matched_files=280, bundled_notices=124,
                                 supplemental_notices=21, notices=145)
    bom = json.loads(files[row["bom"]])
    assert row["bom_sha256"] == sha256(files[row["bom"]]).hexdigest() == BOMS[cpu]
    assert bom["specVersion"] == "1.6" and bom["compositions"] == [
        {"aggregate": "incomplete", "assemblies": ["grader:" + cpu]}]
    meta = props(bom["metadata"]["component"])
    assert meta["classroom"] == record["release"] and meta["architecture"] == cpu
    assert meta["school-record-sha256"] == sha256(grader.SCHOOL.read_bytes()).hexdigest()
    assert meta["grader-notices-sha256"] == row["notice_sha256"]
    assert meta["grader-pyz-sha256"] == row["sha256"]
    with ZipFile(media / grader.school_grader.GRADERS / cpu / row["name"]) as pyz:
        inventory = json.loads(pyz.read("inventory.json"))
        assert inventory["manifest_sha256"] == meta["oci-manifest-sha256"]
        assert inventory["archive_sha256"] == meta["archive-sha256"]
        assert sha256(pyz.read("__main__.py")).hexdigest() == row["runtime"]["bootstrap_sha256"]
        for name in inventory["notices"]:
            assert pyz.read(name) in text
    with ZipFile(media / grader.school_grader.SUPPLEMENT) as archive:
        vendors = json.loads(archive.read("review.json"))["vendors"]
        expected = {(v["name"], v["version"]): [n["sha256"] for n in v["notices"]] for v in vendors}
        for v in vendors:
            for n in v["notices"]:
                assert archive.read(n["path"]) in text
    packages = {c["bom-ref"]: c for c in bom["components"]}
    assert len(packages) == len(bom["components"]) == 125
    assert {(c["name"], c["version"]): props(c)["source_notice_sha256"].split(",")
            for c in packages.values() if props(c)["role"] == "pip-vendored"} == expected
    for name, version in (("CPython", "3.12.14"), ("pip", "25.0.1")):
        item = packages[cpu + ":runtime:" + name]
        assert item["version"] == version and props(item)["notice_sha256"] == inventory["notices"][f"notices/{name}.txt"]
    debian = {key: val for key, val in packages.items() if props(val)["role"] == "debian"}
    assert len(debian) == 105 and len({(props(c)["source"], props(c)["source_version"]) for c in debian.values()}) == 73
    for pkg in inventory["debian_packages"]:
        c = debian[cpu + ":debian:" + pkg["name"]]
        assert c["version"] == pkg["version"] and props(c)["architecture"] in (cpu, "all")
        assert props(c)["notice_sha256"] == inventory["notices"][pkg["notice"]]
    edges = {dep["ref"]: dep["dependsOn"] for dep in bom["dependencies"]}
    assert edges.keys() == debian.keys() and sum(map(len, edges.values())) == 249
    assert all(set(values) <= debian.keys() and key not in values for key, values in edges.items())


def test_school_record_must_remain_byte_identical(tmp_path, monkeypatch):
    fake = tmp_path.resolve() / "school.json"
    fake.write_bytes(grader.SCHOOL.read_bytes().replace(b"3d1ca87cd4ba", b"3405e7cc80d5"))
    monkeypatch.setattr(grader, "SCHOOL", fake)
    with pytest.raises(ValueError, match="학교 수령본"):
        grader.collect(tmp_path.resolve())


def test_supplier_material_cannot_be_a_link_or_unreviewed_copy(tmp_path):
    folder = tmp_path.resolve()
    source = folder / grader.school_grader.SUPPLEMENT
    source.parent.mkdir(parents=True)
    source.write_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="학교 수령본"):
        grader.collect(folder)
    alias = folder / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    with pytest.raises(ValueError, match="학교 수령본"):
        grader.collect(alias)


@pytest.mark.parametrize("name", ["grader-notices.txt", "Autograde-Python-Grader-linux-amd64.pyz"])
def test_reject_one_changed_attachment_before_looking_inside(name, monkeypatch):
    sample = {"grader-notices.txt": b"notice", "Autograde-Python-Grader-linux-amd64.pyz": b"image"}
    expected = {k: dict(size=len(v), sha256=sha256(v).hexdigest()) for k, v in sample.items()}
    sample[name] = sample[name][::-1]
    monkeypatch.setattr(grader.school_grader, "files", lambda *_: sample)
    with pytest.raises(ValueError, match="학교 수령본"):
        grader._target(Path.cwd(), "amd64", expected, {})
