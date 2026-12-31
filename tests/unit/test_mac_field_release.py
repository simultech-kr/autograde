"""Mac field acceptance must bind both .59 inputs and all .60 artifacts."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

import pytest


if sys.platform == "win32":
    pytest.skip("Mac reception uses POSIX file semantics", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
gate = SimpleNamespace(**run_path(str(ROOT / "tests/isolated/check_mac_field_receipts.py")))
base, current, prior = gate.base, gate.current, gate.prior
ASSETS = ROOT / "docs/testing/assets"
EVIDENCE = ASSETS / "field-mac60"
PAGES = {
    "Autograde-Server-R10.49.60-standard-macos-arm64.zip": "b6ec9aaa414109b8f1ccebb3d06faf9d0f49b4a018eeabde31ec14e165f84024",
    "Autograde-Server-R10.49.60-google-macos-arm64.zip": "efba555c55d7bad9199529d78507c835313ea4807d0c27a82ace923170f8c5fc",
}


@pytest.mark.parametrize("edition", base.EDITIONS)
def test_mac_inventory_and_upgrade_are_bound_to_different_wheels(edition):
    build = gate.fit._object(base._read(ASSETS / "compact60/build.json"))
    release = gate.expected(edition, "install", PAGES, gate.TOOLS)
    kit = build["results"][f"Autograde-Compact-{edition}-macos-arm64.zip"]
    assert kit["sha256"] == release["kit_sha256"]
    assert kit["checked_files"] == release["checked_files"]
    assert [row["wheel_sha256"] for row in release["account_checks"]["starts"]] == [current.WHEEL] * 2
    update = gate.expected(edition, "update", {}, gate.TOOLS)
    assert update["offline_sha256"] == update["operator_status"]["rolled_back"]["kit_sha256"]
    assert update["operator_status"]["upgraded"]["kit_sha256"] == release["kit_sha256"]
    assert [row["wheel_sha256"] for row in update["account_checks"]["starts"]] == [
        prior.WHEEL, prior.WHEEL, current.WHEEL, prior.WHEEL,
    ]
    assert update["rollback"]["latest_score"] == 60 and update["rollback"]["previous_best"] == 100


@pytest.mark.parametrize("edition", base.EDITIONS)
@pytest.mark.parametrize("mode", ["install", "update"])
def test_previous_run_cannot_be_relabelled(edition, mode):
    path = ASSETS / "refresh-mac59" / f"mac-{mode}" / f"{edition}.json"
    old = gate.fit._object(base._read(path))
    with pytest.raises(ValueError):
        base._exact(old, gate.expected(edition, mode, PAGES, gate.TOOLS), "mac")


def test_wrong_installer_and_old_update_helpers_are_rejected(tmp_path):
    folder = tmp_path / f"Autograde-Server-{prior.VERSION}"
    folder.mkdir()
    (folder / f"{folder.name}-standard-macos-arm64.zip").write_bytes(b"old installer")
    with pytest.raises(ValueError, match="Previous Mac installer"):
        gate.check(tmp_path, tmp_path / "server", tmp_path / "update")
    with pytest.raises(ValueError, match="maintenance scripts"):
        gate.expected("standard", "update", {}, gate.shared.vm.REFRESH_TOOLS)


def _receipt(edition, mode):
    name = f"mac-{mode}/{edition}.json"
    data = base._read(EVIDENCE / name)
    summary = gate.fit._object(base._read(EVIDENCE / "acceptance.json"))
    assert sha256(data).hexdigest() == summary["evidence_sha256"][name]
    return gate.fit._object(data)


@pytest.mark.parametrize("edition", base.EDITIONS)
@pytest.mark.parametrize("mode", ["install", "update"])
def test_actual_field_trials_bind_scores_before_and_after_resubmission(edition, mode):
    result = _receipt(edition, mode)
    base._exact(result, gate.expected(edition, mode, PAGES, gate.TOOLS), mode)
    assert result["operations_board"]["student_scores"] == ([100, 60] if mode == "update" else [60, 100])
    assert result["navigation"]["installed_menu"]["scores"] == [60, 100]
    assert result["operations_board"]["verified_backup_baseline"] is True


@pytest.mark.parametrize("path,invalid", [
    (("operations_board", "verified_backup_baseline"), 1),
    (("operations_board", "faculty_caption"), False),
    (("operations_board", "browser", "score_refresh"), False),
    (("operations_board", "teacher"), 200),
    (("operations_board", "logged_out"), 200),
    (("operations_board", "student_scores"), [60, 100]),
    (("course_start", "prior_faculty_menu_restored"), False),
    (("account_checks", "starts", 2, "deploy_sha256"), gate.shared.vm.BOARD_DEPLOY),
    (("account_checks", "starts", 3, "wheel_sha256"), current.WHEEL),
    (("account_checks", "starts", 3, "cookie", "strict"), False),
    (("operator_status", "upgraded", "operations_sha256"), prior.OPERATIONS_PIN),
    (("operator_status", "rolled_back", "operations_sha256"), current.OPERATIONS_PIN),
    (("rollback", "resubmission_preserved"), False),
    (("rollback", "latest_score"), 100),
    (("rollback", "previous_best"), 60),
    (("missing_css_recovery",), False),
    (("interruption_recovery",), False),
    (("production_approved",), True),
    (("external_google_account_tested",), True),
    (("cookie",), "unexpected"),
])
def test_mac_switch_rejects_partial_or_unrelated_evidence(path, invalid):
    report = _receipt("standard", "update")
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = invalid
    with pytest.raises(ValueError):
        base._exact(report, gate.expected("standard", "update", {}, gate.TOOLS), "update")


def test_combined_report_requires_four_distinct_runs_and_stable_geometry(tmp_path, monkeypatch):
    previous = {name: value for name, value in prior.DELIVERIES.items() if name.endswith("-macos-arm64.zip")}
    monkeypatch.setattr(gate.shared, "previous_installers", lambda *_: previous)
    monkeypatch.setattr(base, "_read_media", lambda *_: (PAGES, gate.TOOLS))
    for mode in ("install", "update"):
        directory = tmp_path / f"mac-{mode}"
        directory.mkdir()
        for edition in base.EDITIONS:
            source = _receipt(edition, mode)
            path = directory / f"{edition}.json"
            path.write_bytes(base._read(EVIDENCE / f"mac-{mode}" / f"{edition}.json"))
    report = gate.check(tmp_path, None, None)
    assert report == gate.fit._object(base._read(EVIDENCE / "acceptance.json"))
    assert len(set(report["evidence_sha256"].values())) == 4
    assert report["verified_backup_baselines"] == report["faculty_caption_trials"] == 4
    assert report["program_rollbacks"] == report["restored_prior_faculty_menus"] == 2
    assert not report["external_google_account_tested"] and not report["production_approved"]
    source["navigation"]["installed_menu"]["teacher_layout_sha256"] = "56" * 32
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError, match="geometry"):
        gate.check(tmp_path, None, None)
    path.unlink()
    with pytest.raises((OSError, ValueError)):
        gate.check(tmp_path, None, None)
