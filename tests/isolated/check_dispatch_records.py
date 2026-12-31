"""Reconcile receiver, school supplies and retained evidence without issuing another order."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from scripts.school_dispatch import package, receipt
from scripts.qa_files import _read, _cli_path
from check_opening_records import KEYS, ROUTES

PROOF = ROOT / "docs/testing/assets/grade203"
CPUS = {"macos-arm64": "arm64", "ubuntu-arm64": "aarch64", "ubuntu-amd64": "x86_64"}
DENIED = ["match", "match", "delivery", "target", "signature", "signature", "signature",
          "components", "grader", "grader", "school", "signature", "location"]


def read(label):
    return json.loads(_read(PROOF / (label + ".json"), 128 << 10))


def pin(path):
    return sha256(_read(path, 2 << 20)).hexdigest()


def course(media, receiver):
    verified, done = read("class-verified"), read("class-summary")
    assert done in (dict(verified, scratch_removed=True),
                    dict(verified, scratch_removed=False, retained_empty_directories=4))
    assert verified["trial_sha256"] == pin(HERE / "check_dispatch_class.py")
    assert verified["source_commit"].startswith(receiver["release"]) and verified["release"] == receiver["release"]
    assert verified["zip_sha256"] == receiver["zip_sha256"] and verified["tool_sha256"] == receiver["tool_sha256"]
    assert verified["platform"] == "macos" and verified["operator_zip"] == "standard"
    src = media / ("Autograde-Portal-Review-" + receipt.VERSION) / "candidate/portal/Autograde-Portal-standard.zip"
    assert sha256(_read(src, 16 << 20)).hexdigest() == verified["archive_sha256"]
    for name in ("passed synthetic real_portal real_local_grading setup_active setup_create setup_ready stopped "
                 "recipient_matched grader_reused offline_verified offline_installed repeated_install verified_backup "
                 "teacher_scoped privileged_status_denied mfa automatic_checks teacher_passed_notice offline_browser").split():
        assert verified[name] is True, name
    for name in ("external_provider", "production_approved", "manual_acceptance", "modified", "google_available"):
        assert verified[name] is False
    assert verified["verified_signatures"] == 3 and verified["signed_files"] == 11 and verified["prepared_files"] == 503
    assert verified["worker_count"] == 2 and verified["image"] == package.kit.school_grader.IMAGES["arm64"]
    assert verified["checks"] == {k: "ok" for k in KEYS} and verified["python_validation"] == [100, 0]
    assert verified["backup_receipts"] == 2 and (verified["latest"], verified["previous_best"]) == (60, 100)
    assert verified["report_progress"] == dict(enrolled=2, filters_checked=True, linked_scores=[100, 60],
                                                peer_isolated=True, saved=1, submitted=1, teacher_history=True, versions=3)
    routes = dict.fromkeys(ROUTES, True)
    assert verified["routes"] == [dict(internal=routes, https=routes)] * 2
    assert verified["inspection"]["after_class"] == dict(ok=True, target="macos-arm64", present=79,
                                                         routes="passed", portal="ok", internal=[], https=[])


def verify(media):
    if not __debug__:
        raise ValueError("검사 시 최적화 옵션을 해제하세요.")
    receiver = package.package(media, media / (package.kit.FOLDER + ".zip"), check=True)
    assert read("receiver") == receiver and receiver["verified"] and receiver["orders_created"] == 0
    assert not receiver["includes_order"] and not receiver["includes_grader"] and not receiver["includes_server"]
    assert not receiver["production_approved"] and not receiver["redistribution_approved"]
    docs = read("commands")
    assert docs["passed"] and docs["temporary_removed"] and docs["synthetic"] and docs["institution_orders"] == 0
    assert docs["overwrite_refused"] and docs["signature_required"] and not docs["production_approved"]
    assert docs["doc_sha256"] == pin(ROOT / "docs/operations/school-dispatch.md")
    assert docs["tool_sha256"] == receiver["tool_sha256"]
    pages = package.kit.proof("grade199/signed")["profiles"]
    profiles = set()
    for target, cpu in CPUS.items():
        data = read(target)
        assert data["release"] == receipt.VERSION and data["target"] == target and data["synthetic_signatures"]
        assert data["temporary_removed"] and data["institution_orders"] == 0 and data["production_approved"] is False
        assert data["ubuntu_container"] is target.startswith("ubuntu-") and set(data["profiles"]) == {"standard", "google"}
        for edition, row in data["profiles"].items():
            key = edition + "-" + target
            profiles.add(key)
            assert row["cpu"] == cpu and row["target"] == target and row["edition"] == edition
            assert not row["production_approved"] and not row["installed"] and not row["service_started"]
            assert row["signatures"] == 3 and row["guarded_files"] == 11 and row["refused"] == DENIED
            assert row["tool_sha256"] == receiver["tool_sha256"] and row["desk_hash"] == receiver["desk_sha256"]
            assert row["component_hash"] == pages[key]["html_sha256"]
            material = receiver["graders"][target.split("-")[1]]
            assert row["grader_hash"] == material[receipt.grader(target)]["sha256"]
            assert row["notices_hash"] == material[receipt.NOTICES]["sha256"]
            assert row["prepared_server_files"] == (503 if edition == "standard" else 504)
            assert row["prepared_files"] == row["prepared_server_files"] + 17
            assert row["grader_execution"] is (target == "macos-arm64")
            for flag in ("passed", "grader_verified", "kit_verified", "declined", "wrong_tool_refused", "unchanged"):
                assert row[flag] is True
            if target == "macos-arm64":
                browser = row["browser"]
                assert browser["passed"] and browser["layouts"] == 16 and browser["local_links"] == 6
                assert browser["offline"] and browser["client_storage_empty"] and not browser["external_requests"]
                assert not browser["browser_errors"] and not browser["commands_executed"]
                assert browser["screenshot_sha256"] == pin(PROOF / ("start-" + edition + ".png"))
    assert profiles == set(pages)
    course(media, receiver)
    for label, total in (("tests", 234), ("archive-tests", 6)):
        item = read(label)
        assert item["passed"] == total and not item["skipped"] and item["temporary_removed"]
        assert item["production_approved"] is False
        for key, value in item["tests"].items():
            assert Path(key).parent == Path("tests/unit") and Path(key).suffix == ".py" and pin(ROOT / key) == value
    return dict(verified=True, version=receipt.VERSION, profiles=len(profiles), recorded_tests=240, recorded_class=True,
                orders_created=0, production_approved=False, zip_sha256=receiver["zip_sha256"])


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.media), sort_keys=True))
