"""Validate the small record set without rebuilding or installing either edition."""
from pathlib import Path
import runpy
from shutil import copytree

import pytest

reader = runpy.run_path(str(Path(__file__).resolve().parents[1] / "isolated/check_teacher_records.py"))


def test_record_check_needs_no_installation_or_approval():
    assert reader["check"]() == dict(passed=True, media_checked=False, extension="0.5.44",
                                    server="9de84a281e7f", retired_file_bytes=3345434643, production_approved=False)


@pytest.mark.parametrize("changed", ["standard/verified.json", "google/score-3.png", "retired.json", "SHA256SUMS"])
def test_mismatched_evidence_must_not_pass(tmp_path, changed):
    fixture = copytree(reader["EVIDENCE"], tmp_path.resolve() / "copy")
    row = fixture / changed
    row.write_bytes(row.read_bytes() + b" ")
    with pytest.raises(ValueError, match="검증 기록"):
        reader["check"](evidence=fixture)
