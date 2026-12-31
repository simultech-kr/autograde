"""Bind the public .58 results to the staged Linux installers and verification logic."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu institutional testing uses POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/testing/assets/ops-linux58"
paths = sys.path[:]
sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
try:
    import account_x86 as x86
    import amd64_grading56 as grader
    import capacity_report
    import check_compact_ubuntu as compact
    import first_class as vm
    import first_class_verify as gate
    from scripts.portal_update import board_release as spec
finally:
    sys.path[:] = paths


def record(folder, name):
    return json.loads((DATA / folder / f"{name}.json").read_bytes(), object_pairs_hook=gate._unique)


def test_only_public_summaries_in_checksum_listing():
    table = gate.base._sums((DATA / "SHA256SUMS").read_bytes())
    expected = {f"{mode}/{file}.json" for mode in ("install", "update", "capacity", "capacity40")
                for file in ("standard", "google", "negative", "verified")}
    expected.update({"compact/arm64.json", "compact/amd64.json", "amd64/install.json",
                     "amd64/update.json", "amd64/grading.json"})
    expected.update({"index.html", "screen/report.json", "screen/standard-40-1366.png",
                     "screen/standard-40-375.png"})
    assert set(table) == expected
    for name, pin in table.items():
        assert sha256((DATA / name).read_bytes()).hexdigest() == pin


@pytest.mark.parametrize("mode", ["install", "update"])
def test_arm64_whole_vm_and_amd64_input_validation_are_distinct(mode):
    result = record(mode, "verified")
    assert result["target"] == "ubuntu-arm64" and result["inputs_sha256"] == gate.input_pin(58, mode)
    assert result["release"] == spec.VERSION and result["mode"] == mode
    assert result["virtual_machine"] is result["synthetic"] is result["ok"] is True
    assert result["production_approved"] is result["browser_tested"] is result["external_google_account_tested"] is False
    assert result["interruption_recovery_tested"] is (mode == "update")
    rejected = record(mode, "negative")
    assert rejected["count"] == len(set(rejected["rejected"])) == (78 if mode == "install" else 86)
    assert rejected["mode"] == mode and rejected["release"] == spec.VERSION
    assert set(result["receipts"]) == {"standard.json", "google.json"}
    for edition in ("standard", "google"):
        raw = (DATA / mode / (edition + ".json")).read_bytes()
        assert sha256(raw).hexdigest() == result["receipts"][edition + ".json"]
        receipt = record(mode, edition)
        gate.base._exact(receipt, gate.expected(edition, mode, 58), edition)
        for case in ("unauthenticated-board", "unprivileged-board", "absent-board", "revoked-board",
                     "board-keeps-login-alive", "cacheable-board", "policy-changed-on-read",
                     "scope-not-checked", "incorrect-menu", "swapped-scores", "unverified-board-browser"):
            assert edition + "/" + case in rejected["rejected"]
        if mode == "update":
            assert edition + "/missing-board-rollback" in rejected["rejected"]
            assert receipt["course_start"]["old_board_behavior_restored"] is True
            assert receipt["rollback"]["latest_score"] == 60 and receipt["previous_best"] == 100
    gate.base._exact(record("amd64", mode), dict(target="ubuntu-amd64", mode=mode, release=spec.VERSION,
                      inputs_sha256=x86.BOARD_INPUTS[mode], guest_started=False, stage="inputs",
                      production_approved=False, count=59 if mode == "install" else 63), mode)


@pytest.mark.parametrize("cpu", ["amd64", "arm64"])
def test_offline_installations_load_wheel_and_check_live_board_without_starting_server(cpu):
    report = record("compact", cpu)
    assert report["ok"] is True and report["release"] == spec.VERSION and report["architecture"] == cpu
    assert report["ubuntu_image"] == compact.BASE and report["node_sha256"] == compact.NODE[cpu]
    assert report["install_network"] is report["started"] is report["production_approved"] is False
    kits = gate.base._compact(spec)
    for edition in ("standard", "google"):
        row = report["editions"][edition]
        assert row["ubuntu"] == "24.04" and row["machine"] == compact.MACHINE[cpu]
        assert row["kit_sha256"] == kits[f"Autograde-Compact-{edition}-ubuntu-{cpu}.zip"]
        assert row["wheel_sha256"] == spec.WHEEL and row["server_sha256"] == spec.ARCHIVES[edition]
        assert row["checked_files"] == gate.expected(edition, "install", 58)["checked_files"]
        assert row["native_imports"] is row["menu_css_checked"] is row["login_cookie_checked"] is True
        compact.require_fit_assets(row["fit_assets"])
        gate.base._exact(row["operations_board"], dict(administrator=200, teacher=403, student_tabs=3,
                         aggregate_metrics=6, anonymous_links=False, subscriber_scope=True), edition)


def test_grading_was_emulated_using_both_classroom_archives():
    row = record("amd64", "grading")
    assert row["release"] == spec.VERSION and row["classroom_files"] == grader.BOARD_CLASS
    assert row["archive_sha256"] == grader.ARCHIVE and row["manifest_sha256"] == grader.MANIFEST
    assert row["wheel_sha256"] == spec.WHEEL
    assert row["host"] == "darwin-arm64" and row["grading"] == "linux/amd64"
    assert row["emulated"] is row["temporary_tag_removed"] is True
    assert row["native_x86_tested"] is row["installed_ubuntu_tested"] is row["production_approved"] is False
    assert row["old_session_rejected"] is row["archive_revival_refused"] is row["restored_mfa"] is True
    assert [(r["score"], r["previous_best"]) for r in row["before_restore"] + row["after_restore"]] == [
        (60, None), (100, 60), (60, None), (100, 60), (60, 100),
    ]


@pytest.mark.parametrize("mode", ["install", "update"])
def test_current_arm_vm_inputs_when_archives_are_available(mode):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply archived institutional media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    manifest = gate.base._sums(vm.manifest(media, mode, release=58), gate.BOARD_INPUTS[mode])
    assert len(manifest) == (59 if mode == "install" else 63)
    assert manifest["scripts/deploy/deploy.py"] == gate.BOARD_DEPLOY
    assert "tests/isolated/check_operations_release.py" in manifest
    assert "scripts/portal_update/board_release.py" in manifest


@pytest.mark.parametrize(("mode", "students"), [("capacity", 20), ("capacity40", 40)])
def test_capacity_with_real_ubuntu_installation_and_same_server_wheel(mode, students):
    summary = record(mode, "verified")
    assert summary["inputs_sha256"] == gate.input_pin(58, mode) != gate.input_pin(58, "install")
    assert summary["release"] == spec.VERSION and summary["mode"] == mode
    assert summary["students_per_edition"] == students and summary["waves_per_edition"] == 2
    assert summary["target"] == "ubuntu-arm64" and summary["virtual_machine"] is summary["ok"] is True
    assert summary["physical_seats"] is summary["browser_tested"] is summary["production_approved"] is False
    malformed = record(mode, "negative")
    assert malformed["count"] == len(set(malformed["rejected"])) == 46
    assert malformed["release"] == spec.VERSION and malformed["mode"] == mode
    for edition in ("standard", "google"):
        name = edition + ".json"
        assert sha256((DATA / mode / name).read_bytes()).hexdigest() == summary["receipts"][name]
        report = record(mode, edition)
        gate.validate_capacity(report, edition, mode)
        assert report["compact_sha256"] == record("install", edition)["kit_sha256"]
        assert report["client_wheel_sha256"] == spec.WHEEL
        assert report["metrics"]["verified_exports"] == 2
        assert report["metrics"]["portal_results"] == 2 * students
        for case in ("client-version-mismatch", "missing-export", "previous-score-skipped",
                     "missing-publication", "partial-second-wave", "extra-private-field"):
            assert edition + "/" + case in malformed["rejected"]
        with pytest.raises(ValueError):
            gate.validate_capacity({**report, "target": "macos-arm64"}, edition, mode)
        with pytest.raises(ValueError):
            gate.validate_capacity(report, "standard" if edition == "google" else "google", mode)
        with pytest.raises(ValueError):
            gate.validate_capacity(report, edition, "capacity40" if mode == "capacity" else "capacity")
        with pytest.raises(ValueError):
            gate.validate_capacity({**report, "metrics": {}}, edition, mode)


def test_actual_capacity_installation_inputs_when_available():
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply archived institutional media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    trials = []
    for mode in ("capacity", "capacity40"):
        table = gate.base._sums(vm.manifest(media, mode, release=58), gate.input_pin(58, mode))
        assert len(table) == 61
        for name in ("check_capacity_release", "portal_active_results", "institution_web_capacity"):
            path = f"tests/isolated/{name}.py"
            assert table[path] == sha256((ROOT / path).read_bytes()).hexdigest()
        trials.append(table)
        with pytest.raises(ValueError):
            gate.input_pin(57, mode)
        with pytest.raises(ValueError):
            vm.manifest(media, mode, release=57)
    assert {key for key in trials[0] if trials[0][key] != trials[1][key]} == {"fast_update_trial"}


def test_ubuntu_queue_graph_reproduces_from_all_four_ubuntu_runs_and_no_mac_runs():
    rows = [record(mode, edition) for mode in ("capacity", "capacity40") for edition in ("standard", "google")]
    page = (DATA / "index.html").read_bytes()
    assert capacity_report.render(rows, ubuntu58=True) == page
    assert capacity_report.render(list(reversed(rows)), ubuntu58=True) == page
    assert b"Ubuntu 24.04 ARM64" in page and b"R10.49.58" in page
    browser = record("screen", "report")
    assert browser["release"] == spec.VERSION and browser["page_sha256"] == sha256(page).hexdigest()
    assert browser["views"] == 72 and browser["menu_shifts"] == browser["external_requests"] == browser["errors"] == 0
    assert browser["keyboard"] is browser["no_script"] is browser["print_all"] is True
    assert browser["production_approved"] is False
    with pytest.raises(ValueError):
        capacity_report.render(rows)
    old = json.loads((DATA.parent / "capacity57/standard-20.json").read_bytes())
    for invalid in (rows[1:], [old, *rows[1:]], rows + rows[:1]):
        with pytest.raises(ValueError):
            capacity_report.render(invalid, ubuntu58=True)


def test_recover_reports_validates_every_survivor_before_writing_and_never_overwrites(monkeypatch, tmp_path):
    reports = {"standard.json": b"first", "google.json": b"second", "verified.json": b"summary"}
    monkeypatch.setattr(gate, "collect", lambda *_: reports)
    last = tmp_path / "verified.json"
    last.write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        gate.verify(tmp_path, "install", b"", False, 58, recover=True)
    assert list(tmp_path.iterdir()) == [last] and last.read_bytes() == b"changed"
    last.write_bytes(reports[last.name])
    before = last.stat()
    gate.verify(tmp_path, "install", b"", False, 58, recover=True)
    assert last.stat().st_mtime_ns == before.st_mtime_ns and last.stat().st_ino == before.st_ino
    gate.verify(tmp_path, "install", b"", True, 58)
    with pytest.raises(ValueError, match="read-only"):
        gate.verify(tmp_path, "install", b"", True, 58, recover=True)


def test_recovery_requires_valid_staged_inputs(tmp_path):
    with pytest.raises(ValueError, match="VM inputs changed"):
        gate.verify(tmp_path, "update", b"partial", False, 58, recover=True)
    assert not list(tmp_path.iterdir())
