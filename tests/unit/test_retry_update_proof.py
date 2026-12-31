"""In-memory acceptance and rejection checks. Never produce or overwrite guest evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu rehearsal uses POSIX host tools", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
saved = sys.path[:]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/isolated/classroom_vm")]
try:
    import retry_update_proof as audit
finally:
    sys.path[:] = saved


def fixture(edition="standard"):
    path = ROOT / f"docs/testing/assets/seat119/upgrade-{edition}.json"
    report = json.loads(path.read_bytes())
    assert report["platform"] == "macos"
    report.update(platform="ubuntu", guest=dict(
        ubuntu="24.04", architecture="aarch64", python="3.12.3", node="v26.15.1",
        boot_id="ac350000-1234-4234-a345-012345678901", network_interfaces=["lo"],
        containers_remaining=0, instructor_status_denials=3, checker_sha256=audit.CHECKER))
    return report


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_requires_correct_edition_and_ubuntu_guest(edition):
    report = fixture(edition)
    original = deepcopy(report)
    audit.validate(report, edition)
    assert report == original
    for wrong in ("google" if edition == "standard" else "standard", None, "other", []):
        with pytest.raises(ValueError):
            audit.validate(report, wrong)
    mac = json.loads((ROOT / f"docs/testing/assets/seat119/upgrade-{edition}.json").read_bytes())
    previous = json.loads((ROOT / f"docs/testing/assets/seat115/{edition}.json").read_bytes())
    for data in (mac, previous["guest_result"], None, []):
        with pytest.raises(ValueError):
            audit.validate(data, edition)


def test_closed_schema_for_each_nested_object_and_list():
    report = fixture()
    canary = "do-not-log-sensitive-content"

    def reject():
        with pytest.raises(ValueError) as exc:
            audit.validate(report, "standard")
        assert canary not in str(exc.value)

    def visit(node):
        if isinstance(node, dict):
            node["unexpected_metadata"] = canary
            reject()
            del node["unexpected_metadata"]
            for key in list(node):
                value = node.pop(key)
                reject()
                node[key] = value
                visit(value)
        elif isinstance(node, list):
            node.append(canary)
            reject()
            node.pop()
            value = node.pop()
            reject()
            node.append(value)
            for item in node:
                visit(item)

    visit(report)
    audit.validate(report, "standard")


@pytest.mark.parametrize("path,bad", [
    (("operator_zip",), "google"), (("release_id",), "classroom-7ca1c1bff0fa3a87"),
    (("source_commit",), audit.COMMITS[2]), (("source_files",), 461),
    (("archive_sha256",), audit.INSTALLERS["standard", 2]),
    (("target_sha256",), audit.INSTALLERS["google", 2]), (("updater_sha256",), "0" * 64),
    (("wheel_sha256",), audit.UPDATED), (("target_wheel_sha256",), audit.ORIGINAL),
    (("image",), "unverified"), (("guest", "checker_sha256"), "0" * 64),
    (("guest", "architecture"), "amd64"), (("guest", "node"), "v26"),
    (("guest", "ubuntu"), "22.04"), (("guest", "python"), "3.12.00"),
    (("guest", "python"), "3.11.9"), (("guest", "network_interfaces"), ["lo", "eth0"]),
    (("guest", "boot_id"), "0" * 36), (("guest", "boot_id"), "00000000-0000-0000-0000-000000000000"),
    (("guest", "boot_id"), "AC350000-1234-4234-A345-012345678901"),
    (("guest", "containers_remaining"), False), (("guest", "instructor_status_denials"), 2),
    (("routes", 0, "internal", "web"), 1), (("routes", 2, "https", "student_portal"), False),
    (("login_successes", 1), 39), (("login_panel", 2), False),
    (("recovery", "snapshots"), False), (("recovery", "snapshots"), 1.0),
    (("recovery", "snapshots"), 0), (("recovery", "snapshots"), 122),
    (("recovery", "fault"), "different interruption"),
    (("recovery", "interrupted"), 39), (("recovery", "published"), 39),
    (("recovery", "receipt_checks"), 40.0), (("recovery", "rollback_audits"), 0),
    (("recovery", "stale_rejected"), 1), (("recovery", "duplicate_rejected"), False),
    (("upgrade", "status"), "rolled-back"), (("upgrade", "receipts"), 41),
    (("rollback", "configuration_and_databases_unchanged"), False), (("rollback", "backup_checks"), 1),
    (("final_backup_receipts",), 79), (("student_source_downloads",), 119),
    (("cross_student_denials",), 39), (("originals_matched",), False),
    (("production_approved",), True), (("scratch_removed",), False), (("passed",), False),
    (("temporary_file_bytes",), True), (("temporary_file_bytes",), 0), (("temporary_file_bytes",), 1 << 63),
])
def test_reject_stale_or_mistyped_evidence(path, bad):
    report = node = fixture()
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = bad
    with pytest.raises(ValueError):
        audit.validate(report, "standard")


def test_accept_poll_counts_at_both_ends_of_the_wait_window():
    report = fixture()
    for snapshots in (1, 121):
        report["recovery"]["snapshots"] = snapshots
        audit.validate(report, "standard")
