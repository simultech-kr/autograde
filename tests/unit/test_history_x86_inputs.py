"""Compare synthetic AMD64 results and both payloads entirely in memory."""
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
    import check_history_ubuntu as arm
    import check_history_x86 as host
finally:
    sys.path[:] = saved


def _arm(edition):
    path = PROOF / "grade190/pair" / edition / "summary.json"
    return json.loads(path.read_bytes())["receipt"]


def _platform(edition):
    path = PROOF / "grade176/x86" / edition / "summary.json"
    return json.loads(path.read_bytes())["guest_result"]


def _example(edition):
    # Retain both real history lessons. Only CPU-specific values come from the earlier VM.
    result = _arm(edition)["guest_result"]
    platform = _platform(edition)
    for key in ("architecture", "node", "checker_sha256"):
        result["guest"][key] = platform["guest"][key]
    result["image"] = result["fresh_install"]["image"] = platform["image"]
    for diagnostic in result["diagnostics"]:
        diagnostic["cpu"] = "amd64"
    return result


def _pins(edition, payload, checker):
    # Reconstruct the file list independently from the published release checksums.
    lines = (PROOF / "grade190/media.sha256").read_text().splitlines()
    media = {name: pin for pin, name in (line.split("  ", 1) for line in lines)}
    archive = f"candidate/portal/Autograde-Portal-{edition}.zip"
    return {
        "old.zip": media["Autograde-Portal-Review-e0d6c0c18db4/" + archive],
        "new.zip": media["Autograde-Portal-Review-3405e7cc80d5/" + archive],
        "update.pyz": media["Autograde-Portal-Maintenance-3405e7cc80d5/Autograde-Update-3405e7cc80d5.pyz"],
        "checker.pyz": checker,
        **{name: sha256(body).hexdigest() for name, body in payload.items()},
    }


@pytest.fixture(scope="module")
def runner():
    before = sys.path[:]
    try:
        return host.amd64(baseline=True)
    finally:
        sys.path[:] = before


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_cpu_and_edition_must_match_both_installations(runner, edition):
    original = _arm(edition)["guest_result"]
    example = _example(edition)
    snapshot = deepcopy(example)
    arm.inputs.validate(original, edition)
    runner.validate(example, edition)
    assert example == snapshot
    other = "google" if edition == "standard" else "standard"
    with pytest.raises(ValueError):
        arm.inputs.validate(example, edition)
    for record, chosen in (
        (original, edition), (example, other), (_platform(edition), edition),
        (dict(example, fresh_install=_example(other)["fresh_install"]), edition),
        (dict(example, field_checks=_example(other)["field_checks"]), edition),
    ):
        with pytest.raises(ValueError):
            runner.validate(record, chosen)
    arm.inputs.validate(original, edition)


@pytest.mark.parametrize("field,value", [
    ("guest.architecture", "aarch64"), ("guest.node", "v26.15.1"),
    ("guest.checker_sha256", arm.inputs.CHECKER), ("guest.network_interfaces", ["lo", "eth0"]),
    ("guest.containers_remaining", 1), ("image", arm.inputs.IMAGE), ("fresh_install.image", arm.inputs.IMAGE),
    ("diagnostics.0.cpu", "arm64"), ("diagnostics.1.code", "UPD-RECOVER"),
    ("diagnostics.2.release", "e0d6c0c18db4"), ("diagnostics.2.elapsed_seconds", True),
    ("upgrade.stale_backup_rejected", False), ("rollback.preservation.submission_receipts", 2),
    ("interruption.after_source_move", False), ("interruption.recovered", "pending"),
    ("interruption.repeat_no_pending", False), ("interruption.data_config_unchanged", False),
    ("field_checks.fresh.https", ["web"]), ("field_checks.upgraded.routes", "not_checked"),
    ("field_checks.wrong_edition.ok", True), ("field_checks.after_recovery.installation", "verified"),
    ("field_checks.stopped_files.routes", "passed"), ("fresh_install.history_teacher_denied", False),
    ("fresh_install.report_progress.linked_scores", [60, 100]), ("python_validation", [100, 60]),
    ("scratch_removed", False), ("production_approved", True),
])
def test_incomplete_or_mixed_evidence_is_rejected(runner, field, value):
    data = _example("google")
    cursor = data
    *steps, key = field.split(".")
    for step in steps:
        cursor = cursor[int(step)] if isinstance(cursor, list) else cursor[step]
    assert cursor[key] != value
    cursor[key] = value
    with pytest.raises(ValueError):
        runner.validate(data, "google")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guest_retains_the_history_lesson_and_arm_input_hash(edition):
    adapter = host.inputs
    assert adapter.inputs is not arm.inputs.inputs
    assert arm.inputs.inputs.payload is arm.inputs.payload
    assert adapter.inputs.payload is adapter.payload
    parts = adapter.payload("amd64", edition)
    original = arm.inputs.payload("arm64", edition)
    assert parts.keys() == original.keys() - {"fast_update_trial"}
    changed = {name for name in parts if parts[name] != original[name]}
    assert changed == {"connection_update_ide.py", "seat_update_guest.py", "seat_lesson.py"}
    assert parts["operations_history_release.py"] == (ROOT / "scripts/portal_update/operations_history_release.py").read_bytes()
    guest, lesson = parts["seat_update_guest.py"], parts["seat_lesson.py"]
    assert adapter.amd.CHECKER.encode() in guest and arm.inputs.CHECKER.encode() not in guest
    assert adapter.amd.IMAGE.encode() in lesson and arm.inputs.IMAGE.encode() not in lesson
    assert arm.inputs.kit.PIN.encode() in guest and arm.inputs.site.PIN.encode() in guest
    assert b"--routes-stdin" in guest and b"@COMMANDS@" not in guest
    assert guest.index(b"lesson.exercise(app, args)") < guest.index(b"check_server(\"after_recovery\"")
    assert guest.index(b"lesson._lesson(fresh)") < guest.index(b"assert field == expected_field")
    assert lesson.count(b"time.monotonic() + 600\n") == 2
    assert lesson.count(b"assert all(checks[") == 2
    proof = _arm(edition)
    pins = _pins(edition, original, proof["guest_result"]["guest"]["checker_sha256"])
    assert arm.inputs.base.vm.receipt(pins, proof["guest_result"]) == proof


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_receipt_binds_the_exact_guest_and_single_thread_profile(runner, edition):
    data = _example(edition)
    pins = _pins(edition, host.inputs.payload("amd64", edition), data["guest"]["checker_sha256"])
    assert sha256(runner.encode(pins)).hexdigest() == host.PINS[edition]
    files = runner.spec(edition)
    assert b"tcg,thread=single" in files["assemble"]
    receipt = runner.receipt(edition, pins, files, data, "a" * 64, 240 << 20)
    assert receipt["schema"] == "ubuntu-history-x86-v1"
    assert (receipt["previous"], receipt["release"]) == ("e0d6c0c18db4", "3405e7cc80d5")
    assert receipt["tcg_thread"] == "single" and receipt["vcpus"] == 2
    assert receipt["emulated"] is True and receipt["physical_server"] is receipt["production_approved"] is False
    assert receipt["inputs"] == {**pins, "node.tgz": runner.runner.NODE_PIN,
                                 **{name: sha256(raw).hexdigest() for name, raw in files.items()}}
    for name in pins:
        with pytest.raises(ValueError):
            runner.receipt(edition, {**pins, name: "0" * 64}, files, data, "a" * 64, 240 << 20)
    with pytest.raises(ValueError):
        runner.receipt(edition, pins, dict(files, assemble=b"changed"), data, "a" * 64, 240 << 20)


def test_manifest_requires_amd64_edition_and_verified_site(monkeypatch):
    adapter = host.inputs
    media = Path("/synthetic")
    for cpu, edition in (("arm64", "google"), ("amd64", "unknown")):
        with pytest.raises(ValueError):
            adapter.manifest(media, edition, cpu=cpu)
        with pytest.raises(ValueError):
            adapter.payload(cpu, edition)

    def site(folder, *, check):
        assert folder == media / adapter.history.site.FOLDER and check is True
        return {"verified": False}

    monkeypatch.setattr(adapter.history.site, "build", site)
    monkeypatch.setattr(adapter.inputs, "manifest", lambda *a, **kw: pytest.fail("unverified site"))
    with pytest.raises(ValueError):
        adapter.manifest(media, "standard", cpu="amd64")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_instrumentation_preserves_the_first_attempt_key_but_binds_new_bytes(edition, runner):
    newer = host.amd64()
    original = host.inputs.payload("amd64", edition)
    observed = host.observed_input().payload("amd64", edition)
    assert original.keys() == observed.keys()
    assert {k for k in original if original[k] != observed[k]} == {host.GUEST}
    assert b"[deploy] observed" in observed[host.GUEST] and b"[deploy] observed" not in original[host.GUEST]
    assert host.inputs.payload("amd64", edition) == original
    data = _example(edition)
    checker = data["guest"]["checker_sha256"]
    pins = _pins(edition, observed, checker)
    assert sha256(newer.encode(pins)).hexdigest() == host.OBSERVED[edition]
    files, previous = newer.spec(edition), runner.spec(edition)
    assert {k for k in files if previous[k] != files[k]} == {"ag-init"}
    assert b"QA kernel summary" in files["ag-init"]
    work = Path("/builder")
    assert newer.retry_key(edition, work, pins, files) == runner.retry_key(
        edition, work, _pins(edition, original, checker), previous)
    observed_receipt = newer.receipt(edition, pins, files, data, "a" * 64, 240 << 20)
    assert observed_receipt["inputs"][host.GUEST] == pins[host.GUEST]
    assert observed_receipt["inputs"]["ag-init"] == newer.runner.profile.INIT
    for wrong_pins, wrong_files in ((pins, previous), (_pins(edition, original, checker), files),
                                    ({**pins, "new.zip": "0" * 64}, files)):
        with pytest.raises(ValueError):
            newer.retry_key(edition, work, wrong_pins, wrong_files)
        with pytest.raises(ValueError):
            newer.receipt(edition, wrong_pins, wrong_files, data, "a" * 64, 240 << 20)
