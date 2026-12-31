"""Offline input and comparison tests. No guest, trial output or installation is created."""
import ast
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
    import check_gradebook_ubuntu as earlier
    import check_readiness_ubuntu as host
finally:
    sys.path[:] = saved


def _prior(cpu, edition):
    name = "pair" if cpu == "arm64" else "x86"
    data = json.loads((PROOF / "grade176" / name / edition / "summary.json").read_bytes())
    return data.get("receipt", data)["guest_result"]


def _example(cpu, edition):
    # Construct independent in-memory comparator inputs from the Mac records.
    # Only the guest environment and interruption shape come from the older run.
    platform = _prior(cpu, edition)
    upgrade = json.loads((PROOF / "grade179" / (edition + ".json")).read_bytes())
    fresh = json.loads((PROOF / "grade178" / (edition + ".json")).read_bytes())
    for key in ("guest", "interruption", "image", "platform", "scratch_removed"):
        upgrade[key] = platform[key]
    del upgrade["retained_empty_directories"]
    upgrade["diagnostics"] = [dict(item, release="e0d6c0c18db4") for item in platform["diagnostics"]]
    upgrade["routes"].append(deepcopy(upgrade["routes"][0]))
    for key in ("bytes", "retained_empty_directories", "scratch_removed", "local_https",
                "passed", "synthetic", "production_approved"):
        del fresh[key]
    fresh.update(platform="ubuntu", image=platform["image"])
    upgrade["fresh_install"] = fresh
    return upgrade


@pytest.fixture(scope="module", params=["arm64", "amd64"])
def machine(request):
    before = sys.path[:]
    try:
        cpu = request.param
        old = getattr(earlier, cpu)()
        current = getattr(host, cpu)()
        return cpu, old, current
    finally:
        sys.path[:] = before


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_earlier_inputs_and_host_still_validate_only_their_own_release(machine, edition):
    cpu, old, current = machine
    original = _prior(cpu, edition)
    example = _example(cpu, edition)
    snapshot = deepcopy(example)
    assert earlier.inputs.kit.LABEL == "abc69d6ee0b9"
    assert host.inputs.kit.LABEL == "e0d6c0c18db4"
    assert earlier.inputs.base.trial.reference is earlier.inputs.reference
    assert host.inputs.base.trial.reference is host.inputs.reference
    assert earlier.inputs.base.vm is not host.inputs.base.vm
    assert "check_course_readiness_update.py" not in earlier.inputs.gradebook_guest.PINS
    if cpu == "arm64":
        assert old.RELEASE == earlier.inputs.kit.LABEL and current.RELEASE == host.inputs.kit.LABEL
        assert old.vm.manifest is old.manifest is earlier.inputs.manifest
        assert current.vm.manifest is current.manifest is host.inputs.manifest
    else:
        assert old.SCHEMA == "ubuntu-gradebook-x86-v1" and current.SCHEMA == "ubuntu-readiness-x86-v1"
        assert old.seat.MAC == earlier.inputs.MAC and current.seat.MAC == host.inputs.MAC
    old.validate(original, edition)
    current.validate(example, edition)
    assert example == snapshot
    for runner, mixed in ((old, example), (current, original)):
        with pytest.raises(ValueError):
            runner.validate(mixed, edition)
    with pytest.raises(ValueError):
        current.validate(example, "standard" if edition == "google" else "google")
    old.validate(original, edition)


def _functions(code):
    return {f.name: ast.dump(f) for f in ast.parse(code).body if isinstance(f, ast.FunctionDef)}


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guest_runs_independent_install_and_switch_with_reviewed_lesson(machine, edition):
    cpu, _, _ = machine
    payload = host.inputs.payload(cpu, edition)
    assert "gradebook_release.py" not in payload and "connection_release.py" not in payload
    assert payload["readiness_release.py"] == (ROOT / "scripts/portal_update/readiness_release.py").read_bytes()
    assert "gradebook_release.py" in earlier.inputs.payload(cpu, edition)
    guest = payload["seat_update_guest.py"]
    assert host.inputs.kit.PIN.encode() in guest and earlier.inputs.kit.PIN.encode() not in guest
    assert host.inputs.ZIP.encode() in guest
    assert b"archive=args.target, sha256=expected[args.target]" in guest
    assert guest.index(b"lesson.exercise(app, args)") < guest.index(b"interrupted_switch(app, args, lesson)\n        assert len(notices)")
    assert guest.index(b"assert fresh.root != app.root") < guest.index(b"lesson._lesson(fresh)") < guest.index(
        b'log["fresh_install"] = fresh.log')
    assert b'fresh.invoke("status")["running"]' in guest
    lesson = payload["seat_lesson.py"]
    assert _prior(cpu, edition)["image"].encode() in lesson
    assert b"UPD-GRADEBOOK-DRAFT" not in lesson
    # The slower emulator gets more time but must run the same assertions.
    if cpu == "amd64":
        assert lesson.count(b"time.monotonic() + 600") == 1
        lesson = lesson.replace(b"time.monotonic() + 600", b"time.monotonic() + 100")
        assert lesson.count(b"timeout=120)") == 1
        lesson = lesson.replace(b"timeout=120)", b"timeout=30)")
    else:
        assert edition.encode() in payload["fast_update_trial"] and b"@EDITION@" not in payload["fast_update_trial"]
    generated = _functions(lesson)
    for filename, names in (
        ("check_course_readiness_install.py", ("_section", "_notice", "_check", "_lesson")),
        ("check_course_readiness_update.py", ("exercise",)),
        ("check_gradebook_install.py", ("_private_snapshot",)),
        ("check_seat_update.py", ("transition", "fingerprint")),
    ):
        original = _functions((VM.parent / filename).read_bytes())
        for name in names:
            assert generated[name] == original[name]


@pytest.mark.parametrize("tag, fresh", [("grade178", True), ("grade179", False)])
def test_each_mac_proof_is_independently_pinned(monkeypatch, tag, fresh):
    target = PROOF / tag / "standard.json"
    pins = host.inputs.FRESH if fresh else host.inputs.MAC
    assert sha256(target.read_bytes()).hexdigest() == pins["standard"]
    read = host.inputs._read
    monkeypatch.setattr(host.inputs, "_read", lambda p, limit: read(p, limit) + (b" " if p == target else b""))
    with pytest.raises(ValueError):
        host.inputs.validate(_example("arm64", "standard"), "standard")
    assert host.inputs._mac("standard", not fresh)["operator_zip"] == "standard"


@pytest.mark.parametrize("field,value", [
    ("fresh_install", None), ("fresh_install.source_commit", earlier.inputs.COMMITS[2]),
    ("fresh_install.teacher_scoped", False), ("fresh_install.backup_receipts", 1),
    ("fresh_install.routes", []), ("fresh_install.python_validation", [100, 60]),
    ("fresh_install.privileged_status_denied", False), ("fresh_install.ttl_present", False),
    ("fresh_install.latest", 100), ("fresh_install.previous_best", 60),
    ("fresh_install.stopped", False), ("fresh_install.extra", "unreviewed"),
    ("upgrade.after", "abc69d6ee0b9"), ("rollback.preservation.submission_receipts", 2),
    ("draft_identical_both_switches", False), ("same_report_head", False),
    ("gradebook.republished_after_rollback", False), ("other_downloads_denied", False),
    ("previous_best", [60, 100]), ("diagnostics", []), ("routes", []),
    ("interruption.data_config_unchanged", False), ("guest.network_interfaces", ["lo", "eth0"]),
    ("google_connection.student_remains_active", False), ("scratch_removed", False),
    ("teacher_scoped", 1), ("production_approved", True),
])
def test_partial_or_mixed_outcomes_do_not_pass(machine, field, value):
    cpu, _, runner = machine
    record = _example(cpu, "google")
    cursor = record
    *steps, key = field.split(".")
    for step in steps:
        cursor = cursor[step]
    cursor[key] = value
    with pytest.raises(ValueError):
        runner.validate(record, "google")


def test_fresh_install_must_match_the_same_edition_and_cpu(machine):
    cpu, _, runner = machine
    data = _example(cpu, "standard")
    for wrong in (_example(cpu, "google"), _example("arm64" if cpu == "amd64" else "amd64", "standard")):
        with pytest.raises(ValueError):
            runner.validate(dict(data, fresh_install=wrong["fresh_install"]), "standard")
