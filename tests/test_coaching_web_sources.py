"""Offline web evidence remains tied to the R10.49.32 reference, even on identical package names."""
from base64 import b64encode
from hashlib import sha256, sha512
import json
from pathlib import Path
import posixpath
import re

import pytest

from scripts import coaching_web_sources as web


OUTPUT = Path(__file__).resolve().parents[2] / "output"
CLASSROOM = OUTPUT / "Autograde-Python-Classroom-R10.49.32"
PRIOR = OUTPUT / "Autograde-Python-Distribution-Review-R10.49.29"
DEPS = OUTPUT / "Autograde-Python-R10.49.19/operations/offline"


@pytest.fixture(scope="module")
def evidence():
    roots = [CLASSROOM, PRIOR, DEPS, OUTPUT / "Autograde-Python-R10.49.17-review-v2",
             OUTPUT / "Autograde-Python-R10.49.17-supplement"]
    if not all(p.is_dir() for p in roots):
        pytest.skip("Requires separate frozen release inputs")
    files = web.collect(CLASSROOM, PRIOR, DEPS)
    return files, json.loads(files["index.json"])


def test_pending_rows_and_installed_files(evidence):
    files, index = evidence
    target = json.loads((CLASSROOM / "review-targets.json").read_bytes())
    expected = [t for t in target["components"] if t["group"] in web.GROUPS]
    assert index["release"] == "R10.49.32"
    assert len(index["items"]) == len(expected) == 25
    assert len(index["scopes"]) == 4
    assert all(scope["review_items"] == 23 for scope in index["scopes"].values())
    assert all(index[k] is False for k in ("license_review_complete", "production_approved",
                                          "redistribution_approved", "signed", "full_sbom"))
    for item, original in zip(index["items"], expected, strict=True):
        assert original.items() <= item.items()
        assert item["finding"] and item["remaining"]
        assert item["status"] == "pending" and item["review_required"] is True
        assert item["installed_files"][Path(item["entry"]).name] == item["entry_sha256"]
        assert set(item["attachments"]) <= set(item["supporting_files"]) <= files.keys()
        assert item["page"].split("#")[1] in files["START.html"].decode()
        for notice in item["notices"]:
            assert sha256(files[notice]).hexdigest() == Path(notice).stem
    rows = index["items"]
    assert index["missing_text"] == 5
    assert sorted(r["name"] for r in rows if not r["notices"]) == [
        "@next/font", "client-only", "client-only", "server-only", "unistore"]
    assert index["missing_version"] == 2
    assert {r["name"] for r in rows if not r["version"]} == {"babel-packages", "undici/lib/web/fetch"}
    clients = [r for r in rows if r["name"] == "client-only"]
    assert clients[0]["installed_files"] == clients[1]["installed_files"]
    assert clients[0]["evidence"] != clients[1]["evidence"]
    for row in rows:
        if "reproduction" in row:
            assert row["reproduction"]["files"] == row["installed_files"]


def test_native_sources_and_local_links(evidence):
    files, index = evidence
    assert index["rust"]["by_platform"] == {"macos-arm64": 256, "ubuntu-amd64": 262}
    original = json.loads(files["rust/index.json"])
    extra = json.loads(files["rust/review.json"])["rows"]
    assert len(original) == 265 and len(extra) == 70
    assert {k for k, v in original.items() if not v["files"]} == set(extra)
    assert index["rust"]["unresolved"] == ["parcel_sourcemap-2.1.1", "swc_sourcemap-10.0.2"]
    for key, entry in extra.items():
        assert original[key]["checksum"] == entry["crate_sha256"]
        if entry["kind"] == "unresolved":
            assert not entry["references"]
    for key, raw in files.items():
        assert not Path(key).is_absolute() and ".." not in Path(key).parts
        if key.endswith(".html"):
            for link in re.findall('href="([^"]+)"', raw.decode()):
                assert posixpath.normpath(posixpath.join(posixpath.dirname(key), link)) in files
        if key.startswith("rust/") and key.endswith(".txt"):
            assert sha256(raw).hexdigest() == Path(key).stem


def test_refuse_modified_targets_without_release_artifacts(tmp_path):
    (tmp_path / "review-targets.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="review-targets.json"):
        web.collect(tmp_path, tmp_path, tmp_path)


@pytest.mark.parametrize("field", ["version", "integrity", "resolved", "manifest", "data"])
def test_tarball_must_match_both_the_lock_and_transfer(field):
    raw = b"frozen package"
    sri = "sha512-" + b64encode(sha512(raw).digest()).decode()
    record = dict(name="test", source_url="example", version="1", integrity=sri, evidence=sha256(raw).hexdigest())
    lock = dict(version="1", resolved="example", integrity=sri)
    manifest = "sha512:" + sha512(raw).hexdigest()
    web._check_package(raw, record, lock, manifest)
    if field == "manifest":
        manifest += "0"
    elif field == "data":
        raw += b"!"
    else:
        lock[field] += "!"
    with pytest.raises(ValueError, match="test"):
        web._check_package(raw, record, lock, manifest)
