"""Replay the two saved guests, including both interruption and field checks, without a VM."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu classroom evidence uses POSIX file checks", allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
PAIR = ROOT / "docs/testing/assets/grade210/pair"
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_deadlines_ubuntu as host
finally:
    sys.path[:] = saved

inputs = host.inputs


def record(edition):
    return json.loads((PAIR / edition / "summary.json").read_bytes())["receipt"]["guest_result"]


def test_both_reports_verify_without_media_or_a_vm(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("record verification attempted to use real media or boot a guest")

    monkeypatch.setattr(inputs, "manifest", unexpected)
    monkeypatch.setattr(inputs.base.vm, "boot", unexpected)
    report = host.verify_records(PAIR)
    assert report["passed"] and report["disks_removed"] and not report["production_approved"]
    assert not report["media_checked"] and report["live_installations"] == 0
    assert report["previous"] == "3405e7cc80d5" and report["release"] == "3d1ca87cd4ba"
    assert set(report["receipts"]) == {"standard", "google"}
    assert record("standard")["guest"]["boot_id"] != record("google")["guest"]["boot_id"]


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_guest_uses_installed_profile_before_migration_then_rehearses_a_fresh_install(edition):
    parts = inputs.payload("arm64", edition)
    run = parts["seat_update_guest.py"].decode()
    assert '"--profile", root / "deployment.json"' in run and '"--profile", app.profile' not in run
    assert run.index("interrupted_switch(instance, options, lesson)") < run.index("return upgrade(instance, options)")
    assert run.index("lesson.exercise(app, args)") < run.index("lesson._lesson(fresh)")
    assert b"app.log[\"upgrade\"] = _upgrade(app, args)" in parts["seat_lesson.py"]
    pins = host._record_pins(None, edition)
    assert pins["old.zip"] != pins["new.zip"] and pins["update.pyz"] == inputs.kit.PIN
    assert pins[inputs.site.COMMAND] == inputs.site.PIN
    assert all(pins[name] == sha256(data).hexdigest() for name, data in parts.items())
    assert "rollback-plan" not in run
    assert set(inputs._commands()) == {"standard-live", "standard-local", "google-live", "google-local"}
    for command in inputs._commands().values():
        assert repr(command) in run


@pytest.mark.parametrize("field,value", [
    ("guest.network_interfaces", ["lo", "eth0"]), ("guest.containers_remaining", False),
    ("guest.architecture", "x86_64"), ("deadline_private_reason", False),
    ("deadline_receipts_checked", 2), ("deadline_grants", True), ("deadline_students_checked", 1),
    ("draft_preserved_and_published", False), ("previous_best", [60, 100]), ("latest", [100, 60]),
    ("restart_schema", 28), ("restart_preserved_migration", False), ("restore_rehearsed_after_restart", False),
    ("upgrade.rollback_supported", True), ("upgrade.stale_backup_rejected", False),
    ("upgrade.migration_rehearsal.data_changed", True), ("upgrade.unchanged_files_before_start", 43),
    ("interruption.submission_receipts", 4), ("interruption.data_config_unchanged", False),
    ("interruption.same_runtime", False), ("interruption.repeat_no_pending", False),
    ("field_checks.wrong_edition.ok", True), ("field_checks.after_recovery.installation", "verified"),
    ("field_checks.upgraded.routes", "not_checked"), ("field_checks.fresh.https", ["web"]),
    ("field_checks.stopped_files.routes", "passed"), ("fresh_install.source_files", 487),
    ("fresh_install.report_progress.linked_scores", [60, 60]), ("fresh_install.history_teacher_denied", False),
    ("production_approved", True), ("scratch_removed", False), ("previous_student_cookies_rejected", False),
])
def test_incomplete_or_mixed_evidence_rejected(field, value):
    row = cursor = record("google")
    *steps, key = field.split(".")
    for step in steps:
        cursor = cursor[step]
    assert json.dumps(cursor[key]) != json.dumps(value)
    cursor[key] = value
    with pytest.raises(ValueError):
        inputs.validate(row, "google")


@pytest.mark.parametrize("change", ["order", "elapsed", "missing", "unrelated", "wrong_edition", "retry"])
def test_rejects_altered_recovery_sequence_or_added_data(change):
    row = record("standard")
    errors = row["diagnostics"]
    assert [item["code"] for item in errors] == ["UPD-RECOVER", "UPD-BACKUP-STALE"]
    if change == "order":
        errors.reverse()
    elif change == "elapsed":
        errors[0]["elapsed_seconds"] = True
    elif change == "missing":
        errors.pop()
    elif change == "unrelated":
        row["notes"] = "not part of the schema"
    with pytest.raises(ValueError):
        inputs.validate(row, "google" if change == "wrong_edition" else "standard", retry=change == "retry")
