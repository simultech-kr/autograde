"""Field record rejection and clean, read-only SQLite sidecar semantics."""
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Institutional maintenance requires POSIX.", allow_module_level=True)


@pytest.fixture
def harness(monkeypatch):
    isolated = Path(__file__).resolve().parents[1] / "isolated"
    monkeypatch.setattr(sys, "path", [str(isolated), *sys.path])
    import check_installed_attachment
    return check_installed_attachment


@pytest.mark.parametrize("interrupted", [False, True])
@pytest.mark.parametrize("issue", ["release", "counter", "type", "extra", "missing", "switch", "recovery"])
def test_reject_inconsistent_measurements(harness, interrupted, issue):
    records = harness.records
    proof = records.read("package.json")
    del proof["installed_now"], proof["media_verified"]
    row = records.read(("incident-" if interrupted else "") + "standard.json")
    previous = records.prior.release
    records.validate(row, proof, "standard", interrupted=interrupted)
    assert records.prior.release is previous
    checks = row["diagnostics"]
    if issue == "release":
        checks[1]["release"] = checks[0]["release"]
    elif issue == "counter":
        checks[2]["waiting"] = 1
    elif issue == "type":
        checks[0]["running"] = False
    elif issue == "extra":
        checks[-1]["unknown"] = 0
    elif issue == "missing":
        checks.pop()
    elif issue == "switch":
        row["switches"][1]["proxy_changed"] = True
    elif interrupted:
        row["recovery"]["retry_count"] = 2
    else:
        row["after_restore"]["receipts"] -= 1
    with pytest.raises(AssertionError):
        records.validate(row, proof, "standard", interrupted=interrupted)
    assert records.prior.release is previous


def test_stopped_snapshot_only_tolerates_empty_main_wal(harness, monkeypatch):
    before = {"data/state.sqlite3": b"main", "data/other-wal": b"other"}
    wal = "data/state.sqlite3-wal"
    files = dict(before)
    monkeypatch.setattr(harness, "FINGERPRINT", lambda _: dict(files))
    assert harness.stopped_files(None) == before
    files[wal] = sha256(b"").digest()
    assert harness.stopped_files(None) == before
    files[wal] = sha256(b"pending").digest()
    with pytest.raises(AssertionError):
        harness.stopped_files(None)
