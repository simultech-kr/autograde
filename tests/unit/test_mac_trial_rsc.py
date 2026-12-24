"""Offline checks for React Server DOM provenance and the upstream patch."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha512
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import collect_mac_trial_rsc as rsc
finally:
    sys.path.pop(0)


def inputs():
    receipt = rsc.read_receipt()
    rows, files = [], {}
    for directory, package in receipt["modules"].items():
        prefix = directory + "/"
        files.update({prefix + k: v for k, v in package["files"].items()})
        proof = dict(kind="unresolved", directory=directory, files=len(package["files"]),
                     tree_sha256=rsc.sources.digest(rsc.sources.encode(package["files"])))
        rows.append(dict(group="next", version="", name=directory + "-builtin", version_proof=proof,
                         source=rsc.versions.BASE + prefix + "package.json"))
    return rows, files, receipt


def test_inventory_keeps_the_patch_distinct_from_upstream_and_rejects_partial_metadata():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    try:
        from scripts.mac_trial_inventory import create
    finally:
        sys.path.pop(0)
    directory, module = next(iter(rsc.read_receipt()["modules"].items()))
    origin = module["version"]
    version = origin + "+next." + rsc.COMMIT[:12]
    proof = dict(kind="reproduced", input_name=module["name"], input_version=version, tree_sha256="f"*64,
                 files=len(module["files"]), patch_commit=rsc.COMMIT, patch_sha256=rsc.PATCH_PIN,
                 upstream_version=origin)
    row = dict(name=directory+"-builtin", group="next", license="", version=version, notices=[], version_proof=proof)
    report = dict(release="10.45.0", components=[row])
    component, = create(report, b"catalog")["components"]
    assert component["version"] == version and "purl" not in component
    props = {p["name"]: p["value"] for p in component["properties"]}
    assert props["autograde:upstream-version"] == origin
    assert props["autograde:patch-commit"] == rsc.COMMIT and props["autograde:patch-sha256"] == rsc.PATCH_PIN
    for field in ("patch_commit", "patch_sha256", "upstream_version"):
        row["version_proof"] = {k: v for k, v in proof.items() if k != field}
        with pytest.raises(ValueError):
            create(report, b"catalog")
    row["version_proof"] = dict(proof, patch_commit="e"*40)
    with pytest.raises(ValueError):
        create(report, b"catalog")


def test_all_four_rewritten_trees_needed_even_with_matching_metadata(monkeypatch):
    rows, files, receipt = inputs()
    assert len(files) == 116
    assert receipt["patch"] == dict(commit=rsc.COMMIT, sha256=rsc.PATCH_PIN, url=rsc.PATCH)
    assert receipt["lock"] == dict(commit=rsc.PARENT, sha256=rsc.LOCK_PIN, url=rsc.LOCK)
    # The 116 files alone must never pass the full Next verification.
    with pytest.raises(ValueError):
        rsc.apply(rows, files, receipt)
    monkeypatch.setattr(rsc.versions, "verify_tree", lambda _: None)
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: pytest.fail("offline only"))
    damaged = deepcopy(files)
    damaged[next(k for k in files if "/cjs/" in k)] = "0" * 64
    with pytest.raises(ValueError):
        rsc.apply(rows, damaged, receipt)
    rsc.apply(rows, files, receipt)
    for row in rows:
        proof = row["version_proof"]
        directory = proof["directory"]
        package = receipt["modules"][directory]
        assert proof["kind"] == "reproduced" and proof["receipt_sha256"] == rsc.PIN
        assert proof["input_name"] == directory.removesuffix("-experimental")
        assert proof["upstream_version"] == package["version"]
        assert proof["patch_commit"] == rsc.COMMIT and proof["patch_url"] == rsc.PATCH
        assert proof["input_version"] == row["version"] == package["version"] + "+next.a4cea6aec5da"
    with pytest.raises(ValueError):
        rsc.apply(rows, files, receipt)


def test_modified_or_partial_receipts_and_duplicate_rows_fail_without_mutation(tmp_path, monkeypatch):
    rows, files, receipt = inputs()
    monkeypatch.setattr(rsc.versions, "verify_tree", lambda _: None)
    broken = deepcopy(receipt)
    broken["patch"]["sha256"] = "0" * 64
    for subset, proof in ((rows, broken), (rows[:-1], receipt), (rows + rows[:1], receipt)):
        with pytest.raises(ValueError):
            rsc.apply(subset, files, proof)
        assert all(not row["version"] for row in rows)
    edited = tmp_path / "rsc.json"
    edited.write_bytes(rsc.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(rsc, "RECEIPT", edited)
    with pytest.raises(ValueError):
        rsc.read_receipt()


def test_patch_requires_exact_context_offsets_counts_and_source_pin():
    data = b"first\nsecond\nthird\nfourth\n"
    patch = b"@@ -2,2 +2,3 @@\n second\n-third\n+new\n+extra\n"
    assert rsc._hunks(data, patch.splitlines(True)) == b"first\nsecond\nnew\nextra\nfourth\n"
    for old, new in ((b"second", b"unknown"), (b"-2,2", b"-1,2"), (b"+2,3", b"+2,4"), (b"+2,3", b"+3,3")):
        with pytest.raises(ValueError):
            rsc._hunks(data, patch.replace(old, new).splitlines(True))
    with pytest.raises(ValueError):
        rsc._patch(patch, {})
    with pytest.raises(ValueError):
        rsc._inputs(b"unreviewed lock", rsc.DIRECTORIES[0])


@pytest.mark.parametrize("directory", rsc.DIRECTORIES)
def test_vendor_rewrites_server_loaders_preserves_browser_and_excludes_esm(directory):
    package = rsc.read_receipt()["modules"][directory]
    name = package["name"]
    archive = io.BytesIO()
    module = b"__webpack_require__" if name.endswith("webpack") else b"__turbopack_require__"
    prefix = f"cjs/{name}-client."
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        for filename, data in (("LICENSE", b"example"), ("index.js", b"test"), ("esm/package.json", b"{}"),
                               (prefix + "browser.production.js", module), (prefix + "node.production.js", module),
                               ("package.json", json.dumps(dict(name=name, version=package["version"])).encode())):
            info = tarfile.TarInfo("package/" + filename)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    blob = archive.getvalue()
    with pytest.raises(ValueError):
        rsc._vendor(blob, package, directory)
    package["integrity"] = "sha512-" + b64encode(sha512(blob).digest()).decode()
    files = rsc._vendor(blob, package, directory)
    assert files[prefix + "browser.production.js"] == module
    assert files[prefix + "node.production.js"] == b"globalThis.__next_require__"
    assert json.loads(files["package.json"]) == dict(name=directory + "-builtin")
    assert "esm/package.json" not in files
