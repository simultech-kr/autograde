"""Compare retained supplier, school and browser results without creating a new order."""
import argparse
import json
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit("Use Python without -O.")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.service_school import distribution as kit
from scripts.qa_files import _read
from scripts.maintenance import class_check_copies

EVIDENCE = ROOT / "docs/testing/assets/grade229"


def record(name):
    data = json.loads(_read(EVIDENCE / (name + ".json"), 128 << 10), object_pairs_hook=kit.order.trust._unique)
    for field in ("production_approved", "redistribution_approved", "installed", "service_started",
                  "server_installed", "grader_launched"):
        assert data.get(field, False) is False, (name, field)
    if "release" in data:
        assert data["release"] == kit.VERSION, name
    return data


def retired_copies():
    checks = class_check_copies.CHECKS
    tests = record("cleanup/tests")
    assert tests["passed"] and tests["scratch_removed"] and tests["skipped"] == 0
    for filename, state in (("dry-run", "eligible"), ("removed", "removed"), ("retired", "retired")):
        data = _read(EVIDENCE / f"cleanup/{filename}.jsonl", 64 << 10)
        rows = [json.loads(line, object_pairs_hook=kit.order.trust._unique) for line in data.splitlines()]
        assert len(rows) == len(checks) == len({r["case"] for r in rows}) == 53
        for row in rows:
            key = row["case"]
            match = checks[key]
            assert row == dict(case=key, status=state, copy=match["target"], bytes=match["size"],
                               source=match["source"], manifest_sha256=match["manifest_pin"],
                               receipt=f".check-copy-{key}.json", sha256=match["digest"])
    return dict(retired_bytes=sum(r["size"] for r in checks.values()), retired_files=len(checks),
                cleanup_tests=tests["tests"])


def verify(media):
    index = record("school")
    assert kit.digest(_read(kit.INDEX, 32 << 10)) == kit.INDEX_SHA
    built = record("build")
    checked = kit.build(media, media / kit.ZIP, check=True)
    assert checked == record("verify") == dict(built, reviewed_sources=False)
    assert built["reviewed_sources"] and checked["orders_created"] == 0
    assert not index["includes_ledger"] and not index["includes_order"]
    profile = index["profile"]
    desk = record("opening/kit")
    assert desk["entries"] == profile["entries"] and desk["orders_created"] == 0
    assert profile["school"] == {"sha256": desk["zip_sha256"], "size": desk["zip_bytes"]}
    guide, intake, ledger = (record(k) for k in ("opening/ui", "welcome", "registry/screen"))
    assert guide["guide_sha256"] == desk["entries"]["START.html"] and guide["zip_sha256"] == kit.school.ARCHIVE
    assert guide["keyboard_switch"] and guide["print_selected_host_only"] and intake["keyboard_toggles"] == 4
    assert intake["tool_sha256"] == kit.PIN and intake["browser_errors"] == 0
    assert ledger["releases"] == ["3405e7cc80d5", kit.PREVIOUS, kit.VERSION]
    assert ledger["institution_orders"] == 0 and ledger["linked_versions"] == 3 and ledger["combined_filters"]
    assert ledger["screenshot_sha256"] == kit.digest(_read(EVIDENCE / "registry/report.png", 4 << 20))
    components = record("components/review")
    browser = components["browser"]
    assert components["installations"] == components["orders_created"] == 0
    assert components["mac_installed_digest_matches"] == {"standard": True, "google": True}
    assert record("components/pages") == profile["pages"]
    assert {name: file["sha256"] for name, file in profile["pages"].items()} == browser["page_sha256"]
    assert browser["profiles"] == len(profile["pages"]) == 6
    assert browser["rejections"] == browser["recoveries"] == 96 and browser["stale_reads"] == 12
    for screen in (guide, intake, ledger, browser):
        assert screen["passed"] and screen["external_requests"] == 0 and screen["chrome"] == intake["chrome"]
    trial, regression = record("trial"), record("regression")
    assert trial["passed"] and trial["synthetic"] and trial["temporary_removed"]
    assert trial["tool_sha256"] == kit.PIN and trial["zip_sha256"] == checked["zip_sha256"]
    assert trial["replaced_refused"] and trial["cancelled_refused"] and trial["old_response_not_confirmed"]
    assert trial["backup_compared"] and trial["active_receipts_preserved"]
    for edition, event in (("standard", "replace"), ("google", "cancel")):
        assert trial["histories"][edition] == ["draft", "activate", "release", event]
        result = trial["mac"][edition]
        assert result["grader"] == profile["images"]["arm64"] and result["kit_verified"]
        assert result["verified_signatures"] == 4 and result["files"] == 11
        assert result["prepared"] == (508 if edition == "google" else 507)
        assert all(result[k] for k in ("response_time_visible", "check_only", "existing_unchanged",
                   "partial_refused", "wrong_institution_refused", "unsigned_activation_refused"))
    assert len(trial["pages"]) == 2
    for page in trial["pages"]:
        assert page["requests"] == 0 and len(set(page["links"])) == 8
        assert {"../status.json", "receipt.json", "school/START.html#setup", "school/START.html#admin"} <= set(page["links"])
    assert regression["passed"] and regression["skipped"] == 0 and regression["scratch_removed"]
    assert {"service_school", "service_registry", "service_components", "service_opening"} <= set(regression["modules"])
    return dict(release=kit.VERSION, zip_sha256=trial["zip_sha256"], production_approved=False,
                redistribution_approved=False, institution_orders=0, offline_receipts_on_mac=2,
                receipt_signatures_each=4, support_profiles=browser["profiles"], grader_inputs=sorted(profile["graders"]),
                server_installed=False, ubuntu_receipts=0, synthetic_ledger_orders=ledger["synthetic_orders"],
                local_layouts=sum(r["layouts"] for r in (guide, intake, ledger, browser, *trial["pages"])),
                tests=regression["tests"], trial_temporary_bytes_removed=trial["scratch_bytes"],
                verified=True, **retired_copies())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.media), indent=2, sort_keys=True))
