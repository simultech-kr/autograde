"""Read the canonical host receipt back after the real UTF-8 QA writer publishes it."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX trial receipts", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_assisted_ubuntu as host
    import check_connection_x86 as previous
finally:
    sys.path[:] = saved

from scripts.maintenance import qa_run


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("changed", ["none", "escape", "summary", "diagnostic", "digest"])
def test_korean_receipt_round_trip(tmp_path, edition, changed):
    folder = tmp_path.resolve()
    old = ROOT / "docs/testing/assets/seat171/x86" / edition / "summary.json"
    prior = json.loads(old.read_bytes())["guest_result"]
    result = dict(prior, updater_sha256=host.inputs.kit.PIN, diagnostics=host.inputs.expected("amd64"))
    handler = host.amd64()
    pins = {"update.pyz": host.inputs.kit.PIN}
    scripts = {"trial.sh": b"test"}
    row = handler.receipt(edition, pins, scripts, result, "f" * 64, 220 << 20)
    assert row["report_sha256"] == sha256(handler.host.canonical(result)).hexdigest()
    assert handler.host.encode is previous.encode or handler.host.encode(result) == previous.encode(result)
    assert handler.encode(row) != previous.encode(row)
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        qa_run._record(descriptor, "verified.json", row)
        qa_run._record(descriptor, "summary.json", dict(row, scratch_removed=True))
    finally:
        os.close(descriptor)
    if changed == "none":
        assert handler.read(folder, edition, pins, scripts) == row
        return
    if changed == "escape":
        (folder / "verified.json").write_bytes(previous.encode(row))
    elif changed == "summary":
        (folder / "summary.json").write_bytes(handler.encode(dict(row, scratch_removed=False)))
    else:
        if changed == "diagnostic":
            row["guest_result"]["diagnostics"][0]["message"] += "!"
        else:
            row["report_sha256"] = "b" * 64
        (folder / "verified.json").write_bytes(handler.encode(row))
        (folder / "summary.json").write_bytes(handler.encode(dict(row, scratch_removed=True)))
    with pytest.raises(ValueError):
        handler.read(folder, edition, pins, scripts)
