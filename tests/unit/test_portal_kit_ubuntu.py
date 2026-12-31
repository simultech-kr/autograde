"""Verify portable ARM64 evidence without starting a service or a virtual machine."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("POSIX packaging tests", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / "docs/testing/assets/grade197/pair"
before = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_history_ubuntu as earlier
    import check_portal_kit_ubuntu as kit
finally:
    sys.path[:] = before


def report(edition):
    return json.loads((PROOF / edition / "summary.json").read_bytes())["receipt"]["guest_result"]


def test_saved_offline_receipts_do_not_build_or_touch_the_earlier_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("No VM or installer is needed for a saved rehearsal")

    old = earlier.arm64()
    original = old.vm.manifest
    monkeypatch.setattr(kit.build_portal_offline, "build", forbidden)
    monkeypatch.setattr(kit.history.base.vm, "boot", forbidden)
    runner = kit.arm64(saved=True)
    result = runner.verify(None, PROOF)
    assert result["method"] == "offline-clean-install" and result["disks_removed"]
    assert result["production_approved"] is result["real_google_checked"] is False
    assert old.vm.manifest is original and old.vm is not runner.vm


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_new_installation_only(edition):
    pins = kit.pins(edition)
    assert "new.zip" in pins and not {"old.zip", "update.pyz"}.intersection(pins)
    guest = kit.payload(edition)["portal_kit_guest.py"]
    assert pins[kit.KIT].encode() in guest and sha256(guest).hexdigest() == pins["portal_kit_guest.py"]
    assert b'"/usr/bin/python3.12", "-ISB", PACKAGE' in guest
    assert b'check["grader_executed"]' not in guest and b'check["node_version"]' in guest
    assert b'lesson._lesson(app)' in guest
    value = report(edition)
    assert pins[kit.KIT] == value["offline"]["sha256"]
    kit.validate(value, edition)
    with pytest.raises(ValueError):
        kit.validate(value, "standard" if edition == "google" else "google")
    with pytest.raises(ValueError):
        kit.validate(value, edition, retry=True)


@pytest.mark.parametrize("path,wrong", [
    ("guest.boot_id", ""), ("guest.network_interfaces", ["lo", "eth0"]), ("guest.containers_remaining", 1),
    ("guest.python", "3.11.1"), ("guest.architecture", "x86_64"), ("guest.checker_sha256", "0" * 64),
    ("offline.statuses", ["verified", "checked", "installed"]), ("offline.cold_home", False),
    ("offline.changed_profile", True), ("offline.installed_stopped", False), ("offline.python", 12),
    ("offline.temporary_removed", False), ("offline.repeated_install_unchanged", False),
    ("offline.sha256", "a" * 64), ("bytes", True), ("history_teacher_denied", False),
    ("report_progress.peer_isolated", False), ("report_progress.linked_scores", [60, 100]),
    ("previous_best", 60), ("latest", 100), ("production_approved", True),
    ("routes.0.https.next", False), ("routes.0.internal.api", False), ("backup_receipts", 0),
    ("worker_card", "error"), ("stopped", False), ("scratch_removed", False), ("google_available", False),
])
def test_incomplete_lesson_is_rejected(path, wrong):
    record = report("google")
    cursor = record
    *steps, key = path.split(".")
    for step in steps:
        cursor = cursor[int(step)] if step.isdecimal() else cursor[step]
    assert cursor[key] != wrong
    cursor[key] = wrong
    with pytest.raises(ValueError):
        kit.validate(record, "google")
