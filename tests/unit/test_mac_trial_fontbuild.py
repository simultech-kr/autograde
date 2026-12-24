"""The Next.js private font workspace requires evidence beyond a manifest."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import collect_mac_trial_fontbuild as font
finally:
    sys.path.pop(0)


def fixture():
    receipt = font.read_receipt()
    outputs = receipt["modules"][font.NAME]["files"]
    tree = {font.NAME + "/" + name: digest for name, digest in outputs.items()}
    proof = dict(font.versions.read_receipt()[font.NAME], directory=font.NAME, files=57, tree_sha256=font.TREE)
    return [dict(group="next", name=proof.pop("name"), version="", version_proof=proof,
                 source=font.versions.BASE + font.NAME + "/package.json")], tree, receipt


def test_sources_and_outputs_cover_the_private_package():
    rows, files, receipt = fixture()
    assert len(files) == 57 and len(receipt["packages"]) == 16
    assert set(receipt["files"]) == set(font.SOURCE_FILES) and len(receipt["files"]) == 36
    assert font.sources.digest(font.sources.encode(receipt["files"])) == font.SOURCE
    assert receipt["packages"]["@next/font@16.4.6"]["private"] is True
    assert receipt["packages"]["typescript@6.0.2"]["version"] == receipt["typescript"]
    assert receipt["compiler"] == font.graph.core.COMPILER
    assert receipt["packages"]["fontkit@2.0.2"]["version"] == "2.0.2"
    assert files[font.NAME + "/dist/fontkit/index.js"]
    assert all(files[font.NAME + "/" + path] == receipt["files"][path] for path in font.COPY)
    driver = font.graph.DRIVER.read_bytes()
    assert font.sources.digest(driver) == font.GRAPH_DRIVER
    assert receipt["driver_sha256"] == font.sources.digest(
        driver.split(b"const entrypoints =", 1)[0] + font.DRIVER.encode())
    with pytest.raises(ValueError):
        font.apply(rows, files, receipt)  # 57 files alone cannot identify a Next.js installation.
    with pytest.raises(ValueError):
        font.plan(b"tampered lock")


def test_reproduced_private_workspace_records_upstream_source(monkeypatch):
    rows, files, receipt = fixture()
    monkeypatch.setattr(font.versions, "verify_tree", lambda _: None)
    font.apply(rows, files, receipt)
    proof = rows[0]["version_proof"]
    assert rows[0]["version"] == proof["input_version"] == "16.4.6"
    assert proof["kind"] == "reproduced" and proof["receipt_sha256"] == font.PIN
    assert proof["workspace_source"] == font.sources.NEXT + "packages/font/"
    assert proof["source_sha256"] == font.SOURCE
    with pytest.raises(ValueError):
        font.apply(rows, files, receipt)


@pytest.mark.parametrize("fault", ("metadata", "ts", "bundle", "copy", "missing", "extra", "receipt",
                                   "row", "source", "duplicate", "version"))
def test_reject_any_changed_file_or_origin(monkeypatch, fault):
    rows, files, receipt = fixture()
    monkeypatch.setattr(font.versions, "verify_tree", lambda _: None)
    if fault in ("metadata", "ts", "bundle", "copy"):
        path = dict(metadata="package.json", ts="dist/local/loader.d.ts",
                    bundle="dist/fontkit/index.js", copy="google/loader.js")[fault]
        files[font.NAME + "/" + path] = "f" * 64
    elif fault == "missing":
        files.pop(font.NAME + "/dist/next-font-error.js")
    elif fault == "extra":
        files[font.NAME + "/other.js"] = "a" * 64
    elif fault == "receipt":
        receipt["packages"]["typescript@6.0.2"]["version"] = "6.1.0"
    elif fault == "row":
        rows.clear()
    elif fault == "source":
        rows[0]["source"] = "other/package.json"
    elif fault == "duplicate":
        rows.append(deepcopy(rows[0]))
    else:
        rows[0]["version_proof"]["input_version"] = "16.4.5"
    before = deepcopy(rows)
    with pytest.raises(ValueError):
        font.apply(rows, files, receipt)
    assert rows == before


def test_receipt_file_rejects_changes(tmp_path, monkeypatch):
    path = tmp_path / "font.json"
    path.write_bytes(font.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(font, "RECEIPT", path)
    with pytest.raises(ValueError):
        font.read_receipt()
