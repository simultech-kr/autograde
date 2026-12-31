"""Independent checks for retained Ubuntu .61 evidence. Requires no VM or student data."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu QA uses POSIX descriptors", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs/testing/assets/ubuntu-68"
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import check_amd64_ide_release as x86
    import first_class as arm
    import first_class_verify as gate
    import ide_rehearsal as suite
    import ubuntu_ide_report as report
    from scripts.portal_update import ide_release as spec
finally:
    sys.path[:] = paths


def record(path):
    return json.loads((ASSETS / path).read_bytes(), object_pairs_hook=gate._unique)


def test_report_is_reproducible_offline_and_browser_check_matches_these_bytes():
    html = report.render(ASSETS / "capacity40")
    assert html.encode() == (ASSETS / "index.html").read_bytes()
    assert "<script" not in html and "https://" not in html and html.count("<svg ") == 4
    browser = record("browser.json")
    assert browser["report_sha256"] == sha256(html.encode()).hexdigest()
    assert browser["guest_browser_tested"] is browser["horizontal_overflow"] is False
    assert browser["chrome_offline"] is True and browser["external_requests"] == 0
    assert browser["checked_timing_cells"] == 20 and browser["charts"] == 4
    assert {320, 375, 768, 992, 993, 1366} <= set(browser["widths"])
    assert browser["themes"] == ["light", "dark"]


def test_report_refuses_mixed_releases_and_wrong_edition(tmp_path):
    student = ASSETS / "capacity40/standard.json"
    for name in ("standard", "google"):
        (tmp_path / f"{name}.json").write_bytes(student.read_bytes())
    with pytest.raises(ValueError):
        report.render(tmp_path)
    old = ASSETS.parent / "ubuntu-field60/capacity40/google.json"
    (tmp_path / "google.json").write_bytes(old.read_bytes())
    with pytest.raises(ValueError):
        report.render(tmp_path)


def test_publication_has_only_verified_records_and_the_offline_view():
    pins = gate.base._sums((ASSETS / "SHA256SUMS").read_bytes())
    expected = {f"{mode}/{key}.json" for mode in suite.MODES for key in ("standard", "google", "verified", "negative")}
    expected.update(("amd64-offline.json", "index.html", "browser.json"))
    assert set(pins) == expected == {p.relative_to(ASSETS).as_posix() for p in ASSETS.rglob("*")
                                     if p.is_file() and p.name != "SHA256SUMS"}
    for path, pin in pins.items():
        raw = (ASSETS / path).read_bytes()
        assert sha256(raw).hexdigest() == pin
        assert not any(marker in raw for marker in (b"/Users/", b"/home/", b"/tmp/", b"Bearer ", b"Set-Cookie:"))


@pytest.mark.parametrize("mode", suite.MODES)
def test_both_ubuntu_guest_receipts_are_bound_to_the_release_and_their_mode(mode):
    assert gate.pair(61) == (spec.previous, spec)
    proof = record(f"{mode}/verified.json")
    assert proof["ok"] is proof["synthetic"] is proof["virtual_machine"] is True
    assert proof["release"] == spec.VERSION and proof["mode"] == mode and proof["target"] == "ubuntu-arm64"
    assert proof["inputs_sha256"] == gate.input_pin(61, mode) != gate.input_pin(60, mode)
    assert proof["production_approved"] is proof["browser_tested"] is proof["external_google_account_tested"] is False
    assert proof["interruption_recovery_tested"] is (mode == "update")
    bad = record(f"{mode}/negative.json")
    assert bad["release"] == spec.VERSION and bad["mode"] == mode
    assert bad["count"] == len(bad["rejected"]) == len(set(bad["rejected"]))
    assert {"mismatched-release", "missing-edition", "incomplete-cleanup"} <= set(bad["rejected"])
    assert set(proof["receipts"]) == {"standard.json", "google.json"}
    for name, digest in proof["receipts"].items():
        edition = Path(name).stem
        assert sha256((ASSETS / mode / name).read_bytes()).hexdigest() == digest
        row = record(f"{mode}/{name}")
        if mode == "capacity40":
            gate.validate_capacity(row, edition, mode, 61)
            assert row["metrics"]["portal_results"] == 80 and row["metrics"]["previous_verified"] == 40
            assert row["metrics"]["web_submissions"] == 80 and row["metrics"]["ide_claims"] == 0
            continue
        gate.base._exact(row, gate.expected(edition, mode, 61), edition)
        assert proof["cross_login_browser_scope_tested"] is False
        assert row["ide_backup_status"] == {"checkpoints": "same", "extensions": "same"}
        if mode == "update":
            assert edition + "/unchecked-rollback-bytes" in bad["rejected"]
            assert [reader["submission_receipts"] for reader in row["restore_readers"]] == [2, 2, 2, 3, 3, 3]
            assert row["student_latest_and_previous_best"] == [[100, 60], [60, 100]]
        else:
            assert edition + "/boolean-vsix-count" in bad["rejected"]
            assert [item["action"] for item in row["ide_history"]] == ["rehearse", "restore", "rehearse"]
            assert row["student_latest_and_previous_best"] == [60, 100]


@pytest.mark.parametrize("mode", suite.MODES)
def test_rebuild_original_guest_manifest_from_authoritative_media(mode):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Requires original evaluation media")
    root = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve(strict=True)
    pins = gate.base._sums(arm.manifest(root, mode, release=61), gate.input_pin(61, mode))
    assert pins["scripts/deploy/deploy.py"] == gate.IDE_DEPLOY
    assert "scripts/portal_update/ide_release.py" in pins
    assert ("tests/isolated/refresh_capacity.py" in pins) is (mode == "capacity40")
    assert ("tests/isolated/ide_vm_install.py" in pins) is (mode == "install")
    assert ("tests/isolated/ide_update_payload.py" in pins) is (mode != "capacity40")
    assert any(p.endswith(spec.UPDATE) for p in pins) is (mode == "update")


@pytest.mark.parametrize("release,mode", [(61.0, "update"), (61, "capacity"), (61, "unknown"), (55, "install")])
def test_no_unknown_release_or_class_size(release, mode):
    with pytest.raises(ValueError):
        gate.input_pin(release, mode)


@pytest.mark.parametrize("path,value", [
    ("ubuntu_image", "different"), ("node_sha256", "0" * 64), ("production_approved", True),
    ("editions.standard.machine", "aarch64"), ("editions.standard.ok", False), ("editions.google.release", "R10.49.60"),
    ("editions.google.ubuntu", "22.04"), ("editions.google.kit_sha256", "0" * 64),
    ("editions.google.ide_recovery.restored_extensions", True), ("editions.standard.ide_recovery.downloads_identical", 1),
    ("editions.standard.operations_board.teacher", 200), ("editions.google.score_refresh.timer_cases", 0),
    ("editions.google.account_history", False), ("editions.standard.checked_files", 0),
])
def test_amd64_public_report_rechecks_the_runtime_and_both_edition_results(path, value):
    record_x86 = record("amd64-offline.json")
    x86.verify(record_x86)
    mutated = deepcopy(record_x86)
    keys = path.split(".")
    parent = mutated
    for key in keys[:-1]:
        parent = parent[key]
    parent[keys[-1]] = value
    with pytest.raises(ValueError):
        x86.verify(mutated)


@pytest.mark.parametrize("edition", ("standard", "google"))
def test_delayed_counts_cannot_contradict_both_observed_waves(edition):
    data = record(f"capacity40/{edition}.json")
    maxima = [r["receipt_to_publication_seconds"]["max"] for r in data["waves"].values()]
    if max(maxima) > 60:
        data["refresh"].update(published_after_minute=0, late_publication_to_visible_seconds=None)
    else:
        assert min(maxima) < 60
        data["refresh"].update(published_after_minute=80,
                               late_publication_to_visible_seconds=data["refresh"]["publication_to_visible_seconds"])
    with pytest.raises(ValueError):
        gate.validate_capacity(data, edition, "capacity40", 61)
