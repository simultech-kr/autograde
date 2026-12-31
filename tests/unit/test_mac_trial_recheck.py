"""Offline tests for the supplementary Mac inventory. No real student data or network."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha512
import io
import json
from pathlib import Path
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import check_mac_trial_recheck as recheck, collect_mac_trial_ncc as collector
finally:
    sys.path.pop(0)


def test_patch_catalog_and_supplement_are_distinct_from_the_original():
    pins = recheck.original.integrated_pins()
    assert pins["10.46.0"][0] == recheck.texts.CATALOG_1046
    assert pins["10.46.1"][0] == recheck.texts.CATALOG_1046_1
    assert pins["10.47.0"][0] == recheck.texts.CATALOG_1047
    assert pins["10.48.0"][0] == recheck.texts.CATALOG_1048
    assert pins["10.48.1"][0] == recheck.texts.CATALOG_1048_1
    assert pins["10.49.0"][0] == recheck.texts.CATALOG_1049
    assert pins["10.49.2"][0] == recheck.texts.CATALOG_1049_2
    assert pins[recheck.notices.VERSION][:2] == (recheck.notices.CATALOG_PIN, recheck.notices.SBOM_PIN)
    assert len({digest for release in pins.values() for digest in release}) == 4 * len(pins)


def evidence():
    raw = recheck.original.pinned(recheck.RECEIPT, recheck.PIN, "추가 대조 기록")
    receipt = json.loads(raw)
    rows, tree = [], {}
    sources = recheck.versions.read_receipt()
    for key, result in receipt["modules"].items():
        ref = dict(sources[key])
        name = ref.pop("name")
        hashes = result["files"]
        tree.update({key + "/" + path: value for path, value in hashes.items()})
        proof = dict(ref, directory=key, files=len(hashes), tree_sha256=recheck.digest(recheck.encode(hashes)))
        rows.append(dict(name=name, version="", version_proof=proof, group="next", source=key,
                         license="MIT", notices=[key + "/LICENSE"]))
    return receipt, {"components": rows, "release": "10.41.13"}, tree


def test_all_receipts_bind_source_versions_outputs_and_compiler():
    receipt, original, tree = evidence()
    assert receipt["driver_sha256"] == recheck.digest(collector.DRIVER.read_bytes())
    assert receipt["plugin"] == {"url": collector.PLUGIN, "sha256": collector.PLUGIN_PIN}
    assert receipt["compiler"] == collector.COMPILER
    assert set(receipt["modules"]) == set(collector.TARGETS) and len(collector.TARGETS) == 60
    assert len(tree) == 174 and len(receipt["packages"]) == 72
    row, = (r for r in original["components"] if r["name"] == "unistore")
    row["evidence"] = {"scope": "declaration"}
    original["components"].append(dict(name="unrelated", group="next", source="other", version="",
                                       license="", notices=["a"]))
    saved = deepcopy(original)
    result = recheck.enrich(original, tree, receipt)
    assert original == saved
    assert result["components"][-1] == saved["components"][-1]
    assert sum(bool(r["version"]) for r in result["components"]) == 60
    assert sum(r["name"] == "web-vitals" for r in result["components"]) == 2
    data = recheck.encode(result)
    sbom = recheck.notices.inventory.create(result, data)
    assert not any("purl" in c for c in sbom["components"])
    assert sbom["compositions"] == [{"aggregate": "incomplete"}]
    review = recheck.original.review_list(result, sbom, recheck.digest(data))
    assert [(i["name"], i["reasons"]) for i in review["items"]] == [
        ("unistore", ["declaration_only"]), ("unrelated", ["version_unknown"])]
    assert not review["production_approved"]


@pytest.mark.parametrize("problem", ["extra", "missing", "changed", "spec", "origin", "version", "omitted", "alias"])
def test_a_partial_or_inconsistent_match_cannot_upgrade_a_version(problem):
    receipt, report, tree = evidence()
    proof = report["components"][0]["version_proof"]
    key = proof["directory"]
    issue = receipt["modules"][key]
    file = key + "/" + next(iter(issue["files"]))
    if problem == "extra":
        tree[key + "/extra.js"] = "a" * 64
    elif problem == "missing":
        del tree[file]
    elif problem == "changed":
        tree[file] = "0" * 64
    elif problem == "spec":
        issue["spec"] = receipt["modules"]["bytes"]["spec"]
    elif problem == "origin":
        proof["integrity"] = ""
    elif problem == "version":
        report["components"][0]["version"] = proof["input_version"]
    elif problem == "omitted":
        report["components"].pop()
    else:
        receipt["inputs_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        recheck.enrich(report, tree, receipt)


@pytest.mark.parametrize("problem", ["extra", "symlink", "hardlink", "parent", "oversize"])
def test_no_link_or_partial_installation(tmp_path, problem):
    base = tmp_path / "compiled"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.write_bytes(b"data")
    item = base / "index.js"
    if problem == "symlink":
        item.symlink_to(outside)
    elif problem == "hardlink":
        item.hardlink_to(outside)
    elif problem == "parent":
        (tmp_path / "alias").symlink_to(base)
        base = tmp_path / "alias"
    elif problem == "oversize":
        with item.open("wb") as stream:
            stream.truncate(3 << 20)
    else:
        item.write_bytes(b"data")
    with pytest.raises(ValueError):
        recheck.compiled_files(base)


def test_separate_export_and_verification_keep_original_bytes(tmp_path):
    root = tmp_path / "installed"
    root.mkdir()
    out = tmp_path / "review"
    docs = {"a": b"first", "b": b"second"}
    with pytest.raises(ValueError):
        recheck.deliver(docs, root, root / "review", False)
    recheck.deliver(docs, root, out, False)
    with pytest.raises(FileExistsError):
        recheck.deliver(docs, root, out, False)
    recheck.deliver(docs, root, out, True)
    (out / "a").write_bytes(b"alter")
    with pytest.raises(ValueError):
        recheck.deliver(docs, root, out, True)
    assert list(root.iterdir()) == []


def archive(name, kind=tarfile.REGTYPE):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        entry = tarfile.TarInfo(name)
        entry.type = kind
        entry.linkname = "../../outside" if kind != tarfile.REGTYPE else ""
        tar.addfile(entry)
    data = stream.getvalue()
    return data, "sha512-" + b64encode(sha512(data).digest()).decode()


@pytest.mark.parametrize("path,kind", [
    ("../outside", tarfile.REGTYPE), ("package/../outside", tarfile.REGTYPE),
    ("package/foo", tarfile.SYMTYPE), ("package/foo", tarfile.LNKTYPE),
    ("package/node_modules/preload.js", tarfile.REGTYPE), ("package//foo", tarfile.REGTYPE),
])
def test_tar_members_cannot_escape_or_supply_other_dependencies(tmp_path, path, kind):
    with pytest.raises(ValueError):
        collector.unpack(tmp_path / "input", *archive(path, kind))
    assert not (tmp_path / "outside").exists()


def test_integrity_before_extraction_and_read_only_offline_template(tmp_path):
    data, sri = archive("package/file.js")
    root = tmp_path / "input"
    with pytest.raises(ValueError):
        collector.unpack(root, data + b"extra", sri)
    assert not root.exists()
    collector.unpack(root, data, sri)
    assert (root / "file.js").read_bytes() == b""
    assert "이번에 확인한 버전" in recheck.template()
    assert "이번에 확인한 버전" not in recheck.notices.TEMPLATE.read_text()
    with pytest.raises(ValueError):
        collector.plan(b"untrusted", b"untrusted")


def test_release_catalog_includes_the_verified_reproduction_without_old_supplement_metadata():
    receipt, report, tree = evidence()
    assert receipt == recheck.versions.read_reproduction()
    rows = report["components"]
    recheck.versions.apply_reproduction(rows, tree, receipt)
    docs = recheck.notices.publication(rows, {r["notices"][0]: b"text" for r in rows}, rebuilt=receipt)
    catalog = json.loads(docs[recheck.notices.CATALOG])
    assert "supplement" not in catalog and catalog["web_evidence"]["reproduction"] == receipt
    assert all(r["version_proof"]["receipt_sha256"] == recheck.PIN for r in catalog["components"])
    sbom = json.loads(docs[recheck.notices.SBOM])
    assert all(c.get("version") and "purl" not in c for c in sbom["components"])
    page = docs[recheck.notices.PAGE].decode()
    assert "index.web_evidence.reproduction" in page
    assert "components-supplement.json" not in page


def test_reproduction_pin_checked_before_package_use(tmp_path, monkeypatch):
    target = tmp_path / "reproduction.json"
    target.write_bytes(recheck.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(recheck.versions, "REBUILT", target)
    with pytest.raises(ValueError):
        recheck.versions.read_reproduction()
