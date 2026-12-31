"""Check the retained .62 evidence without starting a guest, network listener or production server."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu offline evidence uses POSIX file handling", allow_module_level=True)

from scripts.portal_update import receipt_install as spec

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs/testing/assets/ubuntu76"
_paths = sys.path[:]
try:
    sys.path[:0] = [str(ROOT / "tests/isolated/classroom_vm"), str(ROOT / "tests/isolated")]
    import ide_rehearsal as suite
    import receipt_verify
    import ubuntu_ide_report as report
finally:
    sys.path[:] = _paths

gate = suite.gate
EDITIONS = ("standard", "google")


def record(name):
    return json.loads((DATA / (name + ".json")).read_bytes(), object_pairs_hook=gate._unique)


def test_guide_uses_the_retained_measurements_and_existing_paths():
    guide = ROOT / "docs/testing/ubuntu-receipt-62.md"
    body = guide.read_text()
    for path in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", body):
        assert (guide.parent / path).is_file(), path
    for edition in EDITIONS:
        load = record(f"capacity40-{edition}")
        for wave in ("first", "final"):
            values = [load["metrics"][wave + "_receipt_seconds"],
                      load["waves"][wave]["receipt_to_running_seconds"],
                      load["waves"][wave]["running_to_graded_seconds"],
                      load["metrics"][wave + "_visible_seconds"]]
            assert " | ".join(f"{v['p95']:.3f}" for v in values) in body
    rejected = sum(entry["rejected"] for entry in record("matrix")["inputs"].values())
    assert f"{rejected}건을 거부" in body


def test_inventory_and_package_pins():
    files = {p.name for p in DATA.iterdir()} - {"SHA256SUMS"}
    expected = "".join(f"{sha256((DATA / name).read_bytes()).hexdigest()}  {name}\n" for name in sorted(files))
    assert expected == (DATA / "SHA256SUMS").read_text()
    package = record("package")
    assert package["checked"] and package["signed"] is package["production_approved"] is False
    assert package["sha256"]["Autograde-Replacement-R10.49.62.zip"] == spec.REPLACEMENT_ZIP_PIN
    assert package["sha256"]["Autograde-Replacement.pyz"] == spec.REPLACEMENT_PIN
    ui = record("ui")
    assert ui["sha256"] == package["sha256"]["START.html"]
    assert ui["views"] == 14 and ui["errors"] == ui["external_requests"] == 0
    for name, file in (("START.html", ROOT / "scripts/portal_compact/replacement.html"),
                       ("README.md", ROOT / "docs/operations/receipt-replacement-62.md")):
        assert sha256(file.read_bytes()).hexdigest() == package["sha256"][name]
    for name, digest in ui["images"].items():
        assert sha256((DATA / name).read_bytes()).hexdigest() == digest


def test_update_only_recovery_in_all_six_profiles():
    proof = record("matrix")
    assert proof["archive_sha256"] == spec.REPLACEMENT_ZIP_PIN and proof["passed"] and proof["scratch_removed"]
    assert set(proof["inputs"]) == set(spec.previous.DELIVERIES) - {spec.previous.UPDATE}
    assert len(proof["inputs"]) == 6
    compact = ROOT / "docs/testing/assets/compact62/SHA256SUMS"
    assert sha256(compact.read_bytes()).hexdigest() == spec.SUMS_PIN
    pins = gate.base._sums(compact.read_bytes())
    for name, item in proof["inputs"].items():
        assert item["ok"] and item["passed"] and item["scratch_removed"]
        assert not item["production_approved"] and not item["installation_changed"]
        assert item["input_formats"] == 2 and item["rejected"] == 8
        assert name == f'Autograde-Server-{spec.previous.VERSION}-{item["edition"]}-{item["target"]}.zip'
        kit = f'Autograde-Compact-{item["edition"]}-{item["target"]}.zip'
        assert item["files"] == {kit: pins[kit], "Autograde-Setup.pyz": spec.SETUP_PIN,
                                 "Autograde-Operate.pyz": spec.OPERATIONS_PIN}


def test_load_report_comes_from_both_verified_receipts(tmp_path):
    for edition in EDITIONS:
        (tmp_path / f"{edition}.json").write_bytes((DATA / f"capacity40-{edition}.json").read_bytes())
    rendered = report.render(tmp_path, 62).encode()
    assert rendered == (DATA / "index.html").read_bytes()
    browser = record("report")
    assert browser["report_sha256"] == sha256(rendered).hexdigest()
    assert browser["chrome_offline"] and browser["external_requests"] == 0
    assert browser["horizontal_overflow"] is False and browser["checked_timing_cells"] == 20
    assert browser["themes"] == ["light", "dark"] and len(browser["widths"]) == 9
    assert browser["charts"] == rendered.count(b"<svg ") == 4
    with pytest.raises(ValueError):
        report.render(tmp_path, 61)


@pytest.mark.parametrize("edition", EDITIONS)
def test_matching_release_reopens_and_denies_prior_logins(edition):
    mac = record("mac-" + edition)
    assert mac["passed"] and mac["rebuilt_in_trial"] and mac["scratch_removed"] and not mac["production_approved"]
    row = mac["result"]
    assert row["release"] == spec.VERSION and row["upgraded_from"] == spec.previous.VERSION
    assert row["edition"] == edition and row["target"] == "macos-arm64"
    assert row["synthetic"] and row["loopback"] and row["docker"] and not row["external_google_account_tested"]
    assert row["google_local_check"] is (edition == "google")
    assert row["server_sha256"] == spec.ARCHIVES[edition] and row["wheel_sha256"] == spec.WHEEL
    assert row["tool_sha256"] == spec.SETUP_PIN and row["upgrade_sha256"] == spec.DELIVERIES[spec.UPDATE]
    assert row["original_installation_isolated"] and row["rebuilt_replacement"] and row["reference_data_compared"]
    assert row["previous_ide_session_revoked"] and row["mfa_login"] and row["faculty_operations_denied"] == 403
    assert row["previous_tool_rejected"] and row["previous_backup_rejected"] and row["bad_digest_rejected"]
    assert row["wrong_confirmation_rejected"] and row["second_restore_rejected"] and row["restored"]
    assert row["student_pdf_and_download_history"] and row["content_commit_preserved"]
    assert row["ide_files_verified_after_reopening"] and row["replacement_backup_verified"]
    assert [x["action"] for x in row["ide_history"]] == ["rehearse", "restore", "rehearse"]
    for entry in row["ide_history"]:
        assert entry["official"] == dict(receipts=2, results=2, published=2)
        assert entry["learning_checkpoints"] == 2 and entry["ide_extensions_published"] == 1
        assert entry["extension_history_compared"] and entry["checkpoint_history_compared"]
    assert row["portal_and_api_history"] == [60, 100, 60] and row["student_latest_and_previous_best"] == [60, 100]


@pytest.mark.parametrize("mode", ["update", "capacity40"])
def test_ubuntu_workload_uses_actual_inputs(mode):
    raw = (DATA / f"{mode}-staged.sha256").read_bytes()
    assert sha256(raw).hexdigest() == gate.input_pin(62, mode)
    files = gate.base._sums(raw)
    assert files["media/" + spec.UPDATE[:-4] + "/" + spec.UPDATE] == spec.DELIVERIES[spec.UPDATE]
    assert not any("Autograde-Server-R10.49.62-" in name for name in files)
    for edition in EDITIONS:
        name = f"Autograde-Server-{spec.previous.VERSION}-{edition}-ubuntu-arm64.zip"
        assert files[f"media/Autograde-Server-{spec.previous.VERSION}/{name}"] == spec.previous.DELIVERIES[name]
    proof = record(mode + "-verified")
    assert proof["ok"] and proof["inputs_sha256"] == sha256(raw).hexdigest()
    assert proof["virtual_machine"] and proof["synthetic"] and proof["target"] == "ubuntu-arm64"
    assert proof["release"] == spec.VERSION and not proof["browser_tested"] and not proof["production_approved"]
    assert proof["interruption_recovery_tested"] is (mode == "update")
    negative = record(mode + "-negative")
    assert negative["count"] == len(set(negative["rejected"])) and negative["release"] == spec.VERSION
    assert record("pairs")[mode] == {
        "rejected": negative["count"], "inputs": proof["inputs_sha256"],
        "verified": sha256((DATA / f"{mode}-verified.json").read_bytes()).hexdigest(),
        "negative": sha256((DATA / f"{mode}-negative.json").read_bytes()).hexdigest(),
    }
    for edition in EDITIONS:
        data = (DATA / f"{mode}-{edition}.json").read_bytes()
        assert proof["receipts"][edition + ".json"] == sha256(data).hexdigest()
        row = json.loads(data, object_pairs_hook=gate._unique)
        if mode == "update":
            gate.base._exact(row, receipt_verify.expected(edition), edition)
            assert row["restore_readers"][-1]["extension_history_compared"]
            assert row["restore_readers"][-1]["submission_receipts"] == 3
            assert row["rollback"]["resubmission_preserved"] and row["missing_css_recovery"]
        else:
            gate.validate_capacity(row, edition, mode, 62)
            assert row["metrics"]["submissions"] == 80 and row["metrics"]["replays"] == 16
            assert row["refresh"]["samples"] == 80 and row["restore"]["verified_latest"] == 40
            for key in ("archive_sha256", "update_sha256", "server_sha256", "client_wheel_sha256"):
                wrong = deepcopy(row)
                wrong[key] = "0" * 64
                with pytest.raises(ValueError):
                    gate.validate_capacity(wrong, edition, mode, 62)


def test_no_unissued_installer_or_detached_recovery():
    assert suite.scenarios(62, False) == ("update", "capacity40")
    for mode in ("install", "final"):
        with pytest.raises(ValueError):
            gate.input_pin(62, mode)
        with pytest.raises(ValueError):
            gate.expected("standard", mode, 62)
    with pytest.raises(ValueError):
        suite.scenarios(62, True)


@pytest.mark.parametrize("mode", ["update", "capacity40"])
def test_ubuntu_recompute_manifest_with_originals(mode):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires original institutional media")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    listing = suite.arm.manifest(media, mode, release=62)
    assert listing == (DATA / f"{mode}-staged.sha256").read_bytes()
