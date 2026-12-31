"""Verify the published Ubuntu station witnesses without access to the private VM images."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest


if os.name != "posix":
    pytest.skip("Private kits use POSIX regular-file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "docs/testing/assets/ubuntu-field72"
saved = sys.path[:]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    import account_x86 as tcg
    from scripts import build_station61 as build, station61 as field, station61_start
finally:
    sys.path[:] = saved


def record(relative):
    return json.loads(field.read(HOME / relative, field.REPORT_LIMIT), object_pairs_hook=field._unique)


def test_evidence_is_complete_and_bound_to_the_operator_guide():
    raw = field.read(HOME / "SHA256SUMS", 4096)
    entries = {str(f.relative_to(HOME)): sha256(field.read(f, field.REPORT_LIMIT)).hexdigest()
               for f in HOME.rglob("*") if f.is_file() and f.name not in {"SHA256SUMS", ".DS_Store"}}
    assert len(entries) == 23
    assert raw == "".join(f"{pin}  {name}\n" for name, pin in sorted(entries.items())).encode()
    issue = record("kit.json")
    assert issue["checked"] is True
    assert issue["signed"] is issue["production_approved"] is issue["redistribution_approved"] is False
    guide = station61_start.render(issue["kits"], build.release.DELIVERIES)
    assert issue["start_sha256"] == sha256(guide).hexdigest()
    assert issue["checksums_sha256"] == entries["kit.sha256"]
    hashes = {name: pin for pin, name in (s.split("  ") for s in (HOME / "kit.sha256").read_text().splitlines())}
    assert len(hashes) == 9 and hashes["START.html"] == issue["start_sha256"]
    for cpu in ("arm64", "amd64"):
        kit = issue["kits"][cpu]
        assert hashes[f"{cpu}/{kit['file']}"] == kit["sha256"]
        assert hashes[f"{cpu}/components.json"] == kit["components_sha256"]
        assert hashes[f"{cpu}/README.md"] == sha256((ROOT / "docs/operations/ubuntu-station-61.md").read_bytes()).hexdigest()
    assert record("unit.json")["passed"] is record("unit.json")["scratch_removed"] is True


@pytest.mark.parametrize("ed,students", [("standard", 20), ("google", 40)])
def test_ubuntu_reports_and_published_timings(ed, students):
    vm = record("arm64.json")
    arm = record("kit.json")["kits"]["arm64"]
    assert vm["passed"] is vm["scratch_removed"] is vm["arm64_vm"] is vm["offline"] is True
    assert vm["physical_seats"] is vm["native_hardware"] is vm["external_google_account_tested"] is False
    assert vm["program_sha256"] == arm["sha256"]
    kits = build.gate.base._compact(build.release)
    server = f"{build.SERVER}-{ed}-ubuntu-arm64.zip"
    spec = dict(release=build.VERSION, cpu="arm64", receipts={ed: build.expected(ed, "arm64")},
                servers={server: dict(edition=ed, sha256=build.release.DELIVERIES[server])},
                capacity=dict(wheel=build.release.WHEEL, setup=build.release.SETUP_PIN,
                              kits={ed: kits[f"Autograde-Compact-{ed}-ubuntu-arm64.zip"]}))
    assert field.recheck(HOME / ed, spec, arm["sha256"]) == ed
    assert field.recheck(HOME / (ed + "-load"), spec, arm["sha256"]) == ed
    load = record(f"{ed}-load/receipt.json")
    assert load["metrics"]["portal_results"] == 2 * students and load["metrics"]["previous_verified"] == students
    assert load["refresh"]["published_after_minute"] == 0
    article = (HOME.parents[1] / "ubuntu-station-61.md").read_text()
    for key in ("first", "final"):
        wave = load["waves"][key]
        timings = (load["metrics"][key + "_receipt_seconds"], wave["receipt_to_running_seconds"],
                   wave["running_to_graded_seconds"], wave["receipt_to_publication_seconds"],
                   load["metrics"][key + "_visible_seconds"])
        assert " | ".join(f"{item['p95']:.3f}" for item in timings) in article


@pytest.mark.parametrize("ed", ["standard", "google"])
def test_tcg_receipts_cannot_be_used_as_native_station_reports(ed):
    row = record(f"amd64/{ed}.json")
    proof = record("amd64/verified.json")
    assert proof["ok"] is proof["virtual_machine"] is proof["tcg"] is True
    assert proof["native_hardware"] is proof["browser_tested"] is proof["production_approved"] is False
    assert proof["inputs_sha256"] == tcg.FINAL_INPUTS["final"]
    assert proof["receipts"][ed + ".json"] == sha256((HOME / "amd64" / (ed + ".json")).read_bytes()).hexdigest()
    tcg.base._exact(row, tcg.expected(ed, "final", 61), ed)
    spec = dict(receipts={ed: build.expected(ed, "amd64")})
    with pytest.raises(field.Stop, match="receipt"):
        field.receipt(field.encode(row), spec, ed)
    # Only the emulator flag differs. Never convert an emulated result into field evidence.
    row.pop("tcg")
    row.pop("elapsed_seconds")
    assert field.digest(field.encode(row)) == spec["receipts"][ed]
