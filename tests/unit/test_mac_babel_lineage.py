"""Mac trial file lineage. No network, package manager or JS execution."""
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_babel_lineage as lineage
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Mac classroom assessment")
sources = lineage.sources
collector = lineage.collector


def test_pinned_reproduction_covers_input_tree_compiler_and_exact_outputs():
    receipt = collector.read_receipt()
    assert receipt["compiler"] == collector.graph.core.COMPILER
    assert receipt["plugin_sha256"] == collector.graph.core.PLUGIN_PIN
    assert receipt["parser_sha256"] == collector.PARSE_SHA
    assert receipt["packages"] == 135 and receipt["links"] == 251
    assert len({entry["name"] for entry in receipt["direct"]}) == 17
    assert sources.digest(collector.graph.DRIVER.read_bytes()) == collector.DRIVER
    assert receipt["files"] == {"packages-bundle.js": lineage.BUNDLE_JS,
                                  "package.json": sources.digest(lineage.MANIFEST)}


def test_receipt_and_upstream_inputs_are_pinned_before_use(tmp_path, monkeypatch):
    bad = tmp_path / "changed.json"
    bad.write_bytes(collector.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(collector, "RECEIPT", bad)
    with pytest.raises(ValueError):
        collector.read_receipt()
    with pytest.raises(ValueError):
        collector._plan({"task": b"unreviewed"})


SUPPLEMENT_NAMES = {"10.46.1": "V1046_1", "10.47.0": "V1047",
                    "10.48.0": "V1048", "10.48.1": "V1048_1", "10.49.0": "V1049", "10.49.2": "V1049_2"}


@pytest.fixture(params=list(SUPPLEMENT_NAMES))
def inputs(tmp_path, monkeypatch, request):
    web = tmp_path.resolve()
    parent = web / "node_modules/next"
    dist = parent / "dist/compiled/babel-packages"
    dist.mkdir(parents=True)
    meta = b'{"name":"next","version":"16.4.6"}'
    javascript = b'throw new Error("Do not run this module")'
    (parent / "package.json").write_bytes(meta)
    (dist / "packages-bundle.js").write_bytes(javascript)
    (dist / "package.json").write_bytes(lineage.MANIFEST)
    monkeypatch.setattr(lineage, "NEXT_MANIFEST", sources.digest(meta))
    monkeypatch.setattr(lineage, "BUNDLE_JS", sources.digest(javascript))
    hashes = {p.name: sources.digest(p.read_bytes()) for p in dist.iterdir()}
    refs = [dict(url=sources.FIXED[key][0], sha256=sources.FIXED[key][1])
            for key in ("babel", "deps", "lock", "task")]
    receipt = collector.read_receipt()
    receipt["files"] = hashes
    monkeypatch.setattr(collector, "read_receipt", lambda: receipt)
    refs.extend(dict(name=f"{entry['name']} {entry['version']}", url=f"https://example.org/{i}", sha256=entry["sha256"])
                for i, entry in enumerate(receipt["direct"]))
    notices = {f"demo-{i}.txt": "c"*64 for i in range(17)}
    release = request.param
    base, bom, _, _ = lineage.sbom.integrated_pins()[release]
    catalog = dict(release=release, components=[None]*125, web_evidence=lineage.versions.provenance(), notices=notices,
                   supplement=dict(catalog_sha256=base, sbom_sha256=bom))
    catalog["components"][77] = dict(name="next", version="16.4.6")
    catalog["components"][124] = dict(name="babel-packages", version="", notices=list(notices),
                                      evidence=dict(sources=refs),
                                      version_proof=dict(kind="unresolved", tree_sha256=sources.digest(sources.encode(hashes))))
    name = SUPPLEMENT_NAMES[release] + "_SUPPLEMENT_CATALOG"
    monkeypatch.setattr(lineage.sbom, name, sources.digest(sources.encode(catalog)))
    return web, catalog, dist


def test_parent_is_versioned_without_inventing_a_bundle_version(inputs):
    web, catalog, _ = inputs
    before = sources.encode(catalog)
    result = lineage.inspect_babel(web, catalog)
    assert result["version"] is None and result["version_basis"] == "unresolved"
    assert result["parent"]["version"] == "16.4.6"
    assert result["parent"]["integrity"] == lineage.versions.SRI
    assert result["assembly"]["manifest"] == {"name": "babel-packages", "main": "./packages-bundle.js"}
    assert result["assembly"]["files"]["packages-bundle.js"] == lineage.BUNDLE_JS
    assert result["references"][-1]["sha256"] == sources.FIXED["task"][1]
    assert len(result["direct_dependencies"]) == 17
    assert result["direct_dependencies"][0]["name"] == "@babel/eslint-parser"
    assert result["direct_dependencies"][16]["notice"] == "demo-16.txt"
    assert result["reproduction"]["matched_files"] == 2
    assert result["reproduction"]["receipt_sha256"] == collector.PIN
    assert sources.encode(catalog) == before and str(web) not in json.dumps(result)


@pytest.mark.parametrize("defect", ["version", "catalog_sha256", "sbom_sha256"])
def test_another_release_cannot_substitute_its_catalog_or_parent(inputs, defect, monkeypatch):
    web, catalog, _ = inputs
    other = {"10.46.1": "10.47.0", "10.47.0": "10.46.1",
             "10.48.0": "10.48.1", "10.48.1": "10.48.0", "10.49.0": "10.48.1", "10.49.2": "10.49.0"}[catalog["release"]]
    if defect == "version":
        catalog["release"] = other
    else:
        base, bom, _, _ = lineage.sbom.integrated_pins()[other]
        catalog["supplement"][defect] = base if defect == "catalog_sha256" else bom
        # Even approving an incorrect catalog pin cannot authorize the wrong parent.
        name = SUPPLEMENT_NAMES[catalog["release"]] + "_SUPPLEMENT_CATALOG"
        monkeypatch.setattr(lineage.sbom, name, sources.digest(sources.encode(catalog)))
    with pytest.raises(ValueError):
        lineage.inspect_babel(web, catalog)


@pytest.mark.parametrize("defect", ["source", "file", "direct"])
def test_receipt_must_describe_exact_catalog_and_files(inputs, defect):
    web, catalog, _ = inputs
    receipt = collector.read_receipt()
    if defect == "source":
        receipt["source_sha256"]["task"] = "0"*64
    elif defect == "file":
        receipt["files"]["packages-bundle.js"] = "0"*64
    else:
        receipt["direct"][3]["version"] = "0.0.0"
    with pytest.raises(ValueError):
        lineage.inspect_babel(web, catalog)


@pytest.mark.parametrize("defect", ["manifest", "extra", "parent", "js", "symlink", "hardlink", "directory",
                                   "evidence", "version", "notice", "package"])
def test_reject_changes_to_parent_compiled_bytes_links_or_direct_entries(inputs, defect):
    web, catalog, dist = inputs
    file = dist / "packages-bundle.js"
    if defect == "manifest":
        (dist / "package.json").write_bytes(lineage.MANIFEST.rstrip())
    if defect == "extra":
        (dist / "extra.js").write_bytes(b"")
    if defect == "parent":
        (web / "node_modules/next/package.json").write_bytes(b"{}")
    if defect == "js":
        file.write_bytes(b"changed")
    if defect == "symlink":
        file.symlink_to(file.rename(web / "outside.js"))
    if defect == "hardlink":
        os.link(file, web / "outside.js")
    if defect == "directory":
        dist.symlink_to(dist.rename(web / "alias"))
    if defect == "evidence":
        catalog["web_evidence"]["integrity"] = "wrong"
    if defect == "version":
        catalog["components"][124]["version"] = "16.4.6"
    if defect == "notice":
        catalog["notices"]["demo-16.txt"] = "d"*64
    if defect == "package":
        catalog["components"][124]["evidence"]["sources"][-1]["sha256"] = "e"*64
    with pytest.raises(ValueError):
        lineage.inspect_babel(web, catalog)
