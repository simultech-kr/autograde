"""Cross-check the two sanitized school installation trials without starting a server."""
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School delivery needs a POSIX build host", allow_module_level=True)

from tests.isolated import verify_service_school_lab as records


def check(edition, row):
    return records.validate(row, edition, records.read(records.FOLDER / "kit.json"),
                            records.read(records.FOLDER / "ui/screen.json"))


@pytest.mark.parametrize("edition", records.EDITIONS)
def test_both_installs_match_the_reviewed_delivery(edition):
    row = records.read(records.FOLDER / f"{edition}.json")
    assert check(edition, row)["restored_sources"] == 2
    with pytest.raises(ValueError):
        check("google" if edition == "standard" else "standard", row)


@pytest.mark.parametrize("key,value", [
    ("latest", 100), ("previous_best", 60), ("restored_receipts", 1),
    ("restored_versions", 2), ("peer_source_denials", 1), ("source_versions_checked", 1),
    ("tls_rejected_and_recovered", False), ("privileged_diagnostics_denied", False),
    ("manual_checks", 1), ("approval_exported", True), ("production_approved", True),
    ("wheel_sha256", "0" * 64), ("trial_sha256", "0" * 64), ("zip_sha256", "0" * 64),
])
def test_partial_or_wrong_install_is_not_evidence(key, value):
    row = records.read(records.FOLDER / "standard.json")
    with pytest.raises(ValueError):
        check("standard", {**row, key: value})


@pytest.mark.parametrize("section,key,value", [
    ("routes", "student_portal", 1), ("routes", "next", False),
    ("seat_checks", "api", "timeout"), ("report_progress", "submitted", True),
    ("report_progress", "linked_scores", [60, 100]),
])
def test_nested_checks_require_correct_types_and_order(section, key, value):
    row = records.read(records.FOLDER / "google.json")
    part = row[section]
    if section == "routes":
        part = part[-1]["https"]
    if section == "seat_checks":
        part = part["B"]
    part[key] = value
    with pytest.raises(ValueError):
        check("google", row)
