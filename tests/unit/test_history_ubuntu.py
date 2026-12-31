"""Compare ARM64 classroom records in memory without booting or installing a guest."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu classroom verification requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / "docs/testing/assets"
VM = ROOT / "tests/isolated/classroom_vm"
saved = sys.path[:]
try:
    sys.path.insert(0, str(VM))
    import check_readiness_ubuntu as earlier
    import check_history_ubuntu as host
finally:
    sys.path[:] = saved


def _prior(edition):
    path = PROOF / "grade180/pair" / edition / "summary.json"
    return json.loads(path.read_bytes())["receipt"]["guest_result"]


def _example(edition):
    # Reuse only the platform and recovery data from the previous ARM64 trial.
    platform = _prior(edition)
    upgrade = json.loads((PROOF / "grade188" / f"{edition}-switch.json").read_bytes())
    fresh = json.loads((PROOF / "grade188" / f"{edition}.json").read_bytes())
    for key in ("guest", "interruption", "image", "platform", "scratch_removed"):
        upgrade[key] = platform[key]
    del upgrade["retained_empty_directories"]
    upgrade["diagnostics"] = [dict(item, release="3405e7cc80d5") for item in platform["diagnostics"]]
    upgrade["routes"].append(deepcopy(upgrade["routes"][0]))
    for key in ("bytes", "retained_empty_directories", "scratch_removed", "local_https",
                "passed", "synthetic", "production_approved"):
        del fresh[key]
    upgrade["fresh_install"] = dict(fresh, platform="ubuntu")
    upgrade["field_checks"] = host.inputs.field_reference(edition)
    return upgrade


@pytest.fixture(scope="module")
def runners():
    before = sys.path[:]
    try:
        return earlier.arm64(), host.arm64()
    finally:
        sys.path[:] = before


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_history_wrapper_preserves_prior_receipt_checks(runners, edition):
    old, current = runners
    original, example = _prior(edition), _example(edition)
    snapshot = deepcopy(example)
    assert old.vm is not current.vm
    assert old.vm.manifest is earlier.inputs.manifest
    assert current.vm.manifest is host.inputs.manifest
    old.validate(original, edition)
    current.validate(example, edition)
    assert example == snapshot
    for runner, mixed in ((old, example), (current, original)):
        with pytest.raises(ValueError):
            runner.validate(mixed, edition)
    other = "google" if edition == "standard" else "standard"
    with pytest.raises(ValueError):
        current.validate(example, other)
    with pytest.raises(ValueError):
        current.validate(dict(example, fresh_install=_example(other)["fresh_install"]), edition)
    old.validate(original, edition)


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guest_carries_reviewed_operator_tool_and_both_lessons(edition):
    inputs = host.inputs
    parts = inputs.payload("arm64", edition)
    assert sha256(parts[inputs.site.COMMAND]).hexdigest() == inputs.site.PIN
    assert parts["operations_history_release.py"] == (ROOT / "scripts/portal_update/operations_history_release.py").read_bytes()
    assert "readiness_release.py" not in parts
    guest = parts["seat_update_guest.py"]
    assert inputs.kit.PIN.encode() in guest and inputs.site.PIN.encode() in guest
    assert b"--routes-stdin" in guest and b"@COMMANDS@" not in guest
    assert guest.index(b"lesson.exercise(app, args)") < guest.index(b"lesson._lesson(fresh)")
    assert guest.index(b"lesson._lesson(fresh)") < guest.index(b"assert field == expected_field")
    assert b"@EDITION@" not in parts["fast_update_trial"] and edition.encode() in parts["fast_update_trial"]


@pytest.mark.parametrize("field,value", [
    ("field_checks", None), ("field_checks.wrong_edition.ok", True),
    ("field_checks.upgraded.routes", "not_checked"), ("field_checks.fresh.https", ["web"]),
    ("field_checks.after_recovery.installation", "verified"), ("field_checks.stopped_files.routes", "passed"),
    ("history_teacher_denied", False), ("fresh_install.history_teacher_denied", False),
    ("fresh_install.report_progress.linked_scores", [60, 100]), ("fresh_install.report_progress.submitted", 2),
    ("report_score_after_resubmission", 60), ("submitted", 1), ("reports_saved", 2),
    ("upgrade.preservation.submission_receipts", 4), ("rollback.preservation.submission_receipts", 2),
    ("interruption.data_config_unchanged", False), ("interruption.recovered", "pending"),
    ("interruption.report_revisions", 0), ("gradebook.private_draft_preserved", False),
    ("draft_identical_both_switches", False), ("scratch_removed", False), ("production_approved", True),
])
def test_incomplete_or_inconsistent_history_is_rejected(runners, field, value):
    _, current = runners
    record = _example("google")
    cursor = record
    *steps, key = field.split(".")
    for step in steps:
        cursor = cursor[step]
    assert cursor[key] != value
    cursor[key] = value
    with pytest.raises(ValueError):
        current.validate(record, "google")
