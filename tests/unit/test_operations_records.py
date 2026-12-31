"""Compare the six reviewed installers and the two Mac interruption drills without starting a service."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from scripts import build_operations_check as kit
from scripts.maintenance import operations_records as reader
from scripts.operations_check import profile

EDITIONS = ("standard", "google")


@pytest.fixture(scope="module")
def media():
    path = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or kit.ROOT.parent / "output")
    if not path.exists() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply the reviewed installer ZIPs and the v2 checker")
    return path


@pytest.fixture(scope="module")
def expected(media):
    tool = sha256(kit.program()).hexdigest()
    return {edition: reader._expected(media, tool, edition, 3) for edition in EDITIONS}


def test_current_drills_bind_the_edition_and_the_interruption_recovery(expected):
    for edition, row in expected.items():
        assert row["source_commit"] == profile.RELEASE
        assert row["archive_sha256"] == profile.INSTALLERS[edition, 3]
        assert row["operator_zip"] == edition and row["google_available"] is (edition == "google")
        assert row["unresolved"] == [1, 0]
        assert row["recovery"]["phase"] == "runner_image_missing" and row["recovery"]["teacher_denied"] == 403
        assert row["comparisons"] == [dict(receipts=1, offline_match=True, restored=False, report_assigned=False)]
        for cleanup in (dict(scratch_removed=True), dict(scratch_removed=False, retained_empty_directories=4)):
            assert reader.compare(dict(row, bytes=700, **cleanup), row) == 700


@pytest.mark.parametrize("edition", EDITIONS)
def test_saved_mac_drill_matches_the_reviewed_installer(expected, edition):
    path = reader.RECORDS / (edition + ".json")
    saved = reader._record(path)
    assert reader.compare(saved, expected[edition]) == saved["bytes"] > 0


@pytest.mark.parametrize("path,value", [
    ("unresolved", [1, 1]), ("unresolved", [True, False]), ("recovery.phase", "sandbox_execution_failed"),
    ("recovery.teacher_denied", 200), ("recovery.html_verified", 1), ("recovery.duplicate_status", 200),
    ("recovery.same_receipt", False), ("recovery.interrupted_exit", 0), ("recovery.earlier_score_absent", False),
    ("comparisons.0.restored", True), ("comparisons.0.report_assigned", True),
    ("comparisons.0.offline_match", False), ("comparisons.0.receipts", 2), ("probes.2.published", 0),
    ("routes.0.https.api", False), ("synthetic_result", 0), ("retries", 2), ("grading_rows_unchanged", False),
    ("production_approved", 0), ("tool_sha256", "wrong"), ("archive_sha256", "wrong"),
    ("source_commit", profile.COMMITS[2]), ("retained_empty_directories", 5), ("bytes", True),
    ("scratch_removed", True), ("submission_id", "private"),
])
def test_inconsistent_or_private_fields_are_rejected(expected, path, value):
    original = expected["standard"]
    row = cursor = deepcopy(dict(original, bytes=700, scratch_removed=False, retained_empty_directories=4))
    *steps, field = path.split(".")
    for key in steps:
        cursor = cursor[int(key) if key.isdecimal() else key]
    cursor[field] = value
    with pytest.raises(ValueError):
        reader.compare(row, original)


def test_changed_older_installer_is_rejected_before_opening_it(tmp_path):
    media = tmp_path.resolve()
    folder = media / ("Autograde-Portal-Review-" + profile.COMMITS[1][:12]) / "candidate/portal"
    folder.mkdir(parents=True)
    archive = folder / "Autograde-Portal-standard.zip"
    archive.write_bytes(b"changed")
    with pytest.raises(ValueError):
        reader._expected(media, sha256(kit.program()).hexdigest(), "standard", 1)
    assert archive.read_bytes() == b"changed"


def test_verification_counts_only_the_two_new_drills(media, monkeypatch):
    inspected = {}
    original = reader._expected

    def inspect(source, tool, edition, number):
        row = original(source, tool, edition, number)
        inspected[edition, number] = row is not None
        return row

    monkeypatch.setattr(reader, "_expected", inspect)
    amount = sum(reader._record(reader.RECORDS / (e + ".json"))["bytes"] for e in EDITIONS)
    report = reader.verify(media)
    assert report == reader._record(reader.RECORDS / "reuse.json") == dict(
        originals=6, mac_drills=2, verified=True, synthetic=True, installed_now=False,
        production_approved=False, temporary_file_bytes=amount, tool_sha256=sha256(kit.program()).hexdigest())
    assert inspected == {(e, n): n == 3 for e in EDITIONS for n in (1, 2, 3)}


@pytest.mark.parametrize("issue", ["wrong_edition", "changed_tool"])
def test_rejects_swapped_installer_or_checker_evidence(media, tmp_path, monkeypatch, issue):
    records = tmp_path.resolve()
    for name in (*EDITIONS, "package"):
        path = reader.RECORDS / (name + ".json")
        (records / path.name).write_bytes(path.read_bytes())
    if issue == "wrong_edition":
        (records / "google.json").write_bytes((records / "standard.json").read_bytes())
    else:
        package = reader._record(records / "package.json")
        package["tool_sha256"] = "f" * 64
        (records / "package.json").write_text(json.dumps(package, sort_keys=True, indent=2) + "\n")
    monkeypatch.setattr(reader, "RECORDS", records)
    with pytest.raises(ValueError):
        reader.verify(media)
