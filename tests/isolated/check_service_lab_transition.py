"""Cross-check field observations against both independent installations and the switch drill."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_attachment_update as switches
import check_service_lab_records as live
from scripts import build_service_lab as shipping
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read

EVIDENCE = ROOT / "docs/testing/assets/grade227"
PREFIX = ("archive_sha256 checker_sha256 final_state google_available image initial local_https maintenance "
          "maintenance_sha256 modified operator_zip passed platform production_approved release_id "
          "resubmissions source_commit source_files stopped synthetic target_commit target_sha256 "
          "updater_sha256 wheel_sha256 worker_count").split()
TRIAL = "2970124949078ef59b5fcbd0fe4b6b389880630b0f3888ffc9b35cad641f9b6e"


def read(name):
    return json.loads(_read(EVIDENCE / name, 64 << 10), object_pairs_hook=_unique)


def validate(row, ed, proof, bom):
    recorded = switches.read(ed + ".json")
    switches.validate(recorded, proof, ed)
    expected = {k: recorded[k] for k in PREFIX}
    assert type(row["bytes"]) is int and 0 < row["bytes"] < 1 << 34
    assert type(row["scratch_removed"]) is bool
    if not row["scratch_removed"]:
        expected["retained_empty_directories"] = 4
    expected.update(lab_sha256=shipping.PINS["Lab.pyz"], seat_sha256=shipping.PINS["Seat.pyz"],
                    installed_bom_sha256=bom, trial_sha256=TRIAL,
                    distinct_seat_runs=True, physical_seats=False, readiness_passed=7,
                    normalized_diagnostics_match=True, new_tool_rejected="release", previous_tool_rejected="release",
                    diagnostics=recorded["diagnostics"][:2], switches=recorded["switches"][:1],
                    routes=recorded["routes"][:2], preserved=recorded["report_update"]["preserved"],
                    comparisons=[recorded["comparisons"][i] for i in (0, 1, -1)],
                    scratch_removed=row["scratch_removed"], bytes=row["bytes"])
    switches.prior._exact(row, expected)


def verify(media):
    assert sha256(_read(HERE / "check_service_lab_upgrade.py", 64 << 10)).hexdigest() == TRIAL
    package = shipping.build(media, media / shipping.ZIP, check=True)
    switches.prior._exact(read("kit.json"), package)
    observed = live.verify(media)
    _, _, proof = switches.material(media)
    size = retained = 0
    for ed in ("standard", "google"):
        row = read("upgrade-" + ed + ".json")
        validate(row, ed, proof, observed["installed_boms"][ed])
        size += row["bytes"]
        retained += row.get("retained_empty_directories", 0)
    web = read("ui/summary.json")
    replay = read("replay/summary.json")
    assert web["profiles"] == 6 and web["layouts"] == 504 and web["browser_errors"] == web["external_requests"] == 0
    for ed in ("standard", "google"):
        flow = replay["flows"][ed]
        assert flow["readiness"] == 7 and flow["checks_per_seat"] == 8 and flow["final_saved"] is True
        assert flow["packages"] == live.checked(ed)["fixtures"]["report"]["present"]
    tests = read("regression.json")
    assert tests["tests"] == tests["current_tests"] + tests["archived_tests"] == 284
    assert tests["archived_tests"] == 10 and tests["passed"] and not tests["skipped"] and tests["scratch_removed"]
    replaced = read("replaced-tests.json")
    assert replaced["policy_rechecked_cases"] == tests["archived_tests"] and replaced["all_passed"]
    return dict(release=shipping.RELEASE, verified=True, lab_zip_sha256=package["zip_sha256"],
                fresh_installations=observed["installations"], upgraded_installations=2, mismatched_tools_refused=4,
                local_seat_runs=observed["local_seats_checked"]+4, physical_seats=False, external_provider=False,
                backup_comparisons=6, upgrade_temporary_bytes=size, source_tests=tests["tests"],
                removed_logical_bytes=size+observed["temporary_file_bytes"]+replaced["removed_bytes"],
                retained_empty_directories=retained+observed["retained_empty_directories"],
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("Use isolated Python 3.12 -ISB with assertions enabled")
    print(json.dumps(verify(args.media), sort_keys=True, indent=2))
