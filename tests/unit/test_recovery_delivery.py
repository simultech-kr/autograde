"""Verify the retained receipts using only kilobyte-sized copies and no running classroom."""
from pathlib import Path
import runpy
import shutil

import pytest


@pytest.fixture()
def checker():
    return runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated/check_recovery_delivery.py"))


def test_captured_receipts_are_distinct_from_requests(checker):
    result = checker["check"]()
    assert result["verified"] and not result["production_approved"] and not result["media_checked"]
    assert set(result["editions"]) == {"standard", "google"}
    for row in result["editions"].values():
        assert row == {"uploads": 11, "receipts": 4, "empty_dirs": 4}


@pytest.mark.parametrize("file", [
    "standard/score-3.png", "standard/verified.json", "google/unconfirmed.png", "google/summary.json",
    "server/summary.json", "first/cleanup.json", "rebuild/verified.json", "guide.json", "SHA256SUMS",
])
def test_changed_or_redirected_record_is_rejected(checker, tmp_path, file):
    root = tmp_path.resolve() / "records"
    shutil.copytree(checker["EVIDENCE"], root)
    target = root / file
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(ValueError, match="검증 기록"):
        checker["check"](evidence=root)
    target.unlink()
    target.symlink_to(checker["EVIDENCE"] / file)
    with pytest.raises(ValueError):
        checker["check"](evidence=root)


def test_missing_media_does_not_pass_record_check_or_create_directories(checker, tmp_path):
    missing = tmp_path.resolve() / "not-present"
    with pytest.raises((OSError, ValueError)):
        checker["check"](missing)
    assert not missing.exists()
