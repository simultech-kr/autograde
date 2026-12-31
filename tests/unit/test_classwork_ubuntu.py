"""Review the two completed ARM64 guests and the separately prepared AMD64 inputs."""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu verification requires POSIX file operations.", allow_module_level=True)


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/testing/assets/grade219"
PAIR = EVIDENCE / "pair"
saved = sys.path[:]
try:
    sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
    import check_classwork_ubuntu as host
    import check_classwork_x86 as x86
    import classwork_progress as progress
finally:
    sys.path[:] = saved
inputs = host.inputs


def record(edition):
    return json.loads((PAIR / edition / "summary.json").read_bytes())["receipt"]["guest_result"]


def test_offline_replay_cannot_create_a_new_vm_or_claim_a_real_world_trial(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Record verification must not start a VM or rebuild an installation.")

    monkeypatch.setattr(inputs, "manifest", forbidden)
    monkeypatch.setattr(inputs.base.vm, "boot", forbidden)
    pair = host.verify_records(PAIR)
    assert pair["passed"] and pair["disks_removed"]
    assert not pair["production_approved"] and not pair["media_checked"] and pair["live_installations"] == 0
    assert pair["release"] == inputs.kit.LABEL and pair["previous"] == "3d1ca87cd4ba"
    assert record("standard")["guest"]["boot_id"] != record("google")["guest"]["boot_id"]


@pytest.mark.parametrize("cpu", ["arm64", "amd64"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_interruptions_and_live_site_checks_are_inside_the_guest(edition, cpu):
    parts = inputs.payload(cpu, edition)
    driver = parts["seat_update_guest.py"].decode()
    lesson = parts["seat_lesson.py"].decode()
    for name in ("check_classwork_site.pyz", "classwork_release.py", "installed_gradebook.py"):
        assert parts[name]
    assert ('fast_update_trial' in parts) == (cpu == "arm64")
    assert (inputs.IMAGE in lesson) is (cpu == "arm64")
    assert (inputs.amd.IMAGE in lesson) is (cpu == "amd64")
    assert '"--profile", root / "deployment.json"' in driver
    assert 'action = "rollback" if rollback else "upgrade"' in driver
    assert driver.index("snapshot = interrupted_switch(") < driver.index("switch_program(instance, options, manifest")
    assert driver.index("lesson.exercise(app, args)") < driver.index('check_server("stopped_files", app')
    assert 'os._exit(86)' in driver and 'assert result.returncode == 86' in driver
    assert 'denied="report_history_mismatch"' in lesson and 'expected=(409,)' in lesson
    assert 'assert log["after_rollback"] == log["after_restore"]' in lesson
    assert 'record.read_bytes()' in driver and 'assert not os.path.lexists(journal)' in driver
    assert all(repr(command) in driver for command in inputs._commands().values())
    if cpu == "arm64":
        pins = host._record_pins(None, edition)
        assert pins["old.zip"] != pins["new.zip"] and pins["update.pyz"] == inputs.kit.PIN
        assert pins[inputs.site.COMMAND] == inputs.site.PIN
        assert all(pins[name] == sha256(body).hexdigest() for name, body in parts.items())


@pytest.mark.parametrize("field,value", [
    ("guest.architecture", "x86_64"), ("guest.network_interfaces", ["lo", "eth0"]),
    ("guest.containers_remaining", False), ("guest.node", "v24.18.0"), ("guest.ubuntu", "22.04"),
    ("guest.checker_sha256", "f" * 64), ("platform", "macos"), ("image", inputs.amd.IMAGE),
    ("guest.boot_id", "old"), ("modified", True), ("target_commit", inputs.COMMITS[1]),
    ("superseded_backup_rejected", False), ("stale_report_rejected", False),
    ("report_update.report_only_warning", False), ("report_update.submission_delta", 1),
    ("report_state.report_revisions", 2), ("report_state.receipts", 3),
    ("resubmissions.previous_best", [60, 100]), ("resubmissions.latest", [100, 60]),
    ("resubmissions.stale_archive_rejected", False), ("resubmissions.checked_exports", ["latest"]),
    ("after_rollback.personal_material_verified", False), ("after_restore.other_downloads_denied", False),
    ("after_restore.withdrawn_consent_preserved", False), ("after_restore.report_revisions", 2),
    ("switches.1.backup_checks", 1), ("switches.0.schema_verification.from_schema", 28),
    ("switches.1.schema_verification.data_changed", True), ("switches.2.installed_tree_matched", False),
    ("comparisons.4.offline_match", False), ("interruptions.0.same_runtime", False),
    ("interruptions.1.data_config_unchanged", False), ("interruptions.1.repeat_no_pending", False),
    ("interruptions.1.submission_receipts", 2), ("interruptions.1.report_revisions", 2),
    ("field_checks.wrong_edition.ok", True), ("field_checks.after_recovery.installation", "verified"),
    ("field_checks.upgraded.routes", "not_checked"), ("field_checks.stopped_files.routes", "passed"),
    ("field_checks.rollback_recovered.routes", "passed"), ("field_checks.rolled_back.installation", "verified"),
    ("field_checks.restored.https", ["web"]), ("routes.6.internal.api", False),
    ("diagnostics.1.elapsed_seconds", True), ("diagnostics.2.operation", "upgrade"),
    ("diagnostics.3.elapsed_seconds", -1), ("scratch_removed", False), ("production_approved", True)
])
def test_mismatched_records_do_not_prove_a_successful_class(field, value):
    row = cursor = record("google")
    *steps, key = field.split(".")
    for step in steps:
        cursor = cursor[int(step) if step.isdecimal() else step]
    assert json.dumps(cursor[key]) != json.dumps(value)
    cursor[key] = value
    with pytest.raises(ValueError):
        inputs.validate(row, "google")


@pytest.mark.parametrize("change", ["order", "missing", "unknown", "wrong", "repeat", "cpu", "short", "private"])
def test_diagnostic_and_restore_sequence(change):
    row = record("standard")
    if change == "order":
        row["diagnostics"].reverse()
    elif change == "missing":
        row["interruptions"].pop()
    elif change == "short":
        row["routes"].pop()
    elif change == "unknown":
        row["after_restore"]["extra"] = True
    elif change == "private":
        row["path"] = "path placeholder"
    with pytest.raises(ValueError):
        inputs.validate(row, "google" if change == "wrong" else "standard",
                        retry=change == "repeat", cpu="amd64" if change == "cpu" else "arm64")


def test_preflight_does_not_claim_an_amd64_installation():
    prep = json.loads((EVIDENCE / "amd64-preflight.json").read_bytes())
    assert prep["architecture"] == "x86_64" and prep["tcg_thread"] == "single"
    assert prep["previous"] == "3d1ca87cd4ba" and prep["release"] == inputs.kit.LABEL
    assert prep["builder_checked"] and not prep["installation_verified"] and not prep["guest_started"]
    assert not prep["production_approved"] and not prep["physical_server"]
    for edition in inputs.EDITIONS:
        ed = prep["editions"][edition]
        assert ed["previous_zip"] == inputs.INSTALLERS[edition, 1]
        assert ed["new_zip"] == inputs.INSTALLERS[edition, 2]
        assert ed["mac_reference_sha256"] == inputs.MAC[edition]


def test_cpu_specific_checker_rejects_the_other_edition_of_ubuntu():
    with pytest.raises(ValueError):
        x86.trial._validate(record("standard"), "standard")


def test_progress_recognizes_only_the_complete_admin_navigation_result():
    event = "HTTPS classroom · admin settings switched scoped Next.js results on, off and on with navigation verified"
    read = progress.previous.observations
    start = b"internal + HTTPS ready\n"
    assert read(start + event.encode() + b"\r\n", "standard")["phase"] == "관리자 설정 전환과 Next.js 결과 메뉴 확인"
    assert read(start + event.encode() + b" EXTRA\n", "google") == read(start, "google")
    assert read(start + event.encode(), "standard") == read(start, "standard")


def test_diagnostics_do_not_include_paths_or_response_text():
    lines = (b"preflight classroom-1234567812345678 linux/amd64\r\n"
             b"field verified rollback_recovered\nPRIVATE EXAMPLE /tmp/account\n"
             b"AG-ERROR ValueError PRIVATE EXAMPLE\nQA kernel summary "
             b'{"web_signal_11":2,"oom_kill":0,"private":"PRIVATE EXAMPLE"}\n')
    result = progress.previous.observations(lines, "standard")
    assert result["phase"] == "복귀 중단 후 보호판 복구 확인"
    assert result["kernel_counts"] == {"web_signal_11": 2, "oom_kill": 0}
    assert result["diagnostics"] == ["guest_error", "kernel.web_signal_11"]
    assert "PRIVATE" not in json.dumps(result) and "/tmp" not in json.dumps(result)


def test_a_leftover_folder_is_not_a_live_test_or_a_passing_record(tmp_path, monkeypatch):
    output = tmp_path.resolve() / "amd"
    monkeypatch.setattr(progress.control, "OUTPUT", output)
    assert progress.status(tmp_path)["editions"]["standard"]["state"] == "waiting"
    (output / "standard" / "work-0123456789abcdef").mkdir(parents=True)
    report = progress.status(tmp_path)
    assert report["editions"]["standard"]["state"] == "unconfirmed"
    assert report["editions"]["google"]["state"] == "waiting"
    assert report["previous"] == "3d1ca87cd4ba" and report["release"] == "7e38d1d20d87"
    assert report["both_verified"] is report["production_approved"] is False


@pytest.mark.parametrize("tags", [
    {"node": "v26.15.1"}, {"architecture": "aarch64"}, {"checker_sha256": inputs.CHECKER},
    {"network_interfaces": ["eth0", "lo"]}, {"containers_remaining": 1},
])
def test_amd64_emulator_must_match_its_own_boot_metadata(tags):
    # Feed a synthetic schema to the validator, not installation evidence.
    row = record("standard")
    row["image"] = inputs.amd.IMAGE
    row["guest"].update(node=inputs.amd.NODE, architecture="x86_64", checker_sha256=inputs.amd.CHECKER)
    for problem in row["diagnostics"]:
        problem["cpu"] = "amd64"
    x86.trial._validate(row, "standard")
    row["guest"].update(tags)
    with pytest.raises(ValueError):
        x86.trial._validate(row, "standard")


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_amd64_diagnostics_only_observe_the_existing_failure_branch(edition):
    raw = inputs.payload("amd64", edition)
    final = x86.trial._instrumented().payload("amd64", edition)
    name = "seat_update_guest.py"
    assert set(raw) == set(final) and {k for k in raw if raw[k] != final[k]} == {name}
    driver = final[name]
    assert driver.count(b'print("[deploy] observed", phase, flush=True)') == 1
    assert driver.index(b"[deploy] category") < driver.index(b"[deploy] observed")
    assert driver.index(b"[deploy] observed") < driver.index(b'if verb == "check" and proc.returncode == 2:')
    assert all(marker in driver for marker in (b"npm_ci", b"next_build", b"next_worker", b"next_pages"))
    for invalid in (raw[name].replace(b"if verb ==", b"if other =="), raw[name] + raw[name]):
        with pytest.raises(ValueError):
            x86.trial._observed_program(invalid)


def test_submission_stop_is_distinct_from_installation_failure():
    trace = b"preflight classroom-1234567812345678 linux/amd64\n" + progress._SUBMISSION_STOP
    row = progress.observations(trace.replace(b"\n", b"\r\n"), "standard")
    assert row["phase"] == "이전 판에서 제출 접수 후 채점 중단"
    assert row["diagnostics"] == ["guest_error", "submission.infra_failed"]
    assert "worker_interrupted" not in str(row) and "sandbox_execution_failed" not in str(row)


@pytest.mark.parametrize("change", [b"379", b"378 PRIVATE", b"377"])
def test_unrelated_demo_trace_does_not_identify_a_grading_stop(change):
    trace = progress._SUBMISSION_STOP.replace(b"378", change)
    row = progress.observations(trace, "google")
    assert row["diagnostics"] == ["guest_error"] and "PRIVATE" not in str(row)


def test_other_embedded_checker_cannot_reuse_a_historical_line_number(monkeypatch):
    monkeypatch.setattr(x86.trial.amd, "CHECKER", "b" * 64)
    assert "submission.infra_failed" not in progress.observations(progress._SUBMISSION_STOP, "standard")["diagnostics"]

