"""Bounds for rechecking the two login-update rehearsals without installing either version."""
import json
from hashlib import sha256
import sys

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX maintenance only", allow_module_level=True)

from scripts import check_login_update as audit


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_round_trip_requires_all_logins_scores_and_permissions(edition):
    raw = audit.checked(audit.RECORDS / (edition + ".json"), audit.CHECKS[edition])
    audit.proof(json.loads(raw), edition)
    for path, bad in [
        (("archive_sha256",), audit.release.INSTALLERS[edition, 2]),
        (("updater_sha256",), audit.prior.UPDATER),
        (("source_commit",), audit.release.COMMITS[2]),
        (("upgrade", "receipts"), 39), (("rollback", "receipts"), 79),
        (("rollback", "configuration_and_databases_unchanged"), False),
        (("up_to_date_verified",), False), (("stale_backup_rejected",), False),
        (("login_successes", 0), 39), (("login_successes", 2), 39), (("login_panel", 1), False),
        (("updated_counts", "succeeded"), 39), (("updated_counts", "auth_busy"), 1),
        (("routes", 1, "internal", "student_portal"), False), (("routes", 2, "https", "api"), False),
        (("instructor_exports",), ["latest"]), (("regressed",), 19), (("improved",), 21),
        (("student_source_downloads",), 119), (("cross_student_denials",), 39),
        (("final_backup_receipts",), 79), (("scratch_removed",), False), (("production_approved",), True),
    ]:
        record = obj = json.loads(raw)
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = bad
        with pytest.raises(ValueError):
            audit.proof(record, edition)


@pytest.mark.parametrize("key", ["original", "standard", "google"])
def test_pressure_requires_corresponding_wheel_and_reserved_slots_result(key, monkeypatch):
    raw = audit.checked(audit.PRESSURE / f"pressure-{key}.json", audit.PRESSURE_PINS[key])
    record = json.loads(raw)
    audit.pressure(key, record["wheel_sha256"])
    with pytest.raises(ValueError):
        audit.pressure(key, "0" * 64)
    record["measurements"]["failures_charged"] = 1
    monkeypatch.setattr(audit, "checked", lambda *a: json.dumps(record))
    with pytest.raises(ValueError):
        audit.pressure(key, record["wheel_sha256"])


def test_preceding_updater_and_trial_are_separate():
    assert sha256(audit.kit.package()).hexdigest() == audit.UPDATER
    assert sha256(audit.prior.package()).hexdigest() == audit.prior.UPDATER != audit.UPDATER
    for n in (1, 2):
        assert audit.directory(n) != audit.prior.directory(n)
    assert audit.directory(1) == audit.prior.directory(2)
    assert audit.INPUTS[1] == audit.prior.INPUTS[2] and audit.BUNDLES[1] == audit.prior.BUNDLES[2]


def test_unknown_or_linked_tool_is_refused_before_reading_source(tmp_path):
    root = tmp_path.resolve()
    folder = root / (audit.directory(2) + "-Update")
    folder.mkdir()
    tool = folder / audit.NAME
    tool.write_bytes(audit.prior.package())
    with pytest.raises(ValueError):
        audit.verify(root)
    original = root / "outside.pyz"
    original.write_bytes(audit.kit.package())
    tool.unlink()
    tool.symlink_to(original)
    with pytest.raises(ValueError):
        audit.verify(root)
    assert not (root / audit.directory(2)).exists()


def test_operator_guide_must_match_offline_kit_and_browser_evidence(tmp_path):
    base = tmp_path.resolve()
    folder = base / (audit.directory(2) + "-Update")
    audit.kit.build(folder)
    audit.check_kit(base)
    for name in ("START.html", "SHA256SUMS"):
        target = folder / name
        original = target.read_bytes()
        target.write_bytes(original + b"\n")
        with pytest.raises(ValueError):
            audit.check_kit(base)
        target.write_bytes(original)
