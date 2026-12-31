"""Offline validation of the aggregate class record and the replacement handoff."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX institution rehearsal", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated"))
    import check_history_class as check
finally:
    sys.path[:] = saved

RECORDS = ROOT / "docs/testing/assets/grade191/class"


def sample(edition):
    return json.loads((RECORDS / (edition + ".json")).read_bytes())


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_record_matches_installer_and_real_replacement(edition):
    data = sample(edition)
    original = deepcopy(data)
    assert check.validate(data, edition) == original and data == original
    assert data["restored"]["report_revisions"] == data["report_progress"]["revisions"] == 6
    assert data["restored"]["source_downloads"] == data["submissions"] == 80
    assert data["routes"][0] == data["routes"][1]
    assert data["report_progress"]["ide_scores"] == [100, 60]
    assert data["report_progress"]["web_scores"] == [60, 100]
    for row, ed in ((data, "google" if edition == "standard" else "standard"),
                    (check.installation._mac(edition, True), edition)):
        with pytest.raises(ValueError):
            check.validate(row, ed)


@pytest.mark.parametrize("field,value", [
    ("hardware_seats", 40), ("replacement_restore", 1), ("verified_backup_receipts", 79),
    ("submissions", 88), ("published", 40), ("gradebook_students", 39), ("gradebook_roundtrip", 1),
    ("support_fingerprint", "0" * 16), ("trial_sha256", "a" * 63), ("scratch_removed", 0),
    ("production_approved", True), ("first.replays", 7), ("second.replays", 8),
    ("setup_seconds.max", 0), ("second.receipt_seconds.max", 100000), ("first.visible_seconds.p95", -0.1),
    ("history_count", 0), ("history_download", False), ("history_teacher_denied", False),
    ("validation_sequence", [check.ops.EXAMPLE]), ("overlap.ungraded", 0),
    ("overlap.ungraded", True), ("overlap.ungraded", 41), ("overlap.receipts", 81),
    ("overlap.validation", "unknown"), ("overlap.checking_at_first_poll", 1),
    ("restored.web_sessions_rejected", 20), ("restored.ide_sessions_rejected", 0),
    ("restored.source_downloads", 79), ("restored.instructor_session_rejected", False),
    ("restored.exports", ["best"]), ("restored.other_downloads_denied", 39),
    ("restored.report_revisions", 0), ("restored.repeat_backup", False), ("restored.totals", 1),
    ("report_progress.peer_isolated", False), ("report_progress.web_scores", [100, 60]),
    ("report_progress.unsaved", 0), ("report_progress.submitted", 2), ("report_progress.revisions", 3),
])
def test_incomplete_evidence_is_rejected(field, value):
    data = sample("standard")
    *keys, last = field.split(".")
    group = data
    for key in keys:
        group = group[key]
    assert type(group[last]) is not type(value) or group[last] != value
    group[last] = value
    with pytest.raises(ValueError):
        check.validate(data, "standard")


@pytest.mark.parametrize("outcome", ["busy", "passed"])
def test_busy_requires_a_successful_recheck(outcome):
    row = sample("google")
    busy = outcome == "busy"
    row["overlap"].update(validation=outcome, passed_after_drain=busy)
    row["history_count"] = 3 if busy else 2
    row["validation_sequence"] = [check.ops.EXAMPLE, *([check.BUSY] if busy else []), check.ops.EXAMPLE]
    assert check.validate(row, "google") is row
    row["overlap"]["passed_after_drain"] = not busy
    with pytest.raises(ValueError):
        check.validate(row, "google")


@pytest.mark.parametrize("name", ["student_key", "source", "folder", "cookie"])
def test_no_extra_personal_or_local_identifiers(name):
    data = sample("google")
    data["restored"][name] = "extra"
    with pytest.raises(ValueError):
        check.validate(data, "google")


@pytest.mark.parametrize("branches", [(), ("server",), ("previous",), ("server", "previous")])
def test_only_empty_held_grading_mounts_are_reusable(tmp_path, branches):
    folder = tmp_path / "test"
    folder.mkdir(mode=0o700)
    row = sample("standard")
    row.pop("retained_empty_directories", None)
    row["scratch_removed"] = not branches
    work = folder / "work-12345678"
    if branches:
        work.mkdir(mode=0o700)
        for tree in branches:
            (work / tree / "data/workspaces").mkdir(parents=True)
        row["retained_empty_directories"] = 1 + len(branches) * 3
    original = {k: v for k, v in row.items() if k not in ("scratch_removed", "retained_empty_directories")}
    (folder / "summary.json").write_bytes(check._encoded(row))
    (folder / "verified.json").write_bytes(check._encoded(original))
    assert check._receipt(folder, "standard", row["trial_sha256"]) == row
    with pytest.raises(ValueError):
        check._receipt(folder, "standard", "f" * 64)
    unexpected = (work / branches[0] / "data/workspaces" if branches else folder) / "keep"
    unexpected.write_text("retained")
    with pytest.raises(ValueError):
        check._receipt(folder, "standard", row["trial_sha256"])
    assert unexpected.read_text() == "retained"


def test_cli_checks_both_without_reinstalling():
    media = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Provide retained offline media.")
    before = {p: sha256(p.read_bytes()).digest() for p in RECORDS.glob("*.json")}
    proc = subprocess.run([sys.executable, "-IB", check.__file__, "--media", media, "--records", RECORDS],
                          check=True, capture_output=True, timeout=60)
    result = json.loads(proc.stdout)
    assert result["release"] == "3405e7cc80d5" and result["passed"] and not result["production_approved"]
    assert not result["current_checked"] and not result["installed_now"] and result["hardware_seats"] == 0
    assert result["trials"] == {ed: sample(ed)["trial_sha256"] for ed in check.EDITION}
    assert {p: sha256(p.read_bytes()).digest() for p in RECORDS.glob("*.json")} == before
