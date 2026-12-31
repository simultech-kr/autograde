"""Exercise the diagnostic verifier with fixtures only, without Docker or a VM."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu station transport requires POSIX", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    from practice import diagnose82 as gate, diagnose82_guest as child, diagnose82_v2 as bound
finally:
    sys.path[:] = original

vm = gate.vm
ASSETS = ROOT / "docs/testing/assets"


def fixture():
    entry = json.loads((ASSETS / "station80/delivery.json").read_bytes())["kits"]["arm64"]
    assert entry["sha256"] == vm.TOOL_PIN
    spec = dict(release="R10.49.62", receipts=entry["receipt_shapes"], runner_image="fixture-image")
    blobs = {name: (ASSETS / "station80-arm/standard" / name).read_bytes() for name in gate.FILES}
    for step, code in gate.OUTCOMES.items():
        if step in ("diagnose", "recheck"):
            continue
        ok = step != "missing"
        doc = dict(ok=ok, edition="standard" if ok else None, production_approved=False, release=spec["release"], code=code)
        if step in ("install", "grader", "probe"):
            doc.update(target=vm.TARGET, runner_image=spec["runner_image"])
        else:
            doc.update(cpu="arm64", message=vm.field.HINTS[code], signed=False, physical_hardware_verified=False,
                       external_google_account_tested=False)
        blobs[step + ".json"] = gate.encode(doc)
    diagnosis = dict(schema="autograde.web-diagnosis.v1", release=spec["release"], edition="standard",
                     station_sha256=vm.TOOL_PIN, server_sha256=vm.fresh.package("standard")["sha256"],
                     target=vm.TARGET, production_approved=False, synthetic=True, stage="verified", verified=True,
                     previous_best=100, restored=True, scores=[60, 100, 60], code="passed", ok=True,
                     node_version="v26.15.1", extra="do-not-export",
                     runs=[dict(phase=phase, result="exit", stop_requested=True, value=0, private="do-not-export")
                           for phase in ("initial", "restored")])
    blobs["recheck.json"] = blobs["diagnosis.json"] = blobs["diagnose.json"] = gate.encode(diagnosis)
    return spec, blobs


def test_offline_guest_guard_and_unchanged_station(monkeypatch, capsys):
    guest = (gate.HERE / "diagnose82_guest.py").read_bytes()
    assert gate.digest(guest) == gate.GUEST
    assert gate.transport(None).verify is gate.verify and vm.verify is not gate.verify
    monkeypatch.delenv("AUTOGRADE_DIAGNOSE_VM", raising=False)
    with pytest.raises(SystemExit) as stop:
        child.trial()
    assert stop.value.code == 1 and capsys.readouterr().out == "FAIL environment invalid\n"


@pytest.mark.parametrize("result,value", [("exit", 0), ("exit", 143), ("signal", 15)])
def test_checked_shutdown_per_service_and_only_public_fields(result, value):
    spec, blobs = fixture()
    diagnosis = json.loads(blobs["diagnosis.json"])
    diagnosis["runs"][1].update(result=result, value=value)
    blobs["diagnosis.json"] = gate.encode(diagnosis)
    blobs["recheck.json"] = blobs["diagnose.json"] = json.dumps(diagnosis).encode()
    checked, files = gate.validate(blobs, spec, vm.TOOL_PIN)
    assert b"do-not-export" not in gate.encode(checked)
    assert checked["runs"][1]["value"] == value
    assert files["receipt.json"] == blobs["receipt.json"]


@pytest.mark.parametrize("change", [
    {"phase": "initial"}, {"result": "signal", "value": 9}, {"result": "exit", "value": 15},
    {"result": "signal", "value": 143}, {"value": False}, {"stop_requested": False}, {"stop_requested": 1},
])
def test_early_or_unexplained_exit_is_not_a_success(change):
    spec, blobs = fixture()
    diagnosis = json.loads(blobs["diagnosis.json"])
    diagnosis["runs"][-1].update(change)
    blobs["recheck.json"] = blobs["diagnosis.json"] = blobs["diagnose.json"] = gate.encode(diagnosis)
    with pytest.raises(ValueError):
        gate.validate(blobs, spec, vm.TOOL_PIN)


def test_claims_scores_missing_run_and_changed_files_rejected():
    spec, blobs = fixture()
    original = json.loads(blobs["diagnosis.json"])
    for key, value in (("runs", original["runs"][:1]), ("scores", [60, 100, 100]),
                       ("previous_best", 60), ("physical_hardware_verified", True), ("production_approved", True),
                       ("server_sha256", "0" * 64), ("station_sha256", "0" * 64), ("stage", "recheck")):
        changed = deepcopy(blobs)
        changed["recheck.json"] = changed["diagnosis.json"] = changed["diagnose.json"] = gate.encode(
            dict(original, **{key: value}))
        with pytest.raises(ValueError):
            gate.validate(changed, spec, vm.TOOL_PIN)
    for name in ("diagnosis.json", "verify.json", "recheck.json", "missing.json", "summary.json", "RESULT.html"):
        changed = dict(blobs)
        changed[name] = changed[name] + b"\n" if name in gate.FILES else b'{"ok": true}'
        with pytest.raises(ValueError):
            gate.validate(changed, spec, vm.TOOL_PIN)


def test_slots_shutdown_and_independent_recheck(tmp_path):
    spec, blobs = fixture()
    home = tmp_path.resolve() / "guest"
    home.mkdir(mode=0o700)
    listing = vm.run.sums({"trial": "1" * 64})
    (home / "staged.sha256").write_bytes(listing)
    raw = bytearray(vm.run.DISK_SIZE)
    raw[:10] = b"1234567890"
    lines = ['PRETTY_NAME="Ubuntu 24.04 LTS"', "Linux 6.8 aarch64", "trial: OK",
             "OFFLINE arm64 linux/arm64 v26.15.1 Python 3.12.3"]
    lines += [f"CHECK {stage} {code}" for stage, code in gate.OUTCOMES.items()]
    for i, name in enumerate(gate.SLOTS, 1):
        at = vm.run.SLOT * i
        raw[at:at + len(blobs[name])] = blobs[name]
        lines.append(f"{gate.digest(blobs[name])}  {name}")
    lines += ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine", "VZ OK", "STOP"]
    (home / "report.raw").write_bytes(raw)
    (home / "guest.log").write_text("\n".join(lines))
    result = gate.verify(home, spec, vm.TOOL_PIN, listing, publish=True)
    assert gate.verify(home, spec, vm.TOOL_PIN, listing) == result
    with pytest.raises(ValueError):
        gate.read_slots(raw, lines[:-1], listing)
    raw[vm.run.SLOT] = 0
    with pytest.raises(ValueError):
        gate.read_slots(raw, lines, listing)
    (home / "diagnosis.json").write_bytes(b"changed")
    with pytest.raises(ValueError):
        gate.verify(home, spec, vm.TOOL_PIN, listing)
    assert (home / "diagnosis.json").read_bytes() == b"changed"


def test_receipt_bound_trial_retains_old_pins_and_requires_cross_run_rejection():
    spec, blobs = fixture()
    suite = bound.suite()
    assert suite.PIN != gate.PIN and suite.SLOTS == gate.SLOTS + bound.EXTRA
    assert gate.digest((gate.HERE / "diagnose82_v2_guest.py").read_bytes()) == bound.GUEST
    assert len(dict(bound.historical(spec))) == 4
    # Keep the former station receipt valid while varying elapsed time only.
    old = json.loads(blobs["receipt.json"])
    old["elapsed_seconds"] += 0.1
    blobs.update(vm.field.outputs(old, spec, vm.TOOL_PIN))
    checked = gate.validate(blobs, spec, vm.TOOL_PIN)[0]
    rejected = dict(checked, code="receipt", stage="recheck", ok=False, verified=False,
                    restored=False, scores=[], previous_best=None)
    blobs["historical.json"] = blobs["verify.json"]
    blobs["substituted.json"] = gate.encode(rejected)
    pin = gate.digest(blobs["receipt.json"])
    for observed in (None, bound.OLDER, pin):
        doc = dict(checked, receipt_sha256=observed)
        for name in ("diagnosis.json", "diagnose.json", "recheck.json"):
            blobs[name] = gate.encode(doc)
        if observed == pin:
            assert suite.validate(blobs, spec, vm.TOOL_PIN)[0] == doc
        else:
            with pytest.raises(ValueError):
                suite.validate(blobs, spec, vm.TOOL_PIN)
    for claim in (dict(ok=True), dict(stage="media"), dict(code="server"), dict(verified=True)):
        blobs["substituted.json"] = gate.encode(dict(rejected, **claim))
        with pytest.raises(ValueError):
            suite.validate(blobs, spec, vm.TOOL_PIN)
