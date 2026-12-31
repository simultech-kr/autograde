"""Exercise the joins between the per-ecosystem parsers, the delivery and the offline UI."""
import json
import os
from pathlib import Path
import re

import pytest

from scripts import build_classroom_dependencies as tool
from scripts.classroom55 import dependency_inventory as graph
from scripts.portal_components.cyclonedx import component

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX release checks")


def group(edges):
    return {"edges": edges, "counts": {"edges": sum(map(len, edges.values()))}}


def nodes(*refs):
    return [component("library", name, name) for name in refs]


def test_cycles_and_known_leaf_are_distinct_from_unknown():
    groups = {"debian": group({"b": ["a"], "a": ["b", "leaf"], "leaf": []})}
    bom = {"components": nodes("b", "a", "leaf", "unknown")}
    bom["dependencies"] = graph.connect(groups, bom["components"])
    rows = tool.node_index(bom, groups, {}, {})
    assert rows["leaf"]["uses"] == [] and "uses" not in rows["unknown"]
    assert rows["unknown"]["group"] == "other"
    assert rows["a"]["uses"] == ["b", "leaf"] and rows["b"]["uses"] == ["a"]


@pytest.mark.parametrize("edges", [
    {"a": ["a"]}, {"a": ["b", "b"], "b": []}, {"c": []}, {"a": ["b"]},
    {"a": ["d"]}, {"d": []}, {"a": ["c", "b"], "b": [], "c": []},
])
def test_reject_invalid_missing_or_cross_layer_edges(edges):
    with pytest.raises(ValueError):
        graph.connect({"python": group(edges), "debian": group({"d": []})}, nodes("a", "b", "d"))


def test_reject_reserved_or_duplicated_id_and_false_edge_count():
    for invalid in (nodes("a", "a"), nodes("delivery")):
        with pytest.raises(ValueError):
            graph.connect({}, invalid)
    with pytest.raises(ValueError, match="수"):
        graph.connect({"npm": {"edges": {"a": []}, "counts": {"edges": 1}}}, nodes("a"))


def test_historical_notices_bind_to_original_contents(tmp_path):
    root = tmp_path.resolve()
    prefix = root / ("Autograde-Review-" + graph.release.VERSION)
    folder = prefix / "prior/notices"
    folder.mkdir(parents=True)
    raw = b"one reference"
    pin = graph.kits.digest(raw)
    path = folder / (pin + ".txt")
    prop = {"name": "autograde:notice", "value": path.relative_to(prefix).as_posix()}
    inputs = [{"properties": [prop]}]
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="지문"):
        graph._notices(root, inputs, {})
    path.write_bytes(raw)
    texts = {}
    graph._notices(root, inputs, texts)
    assert texts == {pin: raw}
    assert prop == {"name": "autograde:prior-notice-sha256", "value": pin}


@pytest.mark.parametrize("key,value", [
    ("review:path", "cases/other.json"), ("notice", "prior/notices/../n.txt"),
    ("notice", "prior/notices/" + "a" * 63 + ".txt"),
])
def test_no_indirect_or_misassigned_notices(tmp_path, key, value):
    node = component("library", "a", "id", attrs=[{"name": "autograde:" + key, "value": value}])
    with pytest.raises(ValueError):
        graph._notices(tmp_path, [node], {})


def test_no_silent_omission_of_notice_or_case():
    a = component("library", "A", "a", attrs=[{"name": "autograde:notice_sha256", "value": "pin"}])
    bom = {"components": [a], "dependencies": []}
    with pytest.raises(ValueError, match="원본"):
        tool.node_index(bom, {}, {}, {})
    for ref, title in (("b", "A"), ("a", "B")):
        with pytest.raises(ValueError, match="검토"):
            tool.node_index(bom, {}, {ref: {"title": title, "remaining": "pending"}}, {"pin": b"x"})


def test_offline_download_dictionary_preserves_bytes_and_does_not_embed_markup():
    msg = "</script><a>표시</a>"
    files = {"summary.json": tool.encoded({"q": msg}), "other.json": tool.encoded({"q": msg}),
             "notices/ignore.txt": b"not part of a JSON download"}
    page = tool.render({"name": msg}, files).decode()
    assert msg not in page and "@@" not in page
    data = json.loads(re.search(r'id="data">(.*?)</script>', page).group(1))
    assert data["profiles"]["name"] == msg
    assert set(data["recipes"]) == {"summary.json", "other.json"}
    assert len(data["lines"]) == len(set(data["lines"]))
    for name, recipe in data["recipes"].items():
        assert "\n".join(data["lines"][i] for i in recipe).encode() == files[name]


@pytest.mark.parametrize("flag", tool.APPROVALS)
def test_never_convert_to_approved_artifact(flag):
    profiles = {str(i): {} for i in range(6)}
    report = dict(tool.APPROVALS, release=graph.release.VERSION, profiles=profiles)
    report[flag] = True
    with pytest.raises(ValueError, match="평가판"):
        tool.artifacts(report, {}, profiles, None)


def test_reject_unknown_file_before_collect(tmp_path):
    root = tmp_path.resolve()
    output = root / "existing"
    output.mkdir()
    (output / "example").write_text("unchanged")
    with pytest.raises(ValueError, match="새 경로"):
        tool.build(root, output, root / "schema", False)
    assert (output / "example").read_text() == "unchanged"


def test_media_check_reconstructs_files_even_if_local_manifest_regenerated(tmp_path):
    root = tmp_path.resolve()
    source, dest = root / "source", root / "dest"
    source.mkdir()
    files = {"START.html": b"test", "summary.json": b"{}", "notices/a.txt": b"one"}
    files["SHA256SUMS"] = graph.kits.sums(files)
    tool.sources.publish(dest, source, files, False)
    tool.sources.publish(dest, source, files, True)
    bad = dict(files, **{"summary.json": b'{"production_approved":true}'})
    (dest / "summary.json").write_bytes(bad["summary.json"])
    (dest / "SHA256SUMS").write_bytes(graph.kits.sums(bad))
    with pytest.raises(ValueError):
        tool.sources.publish(dest, source, files, True)


@pytest.mark.parametrize("issue", ["none", "changed", "interrupted"])
def test_only_clean_verified_attempt_and_recheck_the_desk(tmp_path, monkeypatch, issue):
    root = tmp_path.resolve()
    media, dest, report = root / "sources", root / "desk", root / "report"
    (media / ("Autograde-Server-" + graph.release.VERSION)).mkdir(parents=True)
    files = {"START.html": b"html", "summary.json": b"{}"}
    files["SHA256SUMS"] = graph.kits.sums(files)
    tool.sources.publish(dest, media, files, False)

    def suite(project, source, work, tests):
        assert project == Path(__file__).resolve().parents[2] and source == media and tests == tool.TESTS
        (work / "tests.log").write_bytes(b"diagnostics")
        if issue == "interrupted":
            raise RuntimeError("cancelled")
        if issue == "changed":
            (dest / "summary.json").write_bytes(b"[]")
        return 23

    monkeypatch.setattr(tool.qa_run, "run_tests", suite)
    if issue == "none":
        tool.verify_tests(media, dest, files, report)
        assert set(f.name for f in report.iterdir()) == {"summary.json", "verified.json"}
        summary = json.loads((report / "summary.json").read_bytes())
        assert summary["scratch_removed"] and summary["tests"] == 23 and summary["temporary_file_bytes"] == 11
        assert summary["sums_sha256"] == graph.kits.digest(files["SHA256SUMS"])
    else:
        with pytest.raises((ValueError, RuntimeError)):
            tool.verify_tests(media, dest, files, report)
        assert not (report / "summary.json").exists()
        work, = report.iterdir()
        assert (work / "tests.log").read_bytes() == b"diagnostics"


def test_test_report_never_writes_inside_evidence(tmp_path):
    root = tmp_path.resolve()
    dest = root / "desk"
    dest.mkdir()
    for location in [root / "input", dest, root / "schemas"]:
        with pytest.raises(ValueError, match="회귀시험"):
            tool.build(root / "input", dest, root / "schemas", True, location / "tests")
        assert not (location / "tests").exists()


def test_bound_server_metadata_and_package_set():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires six .60 original server media and classroom evidence")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    summary = json.loads((media / ("Autograde-Classroom-Review-" + graph.release.VERSION) / "review.json").read_bytes())
    key = "standard/ubuntu-amd64"
    source, files, packages, pin = graph.verified_inputs(
        media, key, summary["profiles"][key], summary["server_evidence"]["inventories"][key])
    groups = graph.server_graphs(key, source, files, packages, pin)
    assert groups["npm"]["counts"]["dev_only"] == 44 and groups["python"]["counts"]["active_wheels"] == 12
    with pytest.raises(ValueError, match="설치 캐시"):
        graph.server_graphs("google/ubuntu-amd64", source, files, packages, pin)
    with pytest.raises(ValueError, match="지문"):
        graph.server_graphs(key, source, files, {**packages, next(iter(packages)): b"bad"}, pin)
    source["components"].append(source["components"][0])
    with pytest.raises(ValueError, match="중복"):
        graph.server_graphs(key, source, files, packages, pin)
