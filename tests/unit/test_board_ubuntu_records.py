"""Check that contradictory cleanup, installation or browser records cannot pass as a release."""
from pathlib import Path
import json
import os
import shutil
import sys
import pytest

if os.name != "posix":
    pytest.skip("Ubuntu validation", allow_module_level=True)
previous = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated"))
    import check_board_ubuntu_records as check
finally:
    sys.path[:] = previous

RECORDS = Path(__file__).resolve().parents[2] / "docs/testing/assets/seat138"


@pytest.mark.parametrize("field,change", [
    ("scratch_removed", False), ("scratch_removed", 1), ("busy_scratch", True),
    ("production_approved", True), ("passed", 1), ("manifest_sha256", "0" * 64),
    ("page_sha256", "1" * 64), ("external_requests", 1), ("widths", []),
])
def test_bad_followup_record_is_rejected(tmp_path, field, change):
    check.pair(RECORDS / "handover")
    for name in ("verified.json", "summary.json"):
        shutil.copyfile(RECORDS / "handover" / name, tmp_path / name)
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({**json.loads(path.read_bytes()), field: change}))
    with pytest.raises(ValueError):
        check.pair(tmp_path)


def test_busy_trial_remains_visible():
    check.earlier(RECORDS)
    with pytest.raises(ValueError):
        check.pair(RECORDS / "arm64")
    with pytest.raises(ValueError):
        check.pair(RECORDS / "arm64/vm", busy=True)


def test_arm_disks_cannot_be_accounted_for_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "vm_check", lambda *a: None)
    check.arm(None, RECORDS / "arm64")
    fake = tmp_path / "proof"
    shutil.copytree(RECORDS / "arm64", fake)
    for file in fake.glob("*.json"):
        if file.name != "update.json":
            data = json.loads(file.read_bytes())
            data["temporary_file_bytes"] += json.loads((fake / "vm/summary.json").read_bytes())["temporary_file_bytes"]
            file.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        check.arm(None, fake)
