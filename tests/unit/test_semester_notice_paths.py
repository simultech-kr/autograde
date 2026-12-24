"""Trace paths without requiring a local IDE build, then exercise real archives when available."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/python-class-demo"
IDE = BUILD / "python-handoff-037/mac/Autograde IDE.app.zip"
REVIEW = BUILD / "semester-institution-r1019/delivery/institution/Autograde-Class-Mac-Review-R10.19.zip"


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import semester_notice_paths
    return semester_notice_paths


@pytest.fixture
def sample(tool, monkeypatch):
    # Keep the real topology, substituting small synthetic bytes for each pinned input.
    ide, review, rows, candidates = {}, {}, {}, []

    def add(path, data):
        ide[path] = data
        return sha256(data).hexdigest()

    for item in tool._CANDIDATES:
        package = item.parent
        path = package.root + "package.json"
        identity = dict(name=package.name, version=package.version)
        rows[path] = dict(group="Mac 학생 IDE", location=path, **identity)
        package = package._replace(manifest_sha256=add(path, json.dumps(identity).encode()))
        markers = tuple((name, add(package.root + name, name.encode())) for name, _ in item.markers)
        data = item.digest.encode()
        candidate = item._replace(parent=package, markers=markers, digest=add(item.location, data))
        review[candidate.original] = data
        candidates.append(candidate)
    # More distant ancestors must not be selected just because they appear first.
    outer = dict(group="Mac 학생 IDE", location="Contents/package.json", name="outer", version="1")
    report = dict(release="R10.19", schema="autograde.semester-review.v1", rows=[outer, *rows.values()],
                  unassigned=[[item.location, item.original] for item in reversed(candidates)])
    monkeypatch.setattr(tool, "_CANDIDATES", tuple(candidates))
    return report, ide, review


def test_assessment_preserves_order_and_identical_text_at_distinct_locations(tool, sample):
    report, ide, review = sample
    snapshot = json.dumps(report)
    items = tool.assess(report, ide.__getitem__, review.__getitem__)
    assert json.dumps(report) == snapshot
    assert [row["location"] for row in items] == [loc for loc, _ in report["unassigned"]]
    assert Counter(row["category"] for row in items) == {"하위 고지": 9, "아이콘": 1}
    assert {row["name"] for row in items} == {
        "tailwindcss 3.4.19", "tinyexec 1.0.4", "vscode-modern-icons 1.0.0", "@vscode/spdlog 0.15.8",
        "@vscode/sqlite3 5.1.12-vscode", "cpu-features 0.0.10", "undici 7.29.1",
    }
    texts = set()
    for row, (location, original) in zip(items, report["unassigned"], strict=True):
        assert row["finding"] and row["action"]
        if row["category"] == "하위 고지":
            texts.add(original)
        evidence = row["evidence"]
        assert len(evidence) >= 4
        assert [(e["source"], e["path"]) for e in evidence[:2]] == [("ide", location), ("review", original)]
        assert evidence[2]["path"].endswith("/package.json")
        for item in evidence:
            data = {"ide": ide, "review": review}[item["source"]][item["path"]]
            assert sha256(data).hexdigest() == item["sha256"]
    assert len(texts) == 7


@pytest.mark.parametrize("fault", [
    "release", "schema", "duplicate", "missing", "traversal", "redirect", "version", "ambiguous", "closer",
])
def test_wrong_path_package_or_release_never_controls_file_access(tool, sample, fault):
    report, _, _ = sample
    pairs, rows = report["unassigned"], report["rows"]
    if fault == "release":
        report["release"] = "R10.18"
    elif fault == "schema":
        report["schema"] = "other"
    elif fault == "duplicate":
        pairs[-1] = pairs[0]
    elif fault == "missing":
        pairs.pop()
    elif fault == "traversal":
        pairs[-1][0] = "Contents/../../private"
    elif fault == "redirect":
        pairs[-1][1] = pairs[0][1]
    elif fault == "version":
        rows[-1]["version"] = "7.29.0"
    elif fault == "ambiguous":
        rows.append(rows[-1])
    elif fault == "closer":
        rows.append(dict(rows[-1], location=pairs[0][0].rsplit("/", 1)[0] + "/package.json"))

    def unexpected(path):
        pytest.fail("untrusted path used: " + path)

    with pytest.raises(ValueError):
        tool.assess(report, unexpected, unexpected)


@pytest.mark.parametrize("fault", ["ide", "review", "both", "manifest", "marker", "missing"])
def test_replacing_either_copy_or_a_supporting_file_blocks_the_report(tool, sample, fault):
    report, ide, review = sample
    svg = next(item for item in tool._CANDIDATES if item.file.endswith(".svg"))
    if fault in ("ide", "both"):
        ide[svg.location] = b"changed"
    if fault in ("review", "both"):
        review[svg.original] = b"changed"
    if fault == "manifest":
        ide[svg.parent.root + "package.json"] += b" "
    if fault == "marker":
        ide[svg.parent.root + svg.markers[0][0]] = b"{}"
    if fault == "missing":
        del review[svg.original]
    with pytest.raises(ValueError):
        tool.assess(report, ide.__getitem__, review.__getitem__)


@pytest.mark.skipif(not (IDE.is_file() and REVIEW.is_file()), reason="requires local R10.19 IDE and review")
def test_r1019_review_matches_mac_bytes_theme_mapping_and_bundled_sources(tool):
    with ZipFile(IDE) as app, ZipFile(REVIEW) as archive:
        def read_ide(path):
            return app.read("Autograde IDE.app/" + path)

        def read_review(path):
            return archive.read(REVIEW.stem + "/" + path)

        report = json.loads(read_review("report.json"))
        result = tool.assess(report, read_ide, read_review)
        assert len(result) == 10
        for row, (location, original) in zip(result, report["unassigned"], strict=True):
            assert row["location"] == location
            assert read_ide(location) == read_review(original)
            nearest = next(parent / "package.json" for parent in Path(location).parents
                           if "Autograde IDE.app/" + (parent / "package.json").as_posix() in app.NameToInfo)
            assert row["evidence"][2]["path"] == nearest.as_posix()
        icon, = (row for row in result if row["category"] == "아이콘")
        theme = json.loads(read_ide(icon["evidence"][3]["path"]))
        key = theme["fileNames"]["license"]
        assert theme["iconDefinitions"][key]["iconPath"] == "./images/license.svg"
        assert read_ide(icon["location"]).startswith(b"<svg ")
        bundle, = (row for row in result if row["name"] == "tinyexec 1.0.4")
        code = read_ide(bundle["evidence"][3]["path"])
        headings = [line.split(" -- ")[0] for line in read_ide(bundle["location"]).decode().splitlines()
                    if " -- " in line]
        assert len(headings) == 6
        for heading in headings:
            name, version = heading.split(":")
            assert f"{name} {version}" in bundle["finding"]
            assert f"node_modules/{name}/".encode() in code
