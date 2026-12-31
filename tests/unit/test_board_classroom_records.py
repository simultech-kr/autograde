"""A partial, contradictory or unsafe result must not trigger disposal of a class fixture."""
from pathlib import Path
import json
import os
import runpy
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Local HTTPS QA host")


@pytest.fixture
def check(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    return runpy.run_path(str(ROOT / "tests/isolated/check_board_classroom.py"))


@pytest.mark.parametrize("issue", ["incomplete", "double", "previous", "error", "outdated", "extra", "p95", "time"])
def test_invalid_classroom_record(check, issue):
    original = check["RECORDS"] / "standard/summary.json"
    data = json.loads(original.read_bytes())
    check["validate"](data)
    queued = next(row for row in data["samples"] if row["resubmitted"] and row["waiting"])
    if issue == "incomplete":
        data["logged_out"] -= 1
    elif issue == "double":
        data["official_receipts"] += data["first"]["replayed"]
    elif issue == "previous":
        data["second"]["score_counts"] = data["first"]["score_counts"]
    elif issue == "error":
        queued["errors"] += 1
    elif issue == "outdated":
        queued["published"] = 40
    elif issue == "extra":
        queued["student"] = "unexpected"
    elif issue == "p95":
        data["second"]["receipt_seconds"]["max"] = -1
    else:
        data["samples"][-1]["at"] = 0
    with pytest.raises(AssertionError):
        check["validate"](data)


def test_trial_rejects_untrusted_zip_before_creating_scratch(tmp_path, check):
    archive = tmp_path.resolve() / "Autograde-Portal-standard.zip"
    archive.write_bytes(b"not a trusted trial")
    with pytest.raises(ValueError):
        check["release"].read_archive(archive, "0" * 64)
    assert list(tmp_path.iterdir()) == [archive]
