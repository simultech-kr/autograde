"""Verify archived AMD64 claims using no VM, accounts or container engine."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Offline institution diagnostic uses POSIX files", allow_module_level=True)

from scripts import build_deadlines_lab as kit
from test_deadlines_delivery import media


ROOT = Path(__file__).resolve().parents[2]
TRIAL = ROOT / "tests/isolated/check_deadlines_network.py"
RECORD = ROOT / "docs/testing/assets/grade213/network.json"


def _check(media, record):
    return subprocess.run([sys.executable, "-ISB", TRIAL, "--media", media, "--kit", media / kit.ZIP,
                           "--verify", record], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)


def test_both_school_lab_commands_and_installer_receipts_match(media):
    result = _check(media, RECORD)
    assert result.returncode == 0, result.stderr
    meta = json.loads(result.stdout)
    assert meta["records_verified"] is meta["executables_match"] is True
    assert meta["production_approved"] is meta["live_test"] is False
    assert meta["release"] == kit.RELEASE and meta["target"] == "ubuntu-amd64"
    assert set(meta["editions"]) == {"standard", "google"}
    assert meta["same_archive"] is (meta["current_zip_sha256"] == meta["tested_zip_sha256"])


@pytest.mark.parametrize(("field", "new"), [
    ("physical_server", True),
    ("grading_tested", True),
    ("real_google_checked", True),
    ("seat_sha256", "0" * 64),
    ("editions.standard.offline_sha256", "0" * 64),
    ("editions.google.installer_sha256", "0" * 64),
    ("editions.standard.deadlines.room_blocked", ["stopped"]),
    ("editions.google.deadlines.schema", 28),
    ("editions.standard.deadlines.seat_during_outage.student_portal", "ok"),
    ("editions.google.deadlines.recovered_seats", ["A"]),
    ("editions.standard.lab.seats.B.api", "response"),
    ("editions.google.startup_denied", None),
])
def test_different_network_evidence_is_rejected(media, tmp_path, field, new):
    record = json.loads(RECORD.read_bytes())
    *parents, name = field.split(".")
    row = record
    for part in parents:
        row = row[part]
    assert row[name] != new
    row[name] = new
    path = tmp_path.resolve() / "changed.json"
    path.write_text(json.dumps(record))
    result = _check(media, path)
    assert result.returncode != 0 and not result.stdout
    assert b"ValueError" in result.stderr
