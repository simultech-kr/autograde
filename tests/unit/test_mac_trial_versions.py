"""Offline version provenance for the Mac classroom's precompiled web files."""
from collections import Counter
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import collect_mac_trial_versions as collect, mac_trial_versions as versions
    from scripts import mac_trial_inventory as inventory, mac_trial_sources as sources
finally:
    sys.path.pop(0)


def test_checked_inputs_keep_aliased_and_mixed_packages_distinct():
    data = versions.read_receipt()
    assert Counter(entry["kind"] for entry in data.values()) == {
        "reproduced": 6, "runtime": 6, "discrepancy": 1, "reference": 118, "unresolved": 6,
    }
    assert data["loader-utils2"]["input_version"] == "2.0.4"
    assert data["loader-utils3"]["input_version"] == "3.1.3"
    assert data["babel"]["input_name"] == "@babel/core"
    assert data["source-map08"]["input_name"] == "source-map"
    assert data["ci-info"]["input_revision"] and "input_version" not in data["ci-info"]
    assert data["lru-cache"] == {"name": "lru-cache", "kind": "unresolved"}
    assert data["react-experimental"]["input_version"].startswith("0.0.0-experimental-")
    assert data["react-server-dom-webpack-experimental"]["kind"] == "unresolved"


def test_receipt_is_pinned_before_any_use(tmp_path, monkeypatch):
    target = tmp_path / "versions.json"
    target.write_bytes(versions.RECEIPT.read_bytes() + b" ")
    monkeypatch.setattr(versions, "RECEIPT", target)
    with pytest.raises(ValueError):
        versions.read_receipt()


def test_no_untrusted_tgz_parsing_or_elsewhere_in_lockfile():
    with pytest.raises(ValueError):
        collect.compiled(b"invalid")
    source = "\n  .:\n      lib:\n        specifier: 1\n        version: 1.2.3\n"
    source += "\n  packages/next:\n      lib:\n        specifier: 2\n        version: 2.3.4(peer@3)\n"
    assert collect.importer(source, ".") == {"lib": "1.2.3"}
    assert collect.importer(source, "packages/next") == {"lib": "2.3.4"}


@pytest.mark.parametrize("target", ["", "var Ke=\"8.14.0\";", "version:8.14.0", "/*! library v8.14.0 */",
                                    'var Ke="8.14.0";K.acorn={Parser:K,version:Ke,' * 2])
def test_only_one_explicit_version_field(target):
    with pytest.raises(ValueError):
        versions.label("acorn", lambda _: target.encode())


def apply(path, text):
    proof = versions.read_receipt()[path]
    row = dict(group="next", name=proof["name"], version="", notices=[], license="MIT")
    versions.apply(row, proof, path, {path + "/index.js": sources.digest(text)}, lambda _: text)
    return row, inventory._component(row, 1)


def test_label_can_match_a_reference_without_inventing_an_npm_identity():
    source = b'var Ke="8.14.0";K.acorn={Parser:K,version:Ke,'
    row, item = apply("acorn", source)
    assert item["version"] == "8.14.0" and "purl" not in item
    assert row["version_proof"]["offset"] == source.index(b"8.14.0")
    assert row["version_proof"]["files"] == 1 and "hashes" not in item
    with pytest.raises(ValueError):
        apply("acorn", source.replace(b"8.14", b"8.15"))


def test_discrepancy_and_reference_keep_the_version_empty():
    for path, data in [("punycode", b'const v={version:"2.1.0",ucs2:'), ("loader-utils2", b"")]:
        row, item = apply(path, data)
        assert "version" not in item and "purl" not in item
        proof = row["version_proof"]
        if path == "punycode":
            assert proof["runtime"] == "2.1.0" and proof["input_version"] == "2.1.1"
        row["version"] = proof["input_version"]
        with pytest.raises(ValueError):
            inventory._component(row, 1)


def test_reproduced_digest_and_every_member_are_required():
    with pytest.raises(ValueError):
        apply("scheduler", b"extra")
    with pytest.raises(ValueError):
        versions.verify_tree({f"test{n}": "1" * 64 for n in range(1112)})
    entry = versions.read_receipt()["react"]
    expected = {"index.js": "7" * 64}
    entry["expected_sha256"] = sources.digest(sources.encode(expected))
    row = dict(group="next", name="react-builtin", version="", notices=[], license="")
    versions.apply(row, entry, "react", {"react/index.js": "7" * 64}, None)
    assert row["version"] == entry["input_version"] and "purl" not in inventory._component(row, 1)


def test_alias_or_name_substitution_is_rejected():
    with pytest.raises(ValueError):
        versions.apply({"name": "other", "version": ""}, versions.read_receipt()["acorn"],
                       "acorn", {"acorn/a": "0" * 64}, None)
