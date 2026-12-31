"""Compare the public, aggregate results with the exact installed trial. No live server."""
from base64 import b64encode
from hashlib import sha256
import json
import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets"


def _load(filename):
    data = json.loads((ASSETS / filename).read_bytes())
    assert data["production_approved"] is False
    return data


def _seconds(data):
    assert set(data) == {"p95", "max"}
    assert all(type(v) in (float, int) and math.isfinite(v) for v in data.values())
    assert 0 < data["p95"] <= data["max"]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_class_matches_installed_gradebook_edition(edition):
    reference = _load(f"grade175/replace-{edition}.json")
    row = _load(f"grade177/{edition}.json")
    expected = {k: reference[k] for k in (
        "archive_sha256", "release_id", "wheel_sha256", "source_files", "source_commit", "image")}
    expected.update(operator_zip=edition, platform="macos", local_https=True, worker_count=2,
                    google_available=edition == "google", modified=False, production_approved=False,
                    passed=True, synthetic=True, hardware_seats=0, students=40, web=20, ide=20,
                    published=80, submissions=80, verified_backup_receipts=80, exports=["latest", "best"],
                    gradebook_students=40, gradebook_roundtrip=True, replays=8, routes=[reference["routes"][0]])
    assert len(expected["routes"][0]["https"]) == 8
    assert all(v is True for side in expected["routes"][0].values() for v in side.values())
    if row["scratch_removed"] is False:
        expected.update(scratch_removed=False, retained_empty_directories=4)
    else:
        expected.update(scratch_removed=True)
    assert type(row["bytes"]) is int and row["bytes"] > 0
    for key in ("bytes", "setup_seconds", "first", "second"):
        expected[key] = row[key]
    # Reject unexpected fields (including paths, login tokens or individual records).
    assert json.dumps(row, sort_keys=True) == json.dumps(expected, sort_keys=True)
    _seconds(row["setup_seconds"])
    for key, retries in (("first", 8), ("second", 0)):
        wave = row[key]
        assert set(wave) == {"receipt_seconds", "visible_seconds", "replays"}
        assert type(wave["replays"]) is int and wave["replays"] == retries
        for field in ("receipt_seconds", "visible_seconds"):
            _seconds(wave[field])
        assert all(wave["receipt_seconds"][k] <= wave["visible_seconds"][k] for k in ("p95", "max"))


def test_local_worksheet_matches_browser_result():
    report = _load("grade177/browser.json")
    assert report["offline"] is report["passed"] is report["synthetic"] is True
    assert report["stale_read_ignored"] is report["print_hides_issues"] is True
    assert report["widths"] == [360, 1366] and report["themes"] == ["light", "dark"]
    assert report["counts"] == [20, 40, 60] and report["views"] == 4
    assert report["external_requests"] == 0 and report["rejected"] == 19
    page = (ROOT / "docs/guide/class-scores.html").read_text()
    for tag in ("style", "script"):
        source = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
        pin = b64encode(sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in page
    assert "default-src 'none'" in page and "form-action 'none'" in page
