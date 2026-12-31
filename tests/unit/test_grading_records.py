"""Smoke test the standalone review without installing any release."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

from scripts.maintenance import grading_records as reader


@pytest.fixture(scope="module")
def expected():
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS") or reader.ROOT.parent / "output")
    if not media.exists() and not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Supply the archived portal installers")
    return reader._expected(media, sha256(reader.kit.program()).hexdigest(), "standard", 2)


def test_cleanup_accepts_only_complete_results(expected):
    for fields in [dict(scratch_removed=True), dict(scratch_removed=False, retained_empty_directories=4)]:
        assert reader.compare(dict(expected, bytes=700, **fields), expected) == 700


@pytest.mark.parametrize(("path", "other"), [
    ("bytes", True), ("production_approved", 0), ("integrity_checked", False),
    ("recovery.duplicate_status", 200), ("recovery.interrupted_exit", 0),
    ("recovery.same_receipt", False), ("synthetic_result", 0), ("receipts", 2),
    ("recovery.receipt_location_verified", False), ("archive_sha256", "other"),
    ("retained_empty_directories", 5), ("routes", []), ("probes", []),
    ("unexpected", True), ("tool_sha256", None), ("modified", True)])
def test_mismatch(expected, path, other):
    value = deepcopy(dict(expected, bytes=700, scratch_removed=False, retained_empty_directories=4))
    target = value
    *parts, field = path.split(".")
    for key in parts:
        target = target[key]
    target[field] = other
    with pytest.raises(ValueError):
        reader.compare(value, expected)


def test_repeated_record_key(tmp_path):
    path = tmp_path.resolve() / "out.json"
    path.write_text(json.dumps(dict(passed=True), sort_keys=True, indent=2) + "\n")
    assert reader._record(path) == {"passed": True}
    path.write_text('{"passed":false,"passed":true}')
    with pytest.raises(ValueError):
        reader._record(path)
