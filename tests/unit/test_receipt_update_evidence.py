"""A .62 update is not a fresh installation or an approval for external distribution."""
from hashlib import sha256
import json
import os
from pathlib import Path

import pytest

if os.name != "posix":
    pytest.skip("The release checker targets POSIX", allow_module_level=True)

from scripts.check_receipt_update import SERVER, WEB, current

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/testing/assets/receipt75"
FILES = {"regression.json", "guard.json", "rebuild.json", "media.json", "comparison.json", "board.json",
         "requests-375.png", "requests-1366.png", "web.json", "mac-google.json", "mac-standard.json"}


def record(name):
    r = json.loads((EVIDENCE / (name + ".json")).read_bytes())
    assert r["passed"] is True and r["production_approved"] is False
    if name != "web":
        assert r["scratch_removed"] is True and r["temporary_file_bytes"] > 0
    return r


def test_results_are_bounded_and_suites_do_not_overlap():
    assert {f.name for f in EVIDENCE.iterdir()} == FILES | {"SHA256SUMS"}
    sums = "".join(f"{sha256((EVIDENCE / name).read_bytes()).hexdigest()}  {name}\n" for name in sorted(FILES))
    assert (EVIDENCE / "SHA256SUMS").read_bytes() == sums.encode()
    baseline, guards, web = (record(n) for n in ("regression", "guard", "web"))
    assert set(guards["modules"]).isdisjoint(baseline["modules"])
    assert "start_update" in baseline["modules"] and "receipt_update" in guards["modules"]
    assert (baseline["tests"], guards["tests"]) == (542, 93)
    assert web["tests"] == web["pass"] == 573 and web["fail"] == web["skipped"] == web["cancelled"] == 0


@pytest.mark.parametrize("source", [True, False])
def test_server_archives_match_recorded_change_set(source):
    d = record("rebuild" if source else "media")
    assert d["release"] == current.VERSION and d["previous"] == current.previous.VERSION
    assert d["checkout_compared"] is d["from_source"] is source
    assert d["signed"] is d["redistribution_approved"] is False
    assert d["update_sha256"] == current.DELIVERIES[current.UPDATE] and d["update_bytes"] == 21083108
    changes = sorted({"src/" + name for name in SERVER} | WEB)
    assert d["changed_inputs"] == changes
    prior = json.loads((EVIDENCE.parent / "classroom74/drift.json").read_bytes())
    assert changes == prior["modules"]
    assert d["editions"].keys() == current.ARCHIVES.keys() == d["servers"].keys()
    for ed, stats in d["editions"].items():
        assert stats["checkout_inputs"] == (444 if source else None)
        assert stats["wheel_sources"] == 286 and stats["wheel_files_checked"] == 290
        assert stats["requirements_unchanged"] is True
        server = d["servers"][ed]
        assert server["modified"] and server["trial"] and not server["production_approved"]
        assert server["source_files"] == 447 and server["wheel_sha256"] == current.WHEEL
        assert server["archive_sha256"] == current.ARCHIVES[ed] and server["previous"] == current.previous.ARCHIVES[ed]
        versions = record("comparison")["details"][ed]
        assert versions["61"]["deps"] == versions["62"]["deps"] == server["requirements_sha256"]
        for num, spec in [(61, current.previous), (62, current)]:
            row = versions[str(num)]
            assert row["archive"] == spec.ARCHIVES[ed] and row["wheel"] == spec.WHEEL
            assert row["manifest"] == spec.MANIFESTS[ed] and row["exact"] == spec.ARCHIVE_MANIFESTS[ed]
            assert spec.RELEASES[row["release"]] == (ed, num)
            assert row["payload"] == spec.PAYLOADS[ed, num] and row["examples"] == spec.EXAMPLES[ed, num]


@pytest.mark.parametrize("ed", ["standard", "google"])
def test_response_loss_is_not_a_second_submission_and_survives_rollback(ed):
    evidence = record("mac-" + ed)
    assert evidence["release"] == current.VERSION
    r = evidence["result"]
    assert r["update_sha256"] == current.DELIVERIES[current.UPDATE]
    assert r["before"] == current.previous.ARCHIVES[ed] and r["after"] == current.ARCHIVES[ed]
    assert r["edition"] == ed and r["local_google_config_checked"] is (ed == "google")
    assert r["synthetic"] and r["docker"] and r["loopback"] and r["update_only"]
    assert r["production_approved"] is r["external_google_account_tested"] is False
    assert r["account_mfa"] == ["admin", "instructor"] and r["clean_stops"] == 4
    assert len(r["installed_starts"]) == len(r["routes"]) == 4
    for i, (start, paths) in enumerate(zip(r["installed_starts"], r["routes"], strict=True)):
        spec = current if i == 2 else current.previous
        assert start["release"] == spec.VERSION and start["wheel_sha256"] == spec.WHEEL
        assert start["installed_sources_matched"] and start["receipt_recovery_enabled"] is (i == 2)
        assert len(paths["internal"]) == len(paths["https"]) == 8
        assert all(paths["internal"].values()) and all(paths["https"].values())
    assert r["transition"] == current.TRANSITION and r["rollback"]["transition"] == current.REVERSE
    assert r["schema"] == dict(verified=True, data_changed=False, from_schema=28, to_schema=28)
    assert r["stale_account_backup_rejected"] and r["wrong_sha_rejected"] and r["idempotent_update"]
    event = r["web_receipt"]
    assert event["dropped_response"] == 202 and event["lookup_ms"] >= 2000
    assert event["source_posts"] == event["lookup_posts"] == 1
    assert event["same_receipt"] and event["ide_result_verified"] and event["local_storage_empty"]
    assert event["admin_receipts"] == [2, 3] and r["post_submission_backup_receipts"] == 3
    assert r["submission_diagnostics"]["empty_counters_hidden"] and event["admin_diagnostics_checked"]
    assert r["student_latest_and_previous_best"] == [[100, 60], [60, 100]]
    assert [event["current"], event["previous_best"]] == r["navigation"]["installed_menu"]["scores"] == [60, 100]
    assert r["ide_files_preserved"] == dict(versions=2, published_vsix=1, verified_after_both_switches=True)
    for reader, number, count in zip(r["restore_readers"], [61, 62, 62, 62, 61, 61], [2, 2, 2, 3, 3, 3], strict=True):
        assert reader["reader"] == f"R10.49.{number}" and reader["submission_receipts"] == count
        assert reader["checkpoint_history_compared"] and reader["extension_history_compared"]
        assert reader["learning_checkpoints"] == 2 and reader["ide_extensions_published"] == 1
    assert r["student_private_source_restored"] and r["private_material_and_history_verified"]
    rollback = r["rollback"]
    assert rollback["latest_score"] == 60 and rollback["previous_best"] == 100
    assert rollback["program_only"] and rollback["resubmission_preserved"] and rollback["new_backup_verified"]
    assert rollback["draft_materials_and_mfa_verified"] and rollback["latest_and_best_exports_verified"]
    assert rollback["configured_files_and_databases_equal"] and rollback["submission_sources_verified"] == 3


def test_counter_screens_use_packaged_wheel_and_synthetic_values():
    report = record("board")
    assert report["wheel_sha256"] == current.WHEEL and report["synthetic_counters"]
    assert report["views"] == len(report["themes"])*len(report["widths"]) == 14
    assert report["errors"] == report["external_requests"] == 0 and report["refreshed"] and report["empty_hidden"]
    assert set(report["images"]) == {"requests-375.png", "requests-1366.png"}
    for name, pin in report["images"].items():
        assert sha256((EVIDENCE / name).read_bytes()).hexdigest() == pin
