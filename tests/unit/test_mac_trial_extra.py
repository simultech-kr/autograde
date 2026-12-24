"""Guard all layers of the Mac supplemental Next.js receipt without live downloads."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import collect_mac_trial_extra as extra
finally:
    sys.path.pop(0)


def fixture():
    receipt = extra.read_receipt()
    original = extra.versions.read_receipt()
    rows, tree = [], {}
    for name, module in receipt["modules"].items():
        hashes = module["files"]
        tree.update({name + "/" + filename: value for filename, value in hashes.items()})
        proof = dict(original[name], directory=name, files=len(hashes),
                     tree_sha256=extra.sources.digest(extra.sources.encode(hashes)))
        rows.append(dict(name=proof.pop("name"), group="next", version="", version_proof=proof,
                         source=extra.versions.BASE + name + "/package.json"))
    return rows, tree, receipt


def test_locked_recipe_and_all_outputs():
    rows, files, receipt = fixture()
    assert len(rows) == 5 and len(files) == 18
    assert receipt["driver_sha256"] == extra.sources.digest(extra.graph.DRIVER.read_bytes())
    assert receipt["compiler"] == extra.graph.core.COMPILER
    assert receipt["plugin"] == dict(url=extra.graph.core.PLUGIN, sha256=extra.graph.core.PLUGIN_PIN)
    assert set(receipt["modules"][extra.MINI]["files"]) == {
        "LICENSE", "package.json", "hmr/hotModuleReplacement.js", "index.js", "loader.js", "cjs.js"}
    assert len(receipt["modules"]["sass-loader"]["spec"]) == 120
    assert receipt["modules"].keys().isdisjoint(extra.versions.read_graph()["modules"])
    assert receipt["modules"].keys().isdisjoint(extra.versions.read_reproduction()["modules"])


def test_full_installation_then_each_reproduction(monkeypatch):
    rows, files, receipt = fixture()
    with pytest.raises(ValueError):
        extra.apply(rows, files, receipt)  # 18 files cannot establish the identity of the entire Next.js tree.
    monkeypatch.setattr(extra.versions, "verify_tree", lambda tree: None)
    extra.apply(rows, files, receipt)
    assert {r["name"]: r["version"] for r in rows} == {
        "ci-info": "2.0.0", "lru-cache": "7.18.3", "debug": "4.1.1",
        "sass-loader": "16.0.5", "mini-css-extract-plugin": "2.4.4"}
    for row in rows:
        proof = row["version_proof"]
        assert proof["kind"] == "reproduced" and proof["receipt_sha256"] == extra.PIN
        assert proof["input_name"] == row["name"] and proof["input_version"] == row["version"]
        if row["name"] == "ci-info":
            assert proof["input_revision"] == extra.CI_REV and proof["source_sha256"] == extra.CI_PIN
            assert proof["source_archive"].endswith(extra.CI_REV)
        else:
            assert proof["integrity"].startswith("sha512-")
    with pytest.raises(ValueError):
        extra.apply(rows, files, receipt)  # no second application


@pytest.mark.parametrize("fault", ("source", "revision", "wrong-input", "receipt", "missing-license", "extra-file",
                                   "missing-hmr", "wrong-code", "missing-row", "duplicate", "filled"))
def test_reject_changed_inputs_without_modifying_other_rows(monkeypatch, fault):
    rows, files, receipt = fixture()
    monkeypatch.setattr(extra.versions, "verify_tree", lambda tree: None)
    if fault == "source":
        rows[-1]["source"] = "another-copy/package.json"
    elif fault == "revision":
        rows[0]["version_proof"]["input_revision"] = "0" * 40
    elif fault == "wrong-input":
        rows[-1]["version_proof"]["input_version"] = "0.0.0"
    elif fault == "receipt":
        receipt["packages"]["lru-cache@7.18.3"]["version"] = "7.18.2"
    elif fault == "missing-license":
        files.pop("sass-loader/LICENSE")
    elif fault == "extra-file":
        files["lru-cache/extra"] = "a" * 64
    elif fault == "missing-hmr":
        files.pop("mini-css-extract-plugin/hmr/hotModuleReplacement.js")
    elif fault == "wrong-code":
        files["debug/index.js"] = "b" * 64
    elif fault == "missing-row":
        rows.pop()
    elif fault == "duplicate":
        rows.append(deepcopy(rows[-1]))
    elif fault == "filled":
        rows[-1]["version"] = "16.0.5"
    before = deepcopy(rows)
    with pytest.raises(ValueError):
        extra.apply(rows, files, receipt)
    assert before == rows


def test_receipt_file_is_authenticated(tmp_path, monkeypatch):
    copy = tmp_path / "supplement.json"
    copy.write_bytes(extra.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(extra, "RECEIPT", copy)
    with pytest.raises(ValueError):
        extra.read_receipt()
