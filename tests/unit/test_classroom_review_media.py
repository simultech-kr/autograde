"""On-demand Classroom review must match an independent issue list, not just a version label."""
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The reviewed media reader uses POSIX", allow_module_level=True)

from scripts import build_classroom_review as tool
from scripts.classroom55 import distribution_review as desk, review_media as media

V = "R10.49.60"


@pytest.mark.parametrize("number", [58, 61, 59.0, "60", True])
def test_rejects_unpinned_release_before_reading(tmp_path, number):
    with pytest.raises(ValueError, match="검토판"):
        desk.collect(tmp_path, tmp_path / "missing", number)


def test_does_not_fall_back_to_previous_catalog(tmp_path, monkeypatch):
    old = Path(__file__).resolve().parents[2] / "docs/testing/assets/classroom59/components.json"
    monkeypatch.setattr(media, "reconstruct", lambda *args: (json.loads(old.read_bytes()), {}))
    with pytest.raises(ValueError, match="발행 시점"):
        desk.collect(tmp_path, tmp_path / "missing", 60)


def test_mismatched_serialization_aborts_before_opening_zip(tmp_path, monkeypatch):
    monkeypatch.setattr(media.kits, "assemble", lambda *args: {"example": b"changed"})
    with pytest.raises(ValueError, match="수령 목록"):
        media.reconstruct(tmp_path, 60)
    assert not list(tmp_path.iterdir())


def test_review_zip_root_and_receipts_bind_to_release(tmp_path):
    out = tmp_path.resolve() / "copy.zip"
    files = {"review.json": b"{}", "notices/test.txt": b"text"}
    created = tool.portable(out, files, number=60, check=False)
    assert tool.portable(out, files, number=60, check=True) == created
    with ZipFile(out) as z:
        assert z.read(f"Autograde-Classroom-Review-{V}/review.json") == b"{}"
    with pytest.raises(ValueError):
        tool.portable(out, files, number=59, check=True)


@pytest.mark.parametrize("change", [
    "none", "targets", "issue", "removed", "profile", "missing", "wrong_zip", "inventory", "path", "label",
])
def test_bind_profiles_cases_and_original_inventory_bytes(tmp_path, monkeypatch, change):
    from scripts import build_portal_sources as sources

    root = tmp_path.resolve()
    provenance = root / f"Autograde-Provenance-{V}"
    provenance.mkdir()
    folder = root / f"Autograde-Review-{V}" / "sbom"
    folder.mkdir(parents=True)
    servers = {str(i): {"title": f"case {i}", "sha256": str(i) * 64} for i in range(43)}
    profiles, sizes = {}, []
    for edition in media.kits.guide.EDITIONS:
        for target in media.kits.guide.TARGETS:
            key = edition + "/" + target
            pin = media.kits.digest(key.encode())
            profiles[key] = dict(source_server_sha256=pin, review_ids=sorted(servers))
            filename = key.replace("/", "-") + ".cdx.json"
            (folder / filename).write_bytes(key.encode())
            sizes.append(dict(key=key, sha256=pin, cases=sorted(servers),
                              bom="sbom/" + filename, bom_sha256=pin))
    cases = [dict(id=k, targets=list(profiles), **v) for k, v in servers.items()]
    source = dict(cases=cases, profiles=sizes, release=V)
    if change == "targets":
        cases[0]["targets"].pop()
    elif change == "issue":
        cases[0]["title"] = "relabelled"
    elif change == "removed":
        cases.pop()
    elif change == "profile":
        sizes[0]["cases"].pop()
    elif change == "missing":
        sizes.pop()
    elif change == "wrong_zip":
        sizes[0]["sha256"] = sizes[1]["sha256"]
    elif change == "inventory":
        (folder.parent / sizes[0]["bom"]).write_bytes(b"modified")
    elif change == "path":
        sizes[0]["bom"] = sizes[1]["bom"]
    elif change == "label":
        source["release"] = "R10.49.59"
    data = desk.encoded(source)
    (provenance / "index.json").write_bytes(data)
    monkeypatch.setattr(sources, "index_pin", lambda number: media.kits.digest(data))
    if change == "none":
        evidence = media.server_evidence(root, 60, profiles, servers)
        assert evidence["inventories"].keys() == profiles.keys() and evidence["matched_cases"] == 43
        assert evidence["full_sbom"] is False
    else:
        with pytest.raises(ValueError):
            media.server_evidence(root, 60, profiles, servers)


def test_review_reconstructs_without_retaining_installers():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to original installation media")
    root = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    supplement = root / "Autograde-Python-R10.49.17-components/sources/Autograde-Pip-Vendor-Review.zip"
    before = set(root.iterdir())
    report, texts = desk.collect(root, supplement, 60)
    assert before == set(root.iterdir())
    assert report["release"] == report["helpers"]["release"] == V
    assert report["sums_sha256"] == media.receipt.INDEXES[60]
    assert report["components_sha256"] == desk.CATALOGS[60]
    assert all(report[key] is False for key in desk.APPROVALS)
    assert report["server_evidence"]["inventories"].keys() == report["profiles"].keys()
    assert report["server_evidence"]["matched_cases"] == len(report["server_review"]) == 43
    assert report["helpers"]["seats"]["program"] == f"Autograde-Seats-{V}.pyz"
    assert sum(len(p["review_ids"]) for p in report["profiles"].values()) == 203
    assert len(texts) == 109 and report["supplement"]["notice_count"] == 21
    assert len(tool.artifacts(report, texts)) == 114
