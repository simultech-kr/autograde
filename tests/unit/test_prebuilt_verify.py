"""Independent transcript replay for the offline prebuilt web installation."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu host checks use POSIX tooling", allow_module_level=True)

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm")]
    import first_x86_verify as previous
    import prebuilt_verify as trial
    from scripts.first_class_receiving import profiles
    from test_first_x86_verify import pair
finally:
    sys.path[:] = old


def synthetic(edition="standard", **kwargs):
    evidence, inputs = pair(edition, **kwargs)
    for pins, row in zip(inputs, evidence, strict=True):
        row["serial"] = row["serial"].replace("v24.18.0", "v26.15.1")
        pins.update(profiles()[edition + "-amd64"]["members"])
        pins["Autograde-Web.pyz"] = trial.WEB_PINS[edition]
        for filename in trial._SCRIPTS:
            pins.setdefault(filename, "c" * 64)
    return evidence, inputs


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_new_profile_preserves_receipts_and_leaves_prior_verifier_intact(edition):
    data = root / "docs/testing/assets/seat158" / (edition + ".json")
    assert trial.WEB_PINS[edition] == json.loads(data.read_bytes())["target_sha256"]
    originals = pair(edition)
    old_result = previous.verify(edition, *originals)
    evidence, inputs = synthetic(edition)
    before = deepcopy((evidence, inputs))
    result = trial.verify(edition, evidence, inputs)
    assert before == (evidence, inputs)
    assert result["node"] == "v26.15.1" and old_result["node"] == "v24.18.0"
    assert result["reports"] == old_result["reports"] and len(result["reports"]) == 5
    assert result["current"] == 60 and result["previous_best"] == 100
    assert result["production_approved"] is result["actual_google_signin"] is result["physical_server_verified"] is False
    assert trial.verify(edition, result["evidence"], inputs) == result
    for step, item in enumerate(result["evidence"]):
        assert trial.compact(evidence[step]["serial"]) == item["serial"]
        assert trial.decode(item, step) == json.loads(evidence[step]["raw"])
        assert item["serial"].splitlines()[2] == trial.GUEST
        with pytest.raises(ValueError):
            previous.decode(item, step)
    assert previous.verify(edition, *originals) == old_result


@pytest.mark.parametrize("step", [0, 1])
@pytest.mark.parametrize("new", ["v24.18.0", "v26.15.0", "v26.15.1 private", "v26.15.1\nextra", ""])
def test_rejects_an_old_or_unrecognized_guest_on_either_boot(step, new):
    evidence, inputs = synthetic()
    item = evidence[step]
    item["serial"] = item["serial"].replace("v26.15.1", new)
    for check, args in ((trial.compact, (item["serial"],)), (trial.decode, (item, step)),
                        (trial.verify, ("standard", evidence, inputs))):
        with pytest.raises(ValueError):
            check(*args)


@pytest.mark.parametrize("change", ["missing", "unknown", "both-wrong", "mixed", "old-runtime",
                                    "missing-script", "changed-guide", "missing-kit-hash"])
def test_each_boot_requires_the_exact_web_tool_and_kit(change):
    evidence, inputs = synthetic()
    for pins in inputs[:1 if change == "mixed" else 2]:
        if change == "missing":
            del pins["Autograde-Web.pyz"]
        elif change == "unknown":
            pins["unexpected.py"] = "a" * 64
        elif change in ("both-wrong", "mixed"):
            pins["Autograde-Web.pyz"] = trial.WEB_PINS["google"]
        elif change == "old-runtime":
            pins["Autograde-Runtime-amd64.zip"] = "1" * 64
        elif change == "missing-script":
            del pins["first_class_lesson.py"]
        elif change == "changed-guide":
            pins["START.html"] = "f" * 64
        else:
            del pins["SHA256SUMS"]
    with pytest.raises(ValueError):
        trial.verify("standard", evidence, inputs)


@pytest.mark.parametrize("tamper", [
    ("second", "machine", "2" * 64), ("second", "score", 100), ("second", "checked_receipts", 1),
    ("reserve", "source_sha256", "a" * 64), ("rehearse", "previous_sha256", "c" * 64),
    ("restore", "access_review_confirmed", False), ("verify", "production_approved", True),
])
def test_prebuilt_replay_rejects_resealed_broken_chains(tamper):
    with pytest.raises(ValueError):
        trial.verify("standard", *synthetic(tamper=tamper))
