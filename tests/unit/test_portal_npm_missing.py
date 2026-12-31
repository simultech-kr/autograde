"""Check receipt provenance independently of the evidence page and its labels."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.portal_inventory import npm_missing as npm


def _synthetic():
    previous, components, entries = [], [], []
    for num, (group, name) in enumerate(sorted(npm.KEYS | {("npm", "next"), ("npm", "undici")}), 1):
        item = dict(group=group, name=name, version=f"v{num}", declared="MIT",
                    evidence=str(num) * 64, notices=[], targets=["test"])
        previous.append(dict(item, origin=name, integrity=f"digest-{num}"))
        components.append(dict(item, origin="source/web/package-lock.json", reference_id=f"component-{num:04d}",
                               lock_path=name, integrity=f"digest-{num}", issues=["review"]))
        if (group, name) in npm.KEYS:
            parent = name if group == "npm" else ("undici" if name == npm.FETCH else "next")
            wrapper = next(p for p in previous if p["name"] == parent)
            entries.append(dict(item, origin=name, npm_package=parent, npm_version=wrapper["version"],
                                npm_sha256=wrapper["evidence"], npm_integrity=wrapper["integrity"]))
    return components, previous, entries


def test_validates_reference_zip_before_parsing():
    with pytest.raises(ValueError, match="ZIP"):
        npm.collect([], b"not the reviewed ZIP")


@pytest.mark.parametrize("name,field", [
    ("next", "evidence"), ("undici", "integrity"), ("client-only", "lock_path"),
    ("@next/font", "reference_id"), (npm.BABEL, "version"), (npm.FETCH, "notices"),
    ("server-only", "declared"), ("unistore", "targets"), ("client-only", "issues"),
])
def test_mismatched_lock_or_record_denies_inheritance(name, field):
    components, previous, entries = _synthetic()
    assert len(list(npm._bind(components, previous, entries))) == 7
    target = next(c for c in components if c["name"] == name)
    target[field] = [] if field == "issues" else "different"
    with pytest.raises(ValueError, match="npm"):
        list(npm._bind(components, previous, entries))


@pytest.mark.parametrize("change", ["duplicate", "missing", "bad-parent", "missing-marker"])
def test_missing_or_ambiguous_paths_are_not_accepted(change):
    components, previous, entries = _synthetic()
    if change == "duplicate":
        components.append(deepcopy(components[0]))
    elif change == "missing":
        components = [r for r in components if r["name"] != "next"]
    elif change == "missing-marker":
        components.remove(next(r for r in components if r["name"] == "client-only" and r["group"] == "npm-nested"))
    else:
        entries[-1]["npm_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="npm"):
        list(npm._bind(components, previous, entries))


def test_matching_fetch_license_is_not_sufficient_to_inherit_the_version():
    files = {f"mod{n}.js": f"js{n}" for n in range(10)} | {"index.js": "current"}
    source = dict(parent_sha256="p", parent_version="8.14.1", independent_version_confirmed=False,
                  code_files=files, code_sha256="files",
                  comparison={"url": "comparison", "digests": {"LICENSE": "shared", "index.js": "different"}})
    record = dict(name=npm.FETCH, installed_files={**files, "LICENSE": "shared"},
                  npm_version="8.14.1", npm_sha256="p", attachments=["fetch.json"])
    with ZipFile(BytesIO(), "w") as archive:
        archive.writestr("web/fetch.json", json.dumps(source))
        result = npm._details(archive, record)
        assert result["independent_version_confirmed"] is False
        record["installed_files"]["index.js"] = "different"
        with pytest.raises(ValueError, match="fetch"):
            npm._details(archive, record)


def test_real_49_rows_preserve_originals_and_four_supplier_drafts():
    home = Path(__file__).resolve().parents[3] / "output"
    reference = home / "Autograde-Python-Review-R10.49.32.zip"
    inventory = home / "Autograde-Portal-Inventory-R10.49.49" / "report.json"
    if not reference.is_file() or not inventory.is_file():
        pytest.skip("Requires private packaging inputs")
    rows = json.loads(inventory.read_bytes())["components"]
    before = deepcopy(rows)
    evidence = npm.collect(rows, reference.read_bytes())
    assert rows == before and json.loads(json.dumps(evidence)) == evidence
    assert len(evidence) == 7 and all(r["review_required"] for r in evidence.values())
    by_id = {r["reference_id"]: r for r in rows}
    drafts, texts = set(), set()
    with ZipFile(reference) as archive:
        for key, item in evidence.items():
            row = by_id[key]
            assert row["issues"] and item["sources"] and item["remaining"]
            if row["group"] == "npm-nested":
                parent = by_id[item["parent_reference_id"]]
                assert parent["name"] == item["parent_name"] == item["package"]
                assert parent["version"] == item["parent_version"]
                assert parent["evidence"] == item["package_sha256"]
            else:
                assert "parent_reference_id" not in item
            assert all(path in archive.namelist() for path in item["sources"] + item["attachments"])
            texts.update(item["attachments"])
            if row["name"] in npm.REQUESTS:
                assert not item["release_notice_confirmed"] and not row["notices"]
                assert row["evidence"].encode() in archive.read(item["request_path"])
                drafts.add(item["request_path"])
            else:
                assert not item["independent_version_confirmed"] and row["version"] == ""
                assert "request_path" not in item
    assert len(texts) == 42 and len(drafts) == 4
    pair = [item for rid, item in evidence.items() if by_id[rid]["name"] == "client-only"]
    assert len(pair) == 2 and pair[0]["npm_sha256"] == pair[1]["npm_sha256"]
    assert pair[0]["package_sha256"] != pair[1]["package_sha256"]
    assert pair[0]["request_path"] == pair[1]["request_path"]
