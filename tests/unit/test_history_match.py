"""Recheck current and identically named older installers without running a server."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX supplier review", allow_module_level=True)

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_history_supply as supply
finally:
    sys.path[:] = saved

app = supply.app
match = app.match


def test_old_comparison_remains_independent():
    old = app.previous
    assert old.VERSION == "e0d6c0c18db4" and match.VERSION == "3405e7cc80d5"
    assert old.intake.PORTAL != match.intake.PORTAL
    for ed in match.EDITION:
        assert old.intake.server(ed) == match.intake.server(ed)
    assert match.RECEIPT != old.RECEIPT and match.NAME != old.NAME
    assert old.embedded_markers.base is not match.embedded_markers.base
    assert match.prepare is app.prepare and old.prepare is not app.prepare


def test_no_media_needed_for_record_only_review(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("checked stored receipts by opening external files")
    monkeypatch.setattr(app, "prepare", reject)
    result = supply.check()
    assert result["passed"] and len(result["profiles"]) == 6
    assert result["recorded_mismatches"] == 18 and result["without_supplement"] == ["client-only"]
    assert all(result[key] is False for key in (*match.FLAGS, "current_checked", "media_checked",
                                               "request_sent", "seat_binaries_checked", "browser_replayed"))
    with pytest.raises(ValueError, match="--media"):
        supply.check(current=True)


@pytest.mark.parametrize("name", supply.PINS)
def test_receipts_are_pinned(tmp_path, monkeypatch, name):
    folder = tmp_path.resolve()
    for key in supply.PINS:
        path = key + ".json"
        raw = (app.EVIDENCE / path).read_bytes()
        (folder / path).write_bytes(raw + (b" " if key == name else b""))
    monkeypatch.setattr(app, "EVIDENCE", folder)
    with pytest.raises(ValueError):
        supply.check()


@pytest.mark.parametrize("path,value", [
    ("browser.match.mismatches", 17), ("browser.match.passed", 1), ("components.production_approved", 0),
    ("supplier.release", app.previous.VERSION), ("notices.sha256", "0" * 64),
    ("match.delivery_signature_checked", True), ("schema.specVersion", "1.5"),
    ("schema.document_sha256", {}), ("browser.match.profiles", {}),
    ("components.profiles.google-ubuntu-amd64.bom_sha256", "1" * 64),
])
def test_mixed_or_ambiguous_evidence_is_rejected(monkeypatch, path, value):
    evidence = supply._records()
    *keys, field = path.split(".")
    item = evidence
    for key in keys:
        item = item[key]
    item[field] = value
    monkeypatch.setattr(supply, "_records", lambda: evidence)
    with pytest.raises(ValueError):
        supply.check()


@pytest.mark.parametrize("target", ["index", "notice"])
def test_wrong_version_refused_before_rebuilding_profiles(tmp_path, monkeypatch, target):
    folder = tmp_path.resolve()
    monkeypatch.setattr(app, "_prepare", lambda media: pytest.fail("unexpected full comparison"))
    if target == "index":
        (folder / app.supplier.INDEX).write_bytes(b"previous version")
    else:
        monkeypatch.setattr(app.notices, "digest", lambda raw: app.INDEX)
        (folder / app.supplier.INDEX).write_bytes(b"placeholder")
        monkeypatch.setattr(match, "RECEIPT", app.previous.RECEIPT)
    with pytest.raises(ValueError):
        app.prepare(folder)


@pytest.fixture(scope="module")
def kit(tmp_path_factory):
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    root = Path(path or app.ROOT.parent / "output").resolve()
    if not path and not (root / match.NAME).is_file():
        pytest.skip("Supply the two reviewed installers and source kits.")
    data = app.prepare(root)
    evidence = supply._records()
    assert match.verify_page(root, data) == evidence["match"]
    components = root / match.FOLDER
    inv = match._reference(components / "inventory.json", app.INVENTORY)
    refs, texts = match.supplemental_sources.collect(root, inv)
    for file in (components / "notices").glob("*.txt"):
        texts[file.stem] = file.read_bytes()
    dest = tmp_path_factory.mktemp("downloads").resolve()
    downloads = {}
    for key, row in inv["profiles"].items():
        _, body, _ = app.notices._profile(key, inv, refs, texts)
        report = dest / (key + ".txt")
        report.write_bytes(body)
        downloads[key] = dict(installer=root / match.intake.PORTAL / match.intake.server(row["edition"]),
                              bom=components / row["bom"], report=report)
    return root, data, downloads, evidence


@pytest.mark.parametrize("ed", match.EDITION)
@pytest.mark.parametrize("target", match.TARGETS)
def test_correct_profile_agrees_with_browser_and_rejects_old_zip_and_crossed_downloads(kit, ed, target):
    root, data, downloads, evidence = kit
    key = ed + "-" + target
    paths = downloads[key]
    result = match.compare(data, ed, target, paths)
    assert result["files_match"] and not result["production_approved"] and not result["request_sent"]
    assert sha256(match.encode(result)).hexdigest() == evidence["browser"]["match"]["profiles"][key]
    older = root / app.previous.intake.PORTAL / paths["installer"].name
    assert older.is_file()
    other = downloads[next(k for k in downloads if k.startswith(ed + "-") and k != key)]
    for kind, file in (("installer", older), ("report", other["report"]), ("bom", other["bom"])):
        with pytest.raises(ValueError, match=match.LABELS[kind]):
            match.compare(data, ed, target, {**paths, kind: file})
