"""Replay only intentionally compact synthetic evidence. Never use an operator's vault in tests."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu recovery tool needs POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
previous = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_emergency as trial
finally:
    sys.path[:] = previous


@pytest.fixture(scope="module", params=trial.vm.EDITIONS)
def evidence(request):
    ed = request.param
    proof = ROOT / "docs/testing/assets/seat140/servers" / ed / "evidence.json"
    return ed, json.loads(proof.read_bytes())


def test_three_stage_proof(evidence):
    ed, data = evidence
    outcomes = trial.reports(data, ed)
    assert outcomes["reserve"]["edition"] == ed and outcomes["rehearse"]["access_review_confirmed"] is False
    assert outcomes["restore"] == outcomes["verify"] and outcomes["verify"]["access_review_confirmed"] is True
    assert all(s["production_approved"] is False for s in list(outcomes.values())[1:])
    assert outcomes["verify"]["counts"] == dict(receipts=1, results=1, published=1)


@pytest.mark.parametrize("phase", ("reserve", "rehearse", "restore", "verify"))
@pytest.mark.parametrize("change", ("origin", "machine", "approval", "closure", "edition", "private", "score",
                                    "parent", "archive", "source", "snapshot", "created", "missing", "duplicate"))
def test_no_mixed_chain_even_with_rehashed_report(evidence, phase, change):
    ed, data = evidence
    docs = deepcopy(data)
    row = docs[int(phase != "reserve")]
    old, = [s for s in row["serial"].splitlines() if s.startswith("[recovery] " + phase + " ")]
    doc = json.loads(old.split(" ", 3)[3])
    edits = {
        "origin": ("origin", "0"*64), "machine": ("machine", "1"*64),
        "approval": ("access_review_confirmed", not doc["access_review_confirmed"]),
        "closure": ("closure_sha256", "3"*64), "edition": ("edition", "google" if ed == "standard" else "standard"),
        "private": ("private", "must not pass"), "score": ("counts", dict(doc["counts"], published=True)),
        "parent": ("previous_sha256", "4"*64), "archive": ("archive_sha256", "5"*64),
        "source": ("source_sha256", "6"*64), "snapshot": ("snapshot_id", "20260101T000000Z-aaaaaaaaaaaa"),
        "created": ("created_at", "2026-02-31T00:00:00Z")
    }
    if change in ("missing", "duplicate"):
        new = "" if change == "missing" else old + "\n" + old
    else:
        key, val = edits[change]
        raw = trial.encode(dict(doc, **{key: val}))
        new = f"[recovery] {phase} {sha256(raw).hexdigest()} {raw[:-1].decode()}"
    assert new != old
    row["serial"] = row["serial"].replace(old, new)
    with pytest.raises((trial.emergency.base.Stop, ValueError)):
        trial.reports(docs, ed)


@pytest.mark.parametrize("event", ["blocked-reserve", "blocked-closure", "blocked-review-missing",
                                   "blocked-review-mismatch", "verified", "backed-up"])
def test_cannot_skip_a_denial_or_final_verification(evidence, event):
    _, data = evidence
    record = deepcopy(data[1])
    assert record["serial"].count("[boot] " + event) == 1
    record["serial"] = record["serial"].replace("[boot] " + event, "[boot] invalid")
    with pytest.raises(ValueError):
        trial.move.decode(record, 1)
