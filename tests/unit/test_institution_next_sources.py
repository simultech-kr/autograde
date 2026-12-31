"""No npm downloads, executing packages or dependence on the large release archives."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_next_sources as review
finally:
    sys.path.pop(0)

sources = review.origins


@pytest.fixture
def sample(tmp_path, monkeypatch):
    """Use real checked-in reproduction receipts and synthetic license bytes."""
    monkeypatch.setattr(sources, "_fetch", lambda url: pytest.fail("unexpected download"))
    tree = {}
    files = {}
    for proof in review.PROOFS:
        files[proof.RECEIPT.name] = proof.RECEIPT.read_bytes()
        for directory, module in proof.read_receipt()["modules"].items():
            tree.update({directory + "/" + key: pin for key, pin in module["files"].items()})

    docs = {}
    records = {}
    direct = (sources.NAMED.keys() | sources.README.keys()) - {"fontkit"}
    for name in sorted(direct | review.PARTIAL.keys() | {"babel-packages"}):
        if name != "@next/font":
            tree[name + "/package.json"] = sources.digest(name.encode())
        if name in sources.MARKERS:
            marker = {"package.json": tree[name + "/package.json"], "index.js": sources.digest(b""),
                      "other.js": sources.digest(name.encode())}
            tree.update({name + "/" + key: pin for key, pin in marker.items()})
            monkeypatch.setitem(sources.MARKERS, name, sources.digest(sources.encode(marker)))
        bundle = name == "babel-packages"
        record = dict(scope="bundle" if bundle else "direct", files=[], note=name)
        records[name] = record
        for i in range(17 if bundle else 1):
            key = f"{name}-{i}.txt"
            record["files"].append(key)
            if name not in review.PARTIAL:
                docs[key] = b"Copyright\r\nPermission is hereby granted ... THE SOFTWARE.\r\n" + key.encode()

    subset = {k: v for k, v in tree.items() if k.startswith(tuple(name + "/" for name in records))}
    for index in range(119 - len(subset)):
        subset[f"babel-packages/{index}.js"] = sources.digest(str(index).encode())
    tree.update(subset)
    monkeypatch.setattr(review.supplemental, "TREE", sources.digest(sources.encode(subset)))
    monkeypatch.setattr(review.versions, "verify_tree", lambda data: review._require(data == tree))
    receipt = sources.encode(dict(records=records, hashes={k: sources.digest(v) for k, v in docs.items()}))
    monkeypatch.setattr(sources, "PIN", sources.digest(receipt))
    files.update(docs)
    files[sources.RECEIPT] = receipt
    files["tree.json"] = sources.encode(tree)
    path = tmp_path / review.NAME

    def repack():
        payload = review._pack(files)
        monkeypatch.setattr(review, "PIN", sources.digest(payload))
        path.write_bytes(payload)
        return path

    return files, repack


def test_exact_subtrees_and_only_original_license_texts(sample):
    files, repack = sample
    path = repack()
    assert review._pack(dict(reversed(files.items()))) == path.read_bytes()
    rows = review.collect(path)
    assert len(rows) == 25 and sum(bool(r["version"]) for r in rows.values()) == 10
    assert all(set(r) == {"version", "note", "texts"} and r["note"] for r in rows.values())
    assert all(rows[name]["texts"] == {} for name in review.PARTIAL)
    assert "CC0" in rows["string-hash"]["note"]
    assert rows["@next/font"]["version"] == "16.4.6"
    assert "fontkit" in rows["@next/font"]["note"]
    assert rows["react-server-dom-webpack-builtin"]["version"].endswith("+next.a4cea6aec5da")
    assert "미확인" in rows["lru-cache"]["note"]
    assert not rows["babel-packages"]["version"] and len(rows["babel-packages"]["texts"]) == 17
    texts = {key: value for item in rows.values() for key, value in item["texts"].items()}
    assert len(texts) == 27
    assert texts == {"next-sources/" + key: value for key, value in files.items() if key.endswith(".txt")}


@pytest.mark.parametrize("member", [
    "tree.json", sources.RECEIPT, "constants-browserify-0.txt",
    *(collector.RECEIPT.name for collector in review.PROOFS),
])
def test_updated_archive_pin_cannot_hide_member_substitution(sample, member):
    files, repack = sample
    files[member] = b"{}" if member.endswith(".json") else b"MIT"
    with pytest.raises(ValueError):
        review.collect(repack())


def test_replaced_compiled_module_still_fails_file_comparison(sample, monkeypatch):
    files, repack = sample
    tree = json.loads(files["tree.json"])
    tree["lru-cache/index.js"] = sources.digest(b"changed")
    files["tree.json"] = sources.encode(tree)
    monkeypatch.setattr(review.versions, "verify_tree", lambda data: None)
    with pytest.raises(ValueError):
        review.collect(repack())


def test_pin_and_file_set_are_both_required(sample):
    files, repack = sample
    path = repack()
    path.write_bytes(path.read_bytes() + b"appended")
    with pytest.raises(ValueError):
        review.collect(path)
    files["unknown.txt"] = b"declaration"
    with pytest.raises(ValueError):
        review.collect(repack())
