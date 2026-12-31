"""Offline checks for the second, release-specific inventory supplement."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha512
import io
import json
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_recheck as review, collect_mac_trial_graph as graph
finally:
    sys.path.pop(0)


def receipt():
    return json.loads(review.original.pinned(review.GRAPH, review.GRAPH_PIN, "추가 대조 기록"))


@pytest.mark.parametrize("release", ["10.49.0", "10.49.2"])
def test_installed_evidence_uses_both_pinned_receipts_and_the_original_filenames(release):
    versions = review.versions
    graph_data = versions.read_graph()
    first = versions.read_reproduction()
    assert graph_data == receipt() and versions.GRAPH_PIN == review.GRAPH_PIN
    docs = review.notices.publication(
        [dict(group="next", name="test", source="package", version="", license="", notices=["notice"],
              version_proof=dict(kind="unresolved", directory="source", files=1, tree_sha256="a"*64))],
        {"notice": b"text"}, rebuilt=first, graph=graph_data, release=release)
    catalog = json.loads(docs[review.notices.CATALOG])
    assert catalog["release"] == release and "supplement" not in catalog
    assert review.notices.VERSION == "10.49.2"
    assert catalog["web_evidence"]["reproduction"] == first
    assert catalog["web_evidence"]["graph"] == dict(receipt_sha256=review.GRAPH_PIN, reproduction=graph_data)
    page = docs[review.notices.PAGE].decode()
    assert "index.web_evidence.graph.reproduction" in page and "index.web_evidence.reproduction" in page
    assert "index.supplement" not in page and "components-supplement.json" not in page
    assert "구성 명세 보완본" not in page and "오픈소스 고지" in page
    assert "54건" in page and "배포 전 버전과 고지 원문 1건" in page


def test_reject_changed_graph_before_catalog_creation(tmp_path, monkeypatch):
    versions = review.versions
    changed = tmp_path / "other.json"
    changed.write_bytes(versions.GRAPH.read_bytes() + b" ")
    monkeypatch.setattr(versions, "GRAPH", changed)
    with pytest.raises(ValueError):
        versions.read_graph()


def test_checked_inputs_and_built_targets_are_disjoint_from_the_first_sixty():
    data = receipt()
    assert review.GRAPH == graph.RECEIPT
    assert data["compiler"] == graph.core.COMPILER
    assert data["plugin"] == dict(url=graph.core.PLUGIN, sha256=graph.core.PLUGIN_PIN)
    assert data["driver_sha256"] == review.digest(graph.DRIVER.read_bytes())
    assert data["extra"] == graph.EXTRA
    assert set(data["modules"]) == {*graph.TARGETS, graph.copied.DIRECTORY}
    assert not set(data["modules"]).intersection(graph.core.TARGETS)
    assert len(graph.TARGETS) == 53 and len(data["packages"]) == 444
    assert len([p for p in data["packages"].values() if "patch" in p]) == 5
    assert data["modules"]["hash.js/sha256"]["files"]["LICENSE"] == graph.EXTRA[
        "src/compiled/hash.js/sha256/LICENSE"]
    assert set(data["modules"]["jest-worker"]["files"]) == {
        "processChild.js", "threadChild.js", "index.js", "package.json", "LICENSE"}
    assert "llhttp/llhttp.wasm" in data["modules"]["@mswjs/interceptors/ClientRequest"]["files"]


def fixture():
    data = receipt()
    refs, tree, rows = graph.versions.read_receipt(), {}, []
    for key, module in data["modules"].items():
        hashes = module["files"]
        tree.update({key + "/" + name: value for name, value in hashes.items()})
        proof = dict(refs[key], directory=key, files=len(hashes), tree_sha256=review.digest(review.encode(hashes)))
        if key == "punycode":
            proof.update(runtime="2.1.0")
        rows.append(dict(name=proof.pop("name"), version="", version_proof=proof, group="next"))
    rows.append(dict(name="debug", version="", version_proof=dict(directory="debug", kind="reference"),
                     group="next"))
    return data, dict(release="10.41.14", components=rows), tree


def test_adding_versions_requires_both_the_entire_installation_and_the_selected_outputs(monkeypatch):
    data, report, files = fixture()
    with pytest.raises(ValueError):
        review.enrich_graph(report, files, data)  # Selected outputs alone do not prove the installation.
    saved = deepcopy(report)
    # Isolate the per-directory comparison after the full-tree guard.
    monkeypatch.setattr(graph.versions, "verify_tree", lambda tree: None)
    result = review.enrich_graph(report, files, data)
    assert report == saved
    assert result["components"][-1] == saved["components"][-1]
    assert result["supplement"]["catalog_sha256"] == review.original.V14_CATALOG
    assert sum(bool(row["version"]) for row in result["components"]) == 54
    item, = (row for row in result["components"] if row["name"] == "punycode")
    assert item["version"] == "2.1.1" and item["version_proof"]["runtime"] == "2.1.0"


@pytest.mark.parametrize("change", ("notice", "wasm", "stub", "extra", "package", "earlier", "origin",
                                    "rename", "runtime", "version", "receipt", "row", "hash"))
def test_never_qualify_partial_or_substituted_inputs(monkeypatch, change):
    data, report, files = fixture()
    monkeypatch.setattr(graph.versions, "verify_tree", lambda tree: None)
    row = next(r for r in report["components"] if r["name"] == "punycode")
    if change == "notice":
        del files["hash.js/sha256/LICENSE"]
    elif change == "wasm":
        del files["@mswjs/interceptors/ClientRequest/llhttp/llhttp.wasm"]
    elif change == "stub":
        files["httpxy/index.js"] = "a" * 64
    elif change == "extra":
        files["@vercel/og/satori/extra.js"] = "a" * 64
    elif change == "package":
        data["packages"][graph.core.COMPILER.replace("/", "+")]["version"] = "1.0.0"
    elif change == "earlier":
        report["release"] = "10.41.13"
    elif change == "origin":
        row["version_proof"]["integrity"] = "sha512-false"
    elif change == "rename":
        row["name"] = "different"
    elif change == "runtime":
        row["version_proof"]["runtime"] = "2.1.1"
    elif change == "version":
        row["version"] = "2.1.1"
    elif change == "receipt":
        row["version_proof"]["receipt_sha256"] = review.PIN
    elif change == "row":
        report["components"].remove(row)
    else:
        row["version_proof"]["tree_sha256"] = "a" * 64
    with pytest.raises(ValueError):
        review.enrich_graph(report, files, data)


def tar(name, contents, member_type=tarfile.REGTYPE):
    info = dict(name=name, version="1.2.3")
    buffer = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=buffer) as archive:
        for path, content in [("package/package.json", json.dumps(info).encode()), *contents]:
            entry = tarfile.TarInfo(path)
            entry.size = len(content)
            if path != "package/package.json":
                entry.type = member_type
            archive.addfile(entry, io.BytesIO(content))
    raw = buffer.getvalue()
    return raw, dict(info, integrity="sha512-" + b64encode(sha512(raw).digest()).decode())


def test_duplicate_aliases_allowed_only_for_the_known_file_and_equal_bytes(tmp_path):
    pair = [("package/index.js", b"a"), ("package/./index.js", b"a")]
    graph.unpack(tmp_path / "ok", *tar("@napi-rs/triples", pair))
    assert (tmp_path / "ok/index.js").read_bytes() == b"a"
    with pytest.raises(ValueError):
        graph.unpack(tmp_path / "other", *tar("other", pair))
    pair[-1] = ("package/./index.js", b"b")
    with pytest.raises(ValueError):
        graph.unpack(tmp_path / "different", *tar("@napi-rs/triples", pair))


@pytest.mark.parametrize("path,kind", [("package/../outside", tarfile.REGTYPE), ("package/x", tarfile.SYMTYPE),
                                        ("package/x", tarfile.LNKTYPE), ("notpackage/x", tarfile.REGTYPE),
                                        ("package/node_modules/foreign", tarfile.REGTYPE)])
def test_archive_is_limited_to_regular_package_sources(tmp_path, path, kind):
    with pytest.raises(ValueError):
        graph.unpack(tmp_path / "pkg", *tar("example", [(path, b"")], kind))
    assert not (tmp_path / "outside").exists()


def test_bad_integrity_never_creates_package_files(tmp_path):
    raw, info = tar("example", [])
    with pytest.raises(ValueError):
        graph.unpack(tmp_path / "pkg", raw + b"wrong", info)
    assert not (tmp_path / "pkg").exists()
    with pytest.raises(ValueError):
        graph.plan(b"wrong", b"wrong")


def test_supplement_zip_excludes_everything_except_the_four_review_documents(tmp_path):
    root = tmp_path / "installed"
    root.mkdir()
    (root / "state.sqlite3").write_bytes(b"student data")
    docs = {review.CATALOG: b'{"release":"10.41.14"}', review.followup.REVIEW: b"review",
            review.followup.SBOM: b"sbom", "START.html": b"html"}
    target = tmp_path / "docs.zip"
    pin = review.bundle(docs, root, target, False)
    assert pin == review.bundle(docs, root, target, True)
    with ZipFile(target) as archive:
        assert len(archive.namelist()) == 4
        assert {Path(f).name: archive.read(f) for f in archive.namelist()} == docs
    with pytest.raises(FileExistsError):
        review.bundle(docs, root, target, False)
    with pytest.raises(ValueError):
        review.bundle(docs, root, root / "internal.zip", False)
    with pytest.raises(ValueError):
        review.bundle(dict(docs, secret=b"x"), root, tmp_path / "bad.zip", False)
    target.write_bytes(target.read_bytes() + b"changed")
    with pytest.raises(ValueError):
        review.bundle(docs, root, target, True)
