"""Reconcile all six guided intake records with the shipping archive. No test order or host launch."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts.school_intake import package
from scripts.school_grader import PINS
from scripts.qa_files import _cli_path, _read

PROOF = ROOT / "docs/testing/assets/grade205"
CPUS = {"ubuntu-amd64": "x86_64", "ubuntu-arm64": "aarch64", "macos-arm64": "arm64"}
SIZES = {"standard": 503, "google": 504}


def read(name):
    return json.loads(_read(PROOF / (name + ".json"), 64 << 10))


def pin(path):
    return sha256(_read(path, 1 << 20)).hexdigest()


def reconcile(proof):
    assert proof["ok"] and not proof["includes_order"] and not proof["includes_ledger"]
    assert all(proof[k] is False for k in package.bundle.kit.receipt.FLAGS)
    guide = read("guide")
    assert guide["widths"] == [320, 390, 768, 1280] and guide["themes"] == ["light", "dark"]
    assert guide["passed"] and guide["layouts"] == 16 and guide["offline"] and guide["client_storage_empty"]
    assert guide["keyboard_toggles"] == 4 and guide["commands_checked"] == 5
    assert guide["browser_errors"] == guide["external_requests"] == guide["commands_executed"] == 0
    assert guide["screenshot_sha256"] == pin(PROOF / "guide.png") and not guide["production_approved"]
    assert all(guide[key] == proof[key] for key in ("guide_sha256", "zip_sha256", "tool_sha256"))
    tests = read("tests")
    assert tests["passed"] == 193 and tests["skipped"] == 0 and tests["temporary_removed"]
    assert set(tests["tests"]) == {"tests/unit/test_school_" + name + ".py" for name in (
        "intake_desk", "intake_package", "ledger_store", "ledger_cli", "ledger_status", "ledger_gate",
        "dispatch", "receiver_archive")}
    for path, expected in tests["tests"].items():
        assert pin(ROOT / path) == expected
    results = []
    for target, cpu in CPUS.items():
        matrix = read(target)
        assert all(matrix[k] is False for k in package.bundle.kit.receipt.FLAGS)
        assert matrix["release"] == package.RELEASE and matrix["target"] == target and matrix["archive"] == proof
        assert matrix["guest_sha256"] == pin(HERE / "ledger_intake_guest.py")
        assert matrix["offline_ubuntu_container"] == target.startswith("ubuntu-")
        assert matrix["temporary_removed"] and matrix["synthetic_only"] and matrix["institution_orders"] == 0
        assert matrix["profiles"].keys() == SIZES.keys()
        for edition, count in SIZES.items():
            row = matrix["profiles"][edition]
            assert row["edition"] == edition and row["target"] == target and row["cpu"] == cpu
            assert row["python"].startswith("3.12.") and row["grader_hash"] == PINS[target.split("-")[1]]
            assert row["prepared_files"] == count + 17 and row["prepared_server_files"] == count
            assert row["signatures"] == 4 and row["verified_files"] == 11
            assert row["requests"] == 3 and row["cli_runs"] == 14 and row["stale_replies_refused"] == 2
            assert all(row["digest_" + k] == proof[k + "_sha256"] for k in ("tool", "guide", "zip"))
            assert all(row[k] is True for k in ("passed", "waiting_resume", "unchanged", "cancelled_blocked",
                      "replaced_blocked", "overwrite_refused", "partial_refused", "offline_verified", "grader_verified"))
            assert all(row[k] is False for k in ("installed", "service_started", "production_approved"))
            results.append(row)
    return dict(ok=True, prior_tests=tests["passed"], prior_profiles=len(results), layouts=guide["layouts"],
                prior_school_runs=sum(r["cli_runs"] for r in results), zip_sha256=proof["zip_sha256"],
                orders_created=0, production_approved=False)


def check(media):
    package.bundle.kit.offline.intake.environment()
    return reconcile(package.build(media, media / package.ZIP, check=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    print(json.dumps(check(parser.parse_args().media), sort_keys=True))
