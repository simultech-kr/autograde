"""Verify event ordering and input identities without a VM or an installed server."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("pwd")
saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import check_publication_move as trial
finally:
    sys.path[:] = saved


@pytest.fixture
def resources(monkeypatch):
    payload = {"Autograde-Portal-standard.zip": b"synthetic payload",
               "boot_candidate.py": (trial.HERE / "boot_candidate.py").read_bytes(),
               "field_backup.py": b"synthetic reference"}
    mock_pin = sha256(payload["Autograde-Portal-standard.zip"]).hexdigest()
    monkeypatch.setattr(trial.kit, "ARCHIVES", {**trial.kit.ARCHIVES, "standard": mock_pin})
    return payload


@pytest.fixture
def records(resources):
    # Rebind a copy of the sanitized reference events to a synthetic payload.
    z = trial.HERE.parents[2] / "docs/testing/assets/seat127/server/evidence.json"
    entries = json.loads(z.read_bytes())
    for i, record in enumerate(entries):
        prior = trial.move.decode(entries[0], 0) if i else None
        program = trial.controller(resources, prior)["controller.py"]
        head, rest = record["serial"].split("\n", 1)
        assert head.startswith("[field] program-")
        record["serial"] = "[field] program-" + sha256(program).hexdigest() + "\n" + rest
    return entries


def test_publication_lesson_and_guests(resources, records):
    observed = trial.verify(resources, records)
    assert observed["release"] == trial.kit.RELEASE and observed["production_approved"] is False
    assert observed["teacher_exam_receipts"] and observed["withdrawn_exam_denied"]
    assert observed["git_revisions"] == 3 and observed["stale_content_denied"]
    assert observed["backup_monitor"][0][-1] == "saved"
    assert observed["backup_monitor"][1][-1] == "replacement"


@pytest.mark.parametrize("side,event", [(s, e) for s, group in enumerate(trial.FIELDS) for e in group])
def test_each_observation_must_be_present(resources, records, side, event):
    records[side]["serial"] = records[side]["serial"].replace("[field] " + event, "other")
    with pytest.raises(ValueError):
        trial.verify(resources, records)


@pytest.mark.parametrize("failure", ["foreign", "installer", "controller", "time", "log", "reordered", "late"])
def test_invalid_proof_does_not_replay(resources, records, failure):
    if failure in ("foreign", "installer"):
        resources["field_backup.py" if failure == "foreign" else "Autograde-Portal-standard.zip"] = b"unknown"
    elif failure == "controller":
        records[0]["serial"] = records[0]["serial"].replace("program-", "program-a")
    elif failure == "time":
        records[1]["serial"] = records[1]["serial"].replace("[boot] blocked-copy", "Waiting for the offline clock 300\n[boot] blocked-copy")
    elif failure == "log":
        records[0]["serial"] = "unexpected private record\n" + records[0]["serial"]
    elif failure == "reordered":
        records[0]["serial"] = records[0]["serial"].replace("[field] baseline", "[field] download")
    else:
        lines = records[1]["serial"].splitlines()
        lines.remove("[field] replacement")
        lines.insert(lines.index("[boot] stopped"), "[field] replacement")
        records[1]["serial"] = "\n".join(lines)
    with pytest.raises(ValueError):
        trial.verify(resources, records)
