"""Offline evidence checks for .59 ARM64 kits and the 40-seat HTTPS trial."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu institutional testing uses POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/testing/assets/refresh-linux59"
MODES = {"install": (61, 78), "update": (65, 86), "capacity40": (65, 58)}
saved = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import first_class as vm
    import first_class_verify as gate
    from scripts.portal_update import refresh_release as spec
finally:
    sys.path[:] = saved


def read(mode, name):
    return json.loads((DATA / mode / (name + ".json")).read_bytes(), object_pairs_hook=gate._unique)


def test_public_results_are_only_the_twelve_checked_aggregate_files():
    contents = (DATA / "SHA256SUMS").read_bytes()
    table = gate.base._sums(contents, "c644bdd02a7cc32610f6da20f6804df788a7dd95c2d3fd4edfe5272026d85886")
    names = {f"{mode}/{file}.json" for mode in MODES for file in ("standard", "google", "negative", "verified")}
    assert set(table) == names
    assert {p.relative_to(DATA).as_posix() for p in DATA.rglob("*") if p.is_file()} == names | {"SHA256SUMS"}
    for path, digest in table.items():
        assert not (DATA / path).is_symlink()
        assert sha256((DATA / path).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("mode", MODES)
def test_release_guest_and_both_edition_receipts(mode):
    summary = read(mode, "verified")
    assert summary["inputs_sha256"] == gate.input_pin(59, mode) != gate.input_pin(58, mode)
    assert summary["release"] == spec.VERSION and summary["mode"] == mode
    assert summary["target"] == "ubuntu-arm64" and re.fullmatch("[a-f0-9]{64}", summary["guest_log_sha256"])
    assert summary["virtual_machine"] is summary["synthetic"] is summary["ok"] is True
    assert summary["production_approved"] is summary["browser_tested"] is summary["external_google_account_tested"] is False
    assert summary["interruption_recovery_tested"] is (mode == "update")
    assert set(summary["receipts"]) == {"standard.json", "google.json"}
    broken = read(mode, "negative")
    assert broken["count"] == len(set(broken["rejected"])) == MODES[mode][1]
    assert broken["release"] == spec.VERSION and broken["mode"] == mode
    assert {"wrong-staged-payload", "incomplete-cleanup", "mismatched-release"} <= set(broken["rejected"])
    for edition in ("standard", "google"):
        file = edition + ".json"
        assert sha256((DATA / mode / file).read_bytes()).hexdigest() == summary["receipts"][file]
        result = read(mode, edition)
        if mode == "capacity40":
            assert summary["students_per_edition"] == 40 and summary["waves_per_edition"] == 2
            assert summary["physical_seats"] is False
            gate.validate_capacity(result, edition, mode, 59)
            assert result["compact_sha256"] == read("install", edition)["kit_sha256"]
            assert result["refresh"]["samples"] == result["metrics"]["portal_results"] == 80
            for case in ("untested-timer", "invalid-publication-delay", "unexpected-cadence", "partial-lag-sample"):
                assert edition + "/" + case in broken["rejected"]
            continue
        gate.base._exact(result, gate.expected(edition, mode, 59), edition)
        assert result["operations_board"]["browser"] is None
        for case in ("unprivileged-board", "cacheable-board", "scope-not-checked", "swapped-scores"):
            assert edition + "/" + case in broken["rejected"]
        if mode == "update":
            assert result["course_start"]["old_score_controls_restored"] is True
            assert result["rollback"]["latest_score"] == 60 and result["previous_best"] == 100
            assert edition + "/missing-score-controls-rollback" in broken["rejected"]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_inconsistent_refresh_results_are_rejected(edition):
    original = read("capacity40", edition)
    with pytest.raises(ValueError):
        gate.validate_capacity(original, edition, "capacity40", 58)
    with pytest.raises(ValueError):
        gate.validate_capacity(original, edition, "capacity", 59)
    for change in (
        {"pauses": {"3": True}}, {"pauses_after_minute": {"15": 65536}},
        {"published_after_minute": 0, "late_publication_to_visible_seconds": {"max": 1, "p95": 1}},
        {"publication_to_visible_seconds": {"max": 1, "p95": 2}}, {"private": "synthetic"},
    ):
        bad = deepcopy(original)
        bad["refresh"].update(change)
        with pytest.raises(ValueError):
            gate.validate_capacity(bad, edition, "capacity40", 59)


@pytest.mark.parametrize("mode", MODES)
def test_ubuntu_media_recreates_exact_guest_inventory_when_available(mode):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires archived server, update and offline classroom media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    listing = gate.base._sums(vm.manifest(media, mode, release=59), gate.input_pin(59, mode))
    assert len(listing) == MODES[mode][0]
    assert listing["scripts/deploy/deploy.py"] == gate.BOARD_DEPLOY
    for edition in ("standard", "google"):
        name = f"Autograde-Server-{spec.VERSION}-{edition}-ubuntu-arm64.zip"
        assert listing[f"media/Autograde-Server-{spec.VERSION}/{name}"] == spec.DELIVERIES[name]
    assert ("tests/isolated/refresh_capacity.py" in listing) == (mode == "capacity40")
    assert ("tests/isolated/check_portal_latency.py" in listing) == (mode == "capacity40")
