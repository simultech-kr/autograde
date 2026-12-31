"""Tie each classroom result to a released target, exact checked file and authority boundary."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("The institutional media builder uses POSIX file descriptors", allow_module_level=True)

from scripts import build_classroom61 as kit
from scripts import build_classroom55_receipt as receipt
from scripts import build_evaluation_start as home
from scripts.classroom61 import lesson, start

ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets/classroom74"
EXPECTED = {"catalog.json", "linux.json", "mac-google.json", "mac-standard.json", "home.json", "audit.json", "drift.json",
            "receipt.json", "listing.sha256", "transfer.json", "regression.json", "install-1366.png",
            "classroom-375.png", "operate-1366.png", "installation.png", "lesson.png", "student.png"}


def record(name):
    value = json.loads((ASSETS / (name + ".json")).read_bytes())
    assert value["production_approved"] is False
    if name not in ("regression", "drift"):
        assert value["release"] == kit.VERSION
    if "passed" in value:
        assert value["passed"] is value["scratch_removed"] is True
    return value


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def by_name():
    return {row["name"]: row for row in record("catalog")["archives"]}


def test_unapproved_delivery_list_is_exactly_six_variants(by_name):
    assert {f.name for f in ASSETS.iterdir()} == EXPECTED | {"SHA256SUMS"}
    sums = "".join(f"{digest((ASSETS / f).read_bytes())}  {f}\n" for f in sorted(EXPECTED))
    assert (ASSETS / "SHA256SUMS").read_bytes() == sums.encode()
    report = record("catalog")
    assert report["internal_only"] and report["signed"] is False
    assert kit.delivery_bytes(report) == kit.DELIVERY.read_bytes()
    assert digest(kit.delivery_bytes(report)) == kit.DELIVERY_PIN
    listing = "".join(f"{row['sha256']}  {name}\n" for name, row in sorted(by_name.items()))
    assert (ASSETS / "listing.sha256").read_bytes() == listing.encode()
    assert digest(listing.encode()) == receipt.INDEXES[61]
    assert len(by_name) == 6
    for name, row in by_name.items():
        target, edition = row["target"], row["edition"]
        cpu = target.split("-")[1]
        assert name == kit.filename(target, edition)
        assert row["server"] == kit.catalog.install(edition, target, 61)
        assert row["server_sha256"] == kit.release.DELIVERIES[row["server"]]
        assert row["seats_sha256"] == kit.SEAT_PIN and row["runner_image"] == kit.image_for(target)
        files = row["members"]
        assert len(files) == 19 and "seats/PAIR.html" in files
        assert row["grader_sha256"] == kit.GRADERS[cpu] == files[f"grader/Autograde-Python-Grader-linux-{cpu}.pyz"]
        assert files["START.html"] == digest(start.render(target, edition, kit.image_for(target)))
        assert files["classroom/START.html"] == digest(lesson.render(edition))


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_mac_archive_install_restore_and_regrade(by_name, edition):
    result = record("mac-" + edition)["result"]
    original = by_name[kit.filename("macos-arm64", edition)]
    assert (result["archive"], result["sha256"]) == (original["name"], original["sha256"])
    assert result["checked_members"] == len(original["members"]) == 19
    assert result["preflight"] == {"verify-only": "verified", "check": "ready", "install-grader": "ready"}
    assert result["compact_sha256"] == original["members"][f"server/Autograde-Compact-{edition}-macos-arm64.zip"]
    assert result["ide_history_restored"] and result["locked_setup_verified"] and result["content_and_download_history_preserved"]
    assert result["operations_denied_for_faculty"] == 403
    room = result["classroom"]
    assert room["platform"] == "macos-arm64" and room["edition"] == edition and room["restored"]
    assert room["server_sha256"] == original["server_sha256"]
    assert room["tool_sha256"] == original["members"][f"seats/{kit.SEATS}.pyz"]
    assert room["physical_seats"] is room["external_google_account_tested"] is False
    assert room["synthetic"] and room["loopback"] and room["pair_checked"] and room["new_visit_required"]
    assert (room["latest"], room["previous_best"], room["clean_stops"]) == (60, 100, 2)
    for key, n in (("fresh", 20), ("replacement", 40)):
        row = room[key]
        assert row["checks_per_seat"] == 10 and row["seats"] == row["passed"] == n
        assert row["missing_detected"] and row["duplicate_refused"] and row["offline_comparison"] and row["number_retry"]


def test_linux_checks_are_not_native_installation_claims(by_name):
    test = record("linux")
    assert test["local_container"] and test["native_ubuntu_tested"] is test["installed"] is test["external_network"] is False
    cases = test["archives"]
    assert len(cases) == 4
    assert {case["archive"] for case in cases} == {name for name in by_name if "-ubuntu-" in name}
    for case in cases:
        assert case["passed"] and case["scratch_removed"] and not case["production_approved"]
        original, checks = by_name[case["archive"]], case["checks"]
        assert (case["target"], case["edition"]) == (original["target"], original["edition"])
        assert case["sha256"] == original["sha256"] == checks["archive_sha256"]
        assert case["bytes"] == original["bytes"] and checks["grader_sha256"] == original["grader_sha256"]
        assert checks["guest_os"] == "debian" and checks["files"] == 19 and checks["checksums"] == 3
        assert all(checks[k] is True for k in ("verified", "missing_pair_rejected", "other_cpu_grader_rejected",
                   "private_file_modes", "rejected_before_child", "restored_and_verified", "setup_damage_rejected",
                   "witness_triggered_on_valid", "wrong_host_rejected"))


def test_local_handoff_and_offline_download_match(by_name):
    web, tool, trial = record("home"), record("receipt"), record("transfer")
    assert web["sha256"] == digest(home.render(61)) and web["targets"] == 16
    assert web["views"] == 78 and web["back_checks"] == 9 and web["kits"] == 11
    assert web["download_checked"] and web["keyboard"] and web["no_script"]
    assert web["errors"] == web["menu_shifts"] == web["external_requests"] == 0
    assert web["signed"] is web["redistribution_approved"] is False
    assert tool["signed"] is tool["redistribution_approved"] is trial["signed_by_publisher"] is False
    assert tool["checked"] and tool["artifacts"] == 13 and tool["manifests"] == receipt.pins(61)
    assert trial["receipt_sha256"] == tool["files"]["Autograde-Receipt-R10.49.61.zip"]
    assert trial["archive"] == kit.filename("ubuntu-amd64", "standard")
    assert trial["sha256"] == by_name[trial["archive"]]["sha256"] == web["downloads"][trial["archive"]]
    assert len(web["downloads"]) == 3 and web["downloads"][kit.release.UPDATE] == kit.release.DELIVERIES[kit.release.UPDATE]
    assert trial["student_only_export"] and trial["synthetic_signature"] and trial["offline_browser_verified"]
    assert trial["browser_cross_signature_refused"] and trial["browser_cross_manifest_refused"] and trial["cli_copy_verified"]
    assert len(trial["cli_refusals"]) == 21 and set(trial["cli_refusals"].values()) == {1}
    for image, pin in trial["images"].items():
        assert image in EXPECTED and pin == digest((ASSETS / image).read_bytes())
    regression = record("regression")
    assert regression["tests"] == 443 and {"classroom61_builder", "evaluation_start", "qa_run"} <= set(regression["modules"])


def test_recreated_archives_do_not_imply_checkout_match(by_name):
    audit, drift = record("audit"), record("drift")
    assert audit["internal_media_verified"] and audit["start_sha256"] == record("home")["sha256"]
    assert audit["classroom_sha256"] == by_name[audit["classroom_archive"]]["sha256"]
    assert (audit["classroom_archives_present"], audit["classroom_variants_reproduced"]) == (1, 6)
    assert audit["server_review_pending"] == 43 and audit["runtime"]["build_modified"]
    assert not audit["runtime"]["checkout_compared"] and not drift["source_match"]
    assert drift["changed_files"] == len(drift["modules"]) == 8
    assert "web/src/features/student/StudentPortal.tsx" in drift["modules"]
