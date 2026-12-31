"""Keep rerunnable acceptance records usable after the large transient ZIPs have been removed."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("POSIX delivery tooling", allow_module_level=True)

from scripts import build_classroom62 as kit
from scripts.classroom62 import pages
from scripts.receipt_source import institution

ASSETS = Path(__file__).resolve().parents[2] / "docs/testing/assets/fresh79"
REPORTS = {"browser", "catalog", "institution", "linux", "mac-google", "mac-standard", "receiver", "storage", "tests"}
PICTURES = {"select-1366.png", "select-375.png", "classroom.png", "prepare.png", "student.png"}


def report(name):
    data = json.loads((ASSETS / (name + ".json")).read_bytes())
    assert data["production_approved"] is False
    if name != "tests":
        assert data["release"] == kit.VERSION
    if name not in ("catalog", "institution", "storage"):
        assert data["passed"] is data["scratch_removed"] is True
    return data


@pytest.fixture
def catalog():
    return {row["name"]: row for row in report("catalog")["archives"]}


def test_reports_and_delivery_pins_survive_cleanup(catalog):
    files = PICTURES | {"kits.sha256"} | {f"{name}.json" for name in REPORTS}
    assert {p.name for p in ASSETS.iterdir()} == files | {"SHA256SUMS"}
    sums = "".join(f"{sha256((ASSETS / name).read_bytes()).hexdigest()}  {name}\n" for name in sorted(files))
    assert (ASSETS / "SHA256SUMS").read_bytes() == sums.encode()
    assert report("tests")["tests"] == 240
    manifest = kit.delivery_bytes(report("catalog"))
    assert manifest == kit.DELIVERY.read_bytes()
    assert sha256(manifest).hexdigest() == kit.DELIVERY_PIN
    listing = "".join(f"{row['sha256']}  {name}\n" for name, row in sorted(catalog.items()))
    assert (ASSETS / "kits.sha256").read_bytes() == listing.encode()
    assert len(catalog) == 6
    for name, row in catalog.items():
        edition, target = row["edition"], row["target"]
        assert name == kit.filename(target, edition)
        assert row["members"][row["server"]] == row["server_sha256"]
        assert row["runner_image"] == kit.image_for(target)
        assert row["seats_sha256"] == kit.SEAT_PIN
        assert row["grader_sha256"] == kit.GRADERS[target.split("-")[1]]
        assert len(row["members"]) == 19
        for filename, body in pages.render(target, edition, row["runner_image"]).items():
            assert sha256(body).hexdigest() == row["members"][filename]


def test_assessed_package_is_not_a_shipping_approval(catalog):
    audit = report("institution")
    result = audit["classroom_check"]
    assert result["verified"] and result["checked"] and not audit["update_only"]
    assert audit["redistribution_approved"] is audit["license_review_complete"] is False
    assert result["publisher_verified"] is result["signed"] is result["production_approved"] is False
    assert result["includes_private_grading_material"]
    assert result["archive"] == kit.filename("ubuntu-amd64", "standard")
    assert result["sha256"] == catalog[result["archive"]]["sha256"]
    assert result["manifest_sha256"] == kit.DELIVERY_PIN
    receiver = report("receiver")
    assert receiver["archive_sha256"] == result["sha256"]
    assert sha256(kit.receiver()).hexdigest() == result["screen_sha256"] == institution.CLASSROOM_PAGE
    assert receiver["screen_sha256"] == result["screen_sha256"]
    assert receiver["temporary_signature_verified"] and not receiver["publisher_verified"]
    assert receiver["reload_clears"] and receiver["external_requests"] == receiver["errors"] == 0
    assert set(receiver["rejected"]) == {"edition", "length", "last_byte", "missing_pin", "wrong_pin",
                                         "other_list", "implicit_downgrade", "old_selection"}
    browser = report("browser")
    assert browser["external_requests"] == browser["page_errors"] == 0
    assert browser["navigation_views"] == 50
    assert len(browser["profiles"]) == 6
    for profile in browser["profiles"]:
        row = catalog[kit.filename(profile["target"], profile["edition"])]
        assert row["sha256"] == profile["zip_sha256"]
        assert profile["role_exports"] == (3 if profile["edition"] == "standard" else 6)
        assert profile["rejected_previous_status"]
    pictures = receiver["images"] | browser["images"]
    assert set(pictures) == PICTURES
    for name, digest in pictures.items():
        assert sha256((ASSETS / name).read_bytes()).hexdigest() == digest


def test_only_count_measured_scratch_and_one_retained_kit(catalog):
    storage = report("storage")
    assert storage["physical_total_measured"] is storage["test_keys_retained"] is False
    assert sum(storage["temporary_file_bytes"].values()) == storage["measured_total_bytes"]
    for label, name in (("fresh79/suite", "tests"), ("fresh79/browser2", "browser"), ("fresh79/linux", "linux"),
                        ("fresh79/receiver3", "receiver"), ("fresh79-mac/standard", "mac-standard"),
                        ("fresh79-mac/google", "mac-google")):
        assert storage["temporary_file_bytes"][label] == report(name)["temporary_file_bytes"]
    assert storage["all_six_bytes"] == sum(r["bytes"] for r in catalog.values())
    assert storage["stored_zip_bytes"] == catalog[kit.filename("ubuntu-amd64", "standard")]["bytes"]
    assert storage["other_variants_not_retained_bytes"] == storage["all_six_bytes"] - storage["stored_zip_bytes"]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_fresh_mac_install_and_recovery(catalog, edition):
    result = report("mac-" + edition)["result"]
    item = catalog[kit.filename("macos-arm64", edition)]
    assert (result["archive"], result["sha256"]) == (item["name"], item["sha256"])
    room = result["classroom"]
    assert room["edition"] == edition and room["synthetic"] and room["loopback"]
    assert not (room["upgrade_applied"] or room["external_google_account_tested"] or room["physical_seats"])
    assert room["google_local_check"] is (edition == "google")
    assert room["restored"] and room["previous_ide_session_revoked"] and room["latest"] == 60
    assert room["csv_zip_verified"] and room["content_and_download_history_preserved"]
    assert room["ide_history"]["learning_checkpoints"] == 2
    for step, count in (("fresh", 20), ("replacement", 40)):
        checks = room[step]
        assert checks["passed"] == checks["seats"] == count and checks["checks_per_seat"] == 10
        assert checks["duplicate_refused"] and checks["missing_detected"]


def test_linux_checks_do_not_claim_native_execution(catalog):
    linux = report("linux")
    assert linux["local_container"] and not linux["installed"] and not linux["native_ubuntu_tested"]
    assert sorted(r["archive"] for r in linux["archives"]) == sorted(n for n in catalog if "ubuntu" in n)
    for item in linux["archives"]:
        checks = item["checks"]
        assert checks["archive_sha256"] == catalog[item["archive"]]["sha256"]
        assert checks["verified"] and checks["rejected_before_child"] and item["scratch_removed"]
        assert checks["setup_damage_rejected"] and checks["other_cpu_grader_rejected"] and checks["missing_pair_rejected"]
