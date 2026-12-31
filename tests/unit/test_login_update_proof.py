"""Synthetic in-memory schema tests only. Never start or create guest evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu rehearsal uses the POSIX host tools", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
original = sys.path[:]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import login_update_proof as audit
finally:
    sys.path[:] = original


def fixture(edition="standard"):
    path = ROOT / f"docs/testing/assets/seat114/{edition}.json"
    data = json.loads(path.read_bytes())
    assert data["platform"] == "macos"
    data["platform"] = "ubuntu"
    data["guest"] = dict(ubuntu="24.04", architecture="aarch64", python="3.12.3", node="v26.15.1",
                         boot_id="ac350000-1234-4234-a345-012345678901", network_interfaces=["lo"],
                         containers_remaining=0, instructor_status_denials=3, checker_sha256=audit.CHECKER)
    data["overlap"] = dict(before=dict(pending=40, running=2), after=dict(pending=28, running=1),
                           retries=0, login_successes=40, operations_successes=80, p95_ms=232,
                           max_ms=260, results_verified=40)
    return data


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_requires_the_correct_pair_and_guest_for_each_edition(edition):
    report = fixture(edition)
    original = deepcopy(report)
    audit.validate(report, edition)
    assert original == report
    for wrong in ("google" if edition == "standard" else "standard", None, "other", []):
        with pytest.raises(ValueError):
            audit.validate(report, wrong)
    with pytest.raises(ValueError):
        audit.validate(json.loads((ROOT / f"docs/testing/assets/seat114/{edition}.json").read_bytes()), edition)


def test_every_field_required_no_additional_data_even_in_nested_routes():
    report = fixture()

    def reject():
        with pytest.raises(ValueError) as err:
            audit.validate(report, "standard")
        assert "dummy-sensitive-content" not in str(err.value)

    def visit(node):
        if type(node) is dict:
            node["unexpected_metadata"] = "dummy-sensitive-content"
            reject()
            del node["unexpected_metadata"]
            for key in list(node):
                value = node.pop(key)
                reject()
                node[key] = value
                visit(value)
        elif type(node) is list:
            node.append("dummy-sensitive-content")
            reject()
            node.pop()
            for value in node:
                visit(value)
    visit(report)
    audit.validate(report, "standard")


@pytest.mark.parametrize("path,bad", [
    (("archive_sha256",), "a" * 64), (("target_sha256",), "a" * 64),
    (("wheel_sha256",), "a" * 64), (("target_wheel_sha256",), "a" * 64),
    (("updater_sha256",), "a" * 64), (("guest", "checker_sha256"), "a" * 64),
    (("release_id",), "classroom-e7354edbdf4fe40f"), (("source_commit",), "a" * 40),
    (("image",), "unverified"), (("platform",), "macos"), (("guest", "ubuntu"), "22.04"),
    (("guest", "architecture"), "amd64"), (("guest", "network_interfaces"), ["lo", "enp1s0"]),
    (("guest", "boot_id"), "not-a-uuid"), (("guest", "boot_id"), "0" * 36),
    (("guest", "boot_id"), "00000000-0000-0000-0000-000000000000"),
    (("guest", "node"), "v26"), (("guest", "python"), "3.11.10"),
    (("guest", "containers_remaining"), False), (("guest", "instructor_status_denials"), 2),
    (("upgrade", "receipts"), 39), (("rollback", "receipts"), 79),
    (("upgrade", "configuration_and_databases_unchanged"), 1), (("rollback", "backup_checks"), 1),
    (("stale_backup_rejected",), False), (("up_to_date_verified",), False),
    (("login_panel", 1), 1), (("login_successes", 2), 39), (("updated_counts", "auth_busy"), False),
    (("routes", 1, "internal", "web"), False), (("routes", 2, "https", "api"), 1),
    (("originals_matched",), False), (("student_source_downloads",), 119),
    (("final_backup_receipts",), 79), (("cross_student_denials",), 0), (("regressed",), 19),
    (("production_approved",), True), (("scratch_removed",), False), (("temporary_file_bytes",), True),
    (("temporary_file_bytes",), 0), (("temporary_file_bytes",), 1 << 63),
    (("overlap", "before", "running"), 0), (("overlap", "after", "running"), True),
    (("overlap", "before", "pending"), 1), (("overlap", "before", "pending"), 2),
    (("overlap", "after", "pending"), 41),
    (("overlap", "after", "running"), 3), (("overlap", "retries"), 1),
    (("overlap", "login_successes"), 39), (("overlap", "operations_successes"), 79),
    (("overlap", "results_verified"), 39), (("overlap", "p95_ms"), 261),
    (("overlap", "max_ms"), 60_001), (("overlap", "p95_ms"), 232.0),
])
def test_reject_changed_or_wrongly_typed_values(path, bad):
    report = node = fixture()
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = bad
    with pytest.raises(ValueError):
        audit.validate(report, "standard")


def test_valid_if_queue_fully_drained_during_login_but_cannot_grow():
    report = fixture()
    window = report["overlap"]
    window.update(before=dict(running=1, pending=2), after=dict(running=0, pending=0))
    audit.validate(report, "standard")
    window["after"]["pending"] = 3
    with pytest.raises(ValueError):
        audit.validate(report, "standard")
