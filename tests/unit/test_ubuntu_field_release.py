"""Verify the published Ubuntu field evidence without starting services."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu QA uses POSIX file descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets/ubuntu-field60"
MODES = {"install": 63, "update": 67, "capacity40": 67}
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import first_class as vm
    import first_class_verify as gate
    import check_compact_ubuntu as compact
    from scripts.portal_update import field_release as field, refresh_release as prior
finally:
    sys.path[:] = paths


def record(name):
    return json.loads((ASSETS / name).read_bytes(), object_pairs_hook=gate._unique)


def test_public_records_match_checksums_and_contain_no_raw_guest_data():
    pins = gate.base._sums((ASSETS / "SHA256SUMS").read_bytes())
    expected = {"amd64-offline.json"} | {f"{mode}/{name}.json" for mode in MODES
                                        for name in ("verified", "negative", "standard", "google")}
    assert set(pins) == expected == {p.relative_to(ASSETS).as_posix() for p in ASSETS.rglob("*")
                                     if p.is_file() and p.name != "SHA256SUMS"}
    for path, pin in pins.items():
        raw = (ASSETS / path).read_bytes()
        assert sha256(raw).hexdigest() == pin
        assert not any(marker in raw for marker in (b"/Users/", b"/home/", b"/tmp/", b"Bearer ", b"Set-Cookie:"))


@pytest.mark.parametrize("mode", MODES)
def test_ubuntu_receipts_and_rejected_cases(mode):
    assert gate.pair(60) == (prior, field)
    proof = record(f"{mode}/verified.json")
    assert proof["ok"] is proof["synthetic"] is proof["virtual_machine"] is True
    assert proof["release"] == field.VERSION and proof["mode"] == mode and proof["target"] == "ubuntu-arm64"
    assert proof["inputs_sha256"] == gate.input_pin(60, mode) != gate.input_pin(59, mode)
    assert proof["production_approved"] is proof["browser_tested"] is proof["external_google_account_tested"] is False
    assert proof["interruption_recovery_tested"] is (mode == "update")
    bad = record(f"{mode}/negative.json")
    assert bad["release"] == field.VERSION and bad["mode"] == mode
    assert bad["count"] == len(bad["rejected"]) == len(set(bad["rejected"]))
    assert {"mismatched-release", "missing-edition", "incomplete-cleanup"} <= set(bad["rejected"])
    assert set(proof["receipts"]) == {"standard.json", "google.json"}
    for filename, digest in proof["receipts"].items():
        edition = Path(filename).stem
        assert sha256((ASSETS / mode / filename).read_bytes()).hexdigest() == digest
        row = record(f"{mode}/{filename}")
        if mode == "capacity40":
            gate.validate_capacity(row, edition, mode, 60)
            assert row["refresh"]["samples"] == row["metrics"]["submissions"] == 80
            assert row["workers"] == 4 and row["physical_seats"] is proof["physical_seats"] is False
            assert f"{edition}/missing-privacy-check" in bad["rejected"]
            row["client_wheel_sha256"] = prior.WHEEL
            with pytest.raises(ValueError):
                gate.validate_capacity(row, edition, mode, 60)
        else:
            expected = gate.expected(edition, mode, 60)
            gate.base._exact(row, expected, edition)
            for name in ("unverified-backup", "missing-faculty-caption", "wrong-previous-best"):
                assert f"{edition}/{name}" in bad["rejected"]
            altered = deepcopy(row)
            altered["operations_board"]["verified_backup_baseline"] = 1
            with pytest.raises(ValueError):
                gate.base._exact(altered, expected, edition)
            if mode == "update":
                assert f"{edition}/missing-faculty-menu-rollback" in bad["rejected"]
                assert row["rollback"]["latest_score"] == 60 and row["rollback"]["previous_best"] == 100
                assert [s["release"] for s in row["account_checks"]["starts"]] == [
                    prior.VERSION, prior.VERSION, field.VERSION, prior.VERSION,
                ]


@pytest.mark.parametrize("mode", MODES)
def test_pinned_ubuntu_qa_inputs_are_reproducible(mode):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires original evaluation media")
    root = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    pins = gate.base._sums(vm.manifest(root, mode, release=60), gate.input_pin(60, mode))
    assert len(pins) == MODES[mode]
    assert pins["scripts/deploy/deploy.py"] == gate.FIELD_DEPLOY
    assert "tests/isolated/check_mac_field_release.py" in pins
    assert "scripts/portal_update/field_release.py" in pins
    assert ("tests/isolated/refresh_capacity.py" in pins) is (mode == "capacity40")
    # The old inputs, including their previous recovery probes, remain verifiable.
    legacy = gate.base._sums(vm.manifest(root, mode, release=59), gate.input_pin(59, mode))
    assert legacy["scripts/deploy/deploy.py"] == gate.BOARD_DEPLOY
    assert "tests/isolated/check_mac_field_release.py" not in legacy


def test_amd64_install_is_verified_separately_and_does_not_claim_service_start():
    result = record("amd64-offline.json")
    assert result["ok"] and result["release"] == field.VERSION
    assert result["architecture"] == "amd64" and result["ubuntu_image"] == compact.BASE
    assert result["started"] is result["install_network"] is result["production_approved"] is False
    assert set(result["editions"]) == {"standard", "google"}
    for edition, row in result["editions"].items():
        assert row["machine"] == "x86_64" and row["ubuntu"] == "24.04"
        assert row["server_sha256"] == field.ARCHIVES[edition] and row["wheel_sha256"] == field.WHEEL
        assert row["kit_sha256"] == gate.base._compact(field)[f"Autograde-Compact-{edition}-ubuntu-amd64.zip"]
        assert row["checked_files"] == gate.expected(edition, "install", 60)["checked_files"]
        assert row["shared_seat_route"] and row["score_refresh"]["timer_cases"] == 72
        assert row["recovery"]["matched_report"] is True and row["recovery"]["installed_modules"] == 5
        assert row["recovery"]["rejected"] == "restore_would_revive_data"


@pytest.mark.parametrize("release,mode", [(60, "capacity"), (60, "unknown"), (60.0, "update"), (62, "install")])
def test_unknown_guest_combinations_are_refused(release, mode):
    with pytest.raises(ValueError):
        gate.input_pin(release, mode)
