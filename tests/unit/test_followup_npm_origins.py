"""The evidence maps bytes to a package. It cannot grant an approval."""
import json
import os
from pathlib import Path
import shutil

import pytest

from scripts.portal_followup import npm_origins as npm


ROOT = Path(__file__).resolve().parents[2]
MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
CACHE = Path(os.environ.get("AUTOGRADE_FOLLOWUP_CACHE", ROOT / "build/sources53")).resolve() / "npm-origins"


def test_match_keeps_properties_boundaries_and_actual_numbers():
    mapped = {"arg": "n"}
    source = b"function f(arg){/* entry */ return arg.arg + 1;}"
    expected = b"function f(n){return n.arg+1}"
    assert npm._tokens(source, mapped) == npm._tokens(expected, {})
    for other in (b"functionf(n){return n.arg+1}", b"function f(n){return n.n+1}",
                  b"function f(n){return n.arg+2}"):
        assert npm._tokens(source, mapped) != npm._tokens(other, {})


@pytest.mark.parametrize("bad", [b"", b"A", b"ABAB", b"BA", b"A1B", b"AB1"])
def test_bad_module_boundary_or_changed_payload_rejected(bad):
    with pytest.raises(ValueError):
        npm._piece(bad, b"A2", b"A", b"B", {})


def test_acquire_never_overwrites_existing_evidence(tmp_path, monkeypatch):
    target = tmp_path.resolve() / next(iter(npm.INPUTS))
    target.write_bytes(b"changed")
    monkeypatch.setattr(npm.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected network"))
    with pytest.raises(ValueError, match="지문"):
        npm.acquire(target.parent)
    assert target.read_bytes() == b"changed"


def test_incorrect_download_rejected_before_writing(tmp_path, monkeypatch):
    class Download:
        stdout = b"wrong response"

    monkeypatch.setattr(npm.subprocess, "run", lambda *a, **kw: Download())
    with pytest.raises(ValueError, match="지문"):
        npm.acquire(tmp_path.resolve())
    assert not list(tmp_path.iterdir())


def _available():
    if not CACHE.is_dir() and "AUTOGRADE_FOLLOWUP_CACHE" not in os.environ:
        pytest.skip("Supply the pinned files in AUTOGRADE_FOLLOWUP_CACHE/npm-origins")


@pytest.mark.parametrize("key", npm.INPUTS)
def test_changed_cache_rejected_without_reading_delivery(key, tmp_path):
    _available()
    for file in npm.INPUTS:
        target = tmp_path / file
        if file == key:
            target.write_bytes(b"changed")
            break
        shutil.copyfile(CACHE / file, target)
    with pytest.raises(ValueError, match="지문"):
        npm.collect(tmp_path / "no-media", tmp_path.resolve())


@pytest.fixture(scope="module")
def evidence():
    _available()
    if not (MEDIA / npm.REVIEW / (npm.REVIEW + ".zip")).is_file() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply R10.49.53 server and review packs")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(npm.subprocess, "run", lambda *a, **kw: pytest.fail("collect must be offline"))
        rows, files = npm.collect(MEDIA, CACHE)
    assert {r["id"] for r in rows} == set(npm.NAMED)
    assert {key for row in rows for key in row["proof"]} == set(files)
    assert len(files) == 6
    listing = "".join(f"{npm.digest(files[path])}  {path}\n" for path in sorted(files))
    assert npm.digest(listing.encode()) == "82d2ce441496052c7b288df8f8004b895180cd295bba80d5ed2edc912ef09bdd"
    for row in rows:
        assert row["remaining"] and row["checks"]
        assert row["title"] == npm.NAMED[row["id"]]
        item = json.loads(files[row["proof"][0]])
        assert item["release"] == "R10.49.53" and item["id"] == row["id"]
        assert item["static_only"] and item["review_required"]
        assert not item["redistribution_approved"] and not item["release_notice_confirmed"]
    return {Path(k).stem: json.loads(v) for k, v in files.items()}


def test_installer_packages_and_declarations(evidence):
    inputs = evidence["inputs"]
    assert inputs["review_sha256"] == npm.REVIEW_SHA256
    pins = npm.catalog.expected(53)
    assert {n: o["sha256"] for n, o in inputs["archives"].items()} == {
        k: v for k, v in pins.items() if k != npm.catalog.update(53)}
    assert len(inputs["archives"]) == 6
    assert all(row["packages"]["next"]["sha256"] == npm.NEXT for row in inputs["archives"].values())
    assert set(inputs["inputs"]) == set(npm.INPUTS)
    for key in ("component-0114", "component-0201"):
        item = evidence[key]["evidence"]
        assert item["original_commit"] == npm.ADDED and item["lock_integrity"].startswith("sha512-")
        assert len(item["alias_files"]) == 2 and len(item["compiled"]) == 3
    assert evidence["component-0114"]["evidence"]["sha256"] == evidence["component-0043"]["sha256"]


def test_bundle_positions_and_distinct_generated_inputs(evidence):
    data = evidence["component-0093"]["evidence"]
    assert data["fontkit"]["map_entries"] == 112 and data["fontkit"]["git_matches"] == 110
    assert set(data["fontkit"]["map_only"]) == set(data["tables"])
    assert sorted((r["bytes"], r["deployed_offset"], r["regenerated"]) for r in data["tables"].values()) == [
        (7059, 717171, False), (43727, 673416, False)]
    assert data["dfa"]["git_matches"] == 1
    assert data["dfa"]["module_974"]["deployed_sha256"] == "817346f2c7c83493b6d579c90b6c2add7663ee6b06199e4d7e095b6ed5d73a3c"
    assert data["swc"]["start_byte"] == 529315
    assert len(data["brotli"]["headers"]) == 7
    assert set(data["brotli"]["other_symbol_offsets"]) == {"dec/huffman.js", "dec/streams.js", "decompress.js"}
    assert data["brotli"]["symbols_only"]
    store = evidence["component-0221"]["evidence"]
    assert len(store["static_references"]) == 4 and store["source"]["git_matches"] == 2
    assert store["binding"]["module_540_range_bytes_half_open"] == [21, 579]


def test_all_six_54_installers_and_their_review_are_bound_offline(monkeypatch):
    _available()
    release = npm.for_number(54)
    if not (MEDIA / release.review / (release.review + ".zip")).is_file():
        pytest.skip("Supply the R10.49.54 installation and review archives")
    monkeypatch.setattr(npm.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected subprocess"))
    rows, files = npm.collect(MEDIA, CACHE, number=54)
    assert {r["id"] for r in rows} == set(npm.NAMED) and len(files) == 6
    common = json.loads(files["npm-origins/inputs.json"])
    assert common["review_sha256"] == release.review_sha256 != npm.REVIEW_SHA256
    assert {n: d["sha256"] for n, d in common["archives"].items()} == {
        n: d for n, d in npm.catalog.expected(54).items() if n != npm.catalog.update(54)}
    for row in rows:
        item = json.loads(files[row["proof"][0]])
        assert item["release"] == "R10.49.54" and item["id"] == row["id"]
        assert item["review_required"] and not item["redistribution_approved"]


def test_unsupported_release_rejected_before_io(tmp_path):
    with pytest.raises(ValueError):
        npm.collect(tmp_path, tmp_path, number=52)
