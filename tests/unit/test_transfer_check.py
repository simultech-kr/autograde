"""Exercise the Ubuntu transfer gates using only synthetic records and private test directories."""
from hashlib import sha256
import json
import os
import stat
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("pwd", reason="Ubuntu transfer checks require POSIX")

from scripts.portal_installer import transfer_check as check


UNIT = "autograde-portal@synthetic.service"
TOTALS = {"receipts": 40, "results": 39, "published": 36}
INACTIVE = "ActiveState=inactive\nMainPID=0\n"
DISABLED = INACTIVE + "LoadState=loaded\nUnitFileState=disabled\n"


@pytest.mark.parametrize("answer", [DISABLED, INACTIVE + "LoadState=not-found\n"])
def test_stopped_is_a_read_only_service_query(monkeypatch, answer):
    runner = Mock(return_value=SimpleNamespace(stdout=answer, returncode=0))
    monkeypatch.setattr(check.subprocess, "run", runner)
    check.stopped(UNIT)
    runner.assert_called_once()
    assert runner.call_args.args[0][:3] == ["/usr/bin/systemctl", "show", UNIT]
    assert runner.call_args.kwargs["timeout"] > 0


@pytest.mark.parametrize("answer", [
    DISABLED.replace("inactive", "active"), DISABLED.replace("disabled", "enabled"),
    DISABLED.replace("MainPID=0", "MainPID=25"), DISABLED.replace("MainPID=0\n", ""),
    DISABLED.replace("loaded", "not-found"), DISABLED.replace("loaded", "masked"),
    "ActiveState=active\n" + DISABLED, "malformed", "failed", "timeout", "missing",
])
def test_stopped_refuses_running_enabled_or_ambiguous_service(monkeypatch, answer):
    runner = Mock(return_value=SimpleNamespace(stdout=DISABLED if answer == "failed" else answer,
                                              returncode=int(answer == "failed")))
    if answer == "timeout":
        runner.side_effect = subprocess.TimeoutExpired("systemctl", 20)
    if answer == "missing":
        runner.side_effect = FileNotFoundError()
    monkeypatch.setattr(check.subprocess, "run", runner)
    with pytest.raises(check.base.Stop, match="^service$"):
        check.stopped(UNIT)


@pytest.fixture
def comparison():
    verified = dict(snapshot_id="synthetic", checks={})
    rows = {name: dict(backup=n, reference=n, missing=0, extra=0, changed=0) for name, n in TOTALS.items()}
    trial = dict(snapshot_id="synthetic", services_started=False, restored=False,
                 offline_checks_passed=True, access_review_required=False,
                 checks=dict(submission_history_compared=True, identity_history_compared=True,
                             closure_history_compared=True), submission_comparison=rows)
    return verified, trial


@pytest.mark.parametrize("source", ["configuration", "backup", "trial"])
def test_history_includes_rubrics_when_any_source_requires_it(comparison, source):
    verified, trial = comparison
    assert check.counts(verified, trial, False) == TOTALS
    if source != "configuration":
        (verified if source == "backup" else trial)["checks"]["rubric_present"] = True
    enabled = source == "configuration"
    with pytest.raises(check.base.Stop, match="^history$"):
        check.counts(verified, trial, enabled)
    trial["checks"]["rubric_history_compared"] = True
    assert check.counts(verified, trial, enabled) == TOTALS


@pytest.mark.parametrize("field, value", [
    ("snapshot_id", "other"), ("services_started", True), ("restored", True),
    ("offline_checks_passed", 1), ("access_review_required", True),
    ("submission_history_compared", False), ("identity_history_compared", False),
    ("closure_history_compared", False),
])
def test_history_requires_a_matching_offline_rehearsal(comparison, field, value):
    verified, trial = comparison
    (trial if field in trial else trial["checks"])[field] = value
    with pytest.raises(check.base.Stop, match="^history$"):
        check.counts(verified, trial, False)


@pytest.mark.parametrize("name", tuple(TOTALS))
@pytest.mark.parametrize("field, value", [
    ("missing", 1), ("extra", 1), ("changed", 1), ("missing", False), ("reference", 0), ("backup", -1),
])
def test_history_detects_loss_and_changes_even_with_equal_totals(comparison, name, field, value):
    verified, trial = comparison
    row = trial["submission_comparison"][name]
    row[field] = value
    if value == -1:
        row["reference"] = value
    with pytest.raises(check.base.Stop, match="^history$"):
        check.counts(verified, trial, False)


def record(phase):
    host = ("a" if phase == "source" else "b") * 64
    return dict(schema=1, phase=phase, machine=host, origin=host,
                installation=dict(release="6e6e9655ee88", edition="standard", cpu="amd64",
                                  configuration="c" * 64, rubrics=False),
                archive="d" * 64, source_check=("f" if phase == "restored" else "e") * 64,
                content="1" * 64, counts=TOTALS.copy(), production_approved=False)


@pytest.mark.parametrize("phase", ["target", "restored"])
@pytest.mark.parametrize("change", [
    "phase", "additional", "missing", "archive", "settings", "source_check", "content",
    "production", "count", "same_host", "different_host", "schema",
])
def test_link_rejects_out_of_order_moved_or_changed_evidence(phase, change):
    previous = record("source" if phase == "target" else "target")
    previous["origin"] = "a" * 64
    current = record(phase)
    if change == "phase":
        previous["phase"] = phase
    elif change == "additional":
        previous["account"] = "synthetic"
    elif change == "missing":
        del previous["content"]
    elif change == "settings":
        previous["installation"]["edition"] = "google"
    elif change == "source_check":
        previous["source_check"] = "invalid" if phase == "restored" else "9" * 64
    elif change == "production":
        previous["production_approved"] = True
    elif change == "count":
        previous["counts"]["published"] += 1
    elif change == "same_host":
        current["machine"] = previous["origin"]
    elif change == "different_host":
        previous["machine"] = "8" * 64
    elif change == "schema":
        previous["schema"] = True
    else:
        previous[change] = "0" * 64
    with pytest.raises(check.base.Stop, match="^(copy|machine|report)$"):
        check.link(phase, previous, current)


@pytest.fixture
def transfer(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "점검"
    root.mkdir(mode=0o700)
    monkeypatch.setattr(check.boot, "owner", lambda: ("synthetic", UNIT))

    def inspect(args, previous, unit):
        assert unit == UNIT
        current = record(args.phase)
        check.link(args.phase, previous, current)
        return current

    monkeypatch.setattr(check, "inspect", Mock(side_effect=inspect))

    def step(phase, prior=None):
        return SimpleNamespace(phase=phase, report=root / phase,
                               reference=root / "reference" if phase == "target" else None,
                               previous=root / prior["phase"] if prior else None,
                               previous_sha256=prior["report_sha256"] if prior else None)

    return step


def test_run_chains_three_private_records_preserving_source_inventory_after_session_revocation(transfer):
    prior = None
    for phase, next_step in (("source", "target"), ("target", "restore"), ("restored", "private_lesson")):
        args = transfer(phase, prior)
        result = check.run(args)
        raw = args.report.read_bytes()
        assert stat.S_IMODE(args.report.stat().st_mode) == 0o600
        assert result["ok"] and result["phase"] == phase and result["next"] == next_step
        assert result["report_sha256"] == sha256(raw).hexdigest() and result["counts"] == TOTALS
        assert result["running"] is False and result["production_approved"] is False
        assert not {"machine", "origin", "archive", "content", "source_check"}.intersection(result)
        saved = json.loads(raw)
        assert saved["origin"] == "a" * 64 and saved["source_check"] == "e" * 64
        assert saved["content"] == "1" * 64
        if prior:
            assert sha256(args.previous.read_bytes()).hexdigest() == prior["report_sha256"]
        prior = result


@pytest.mark.parametrize("change", [
    "digest", "altered", "missing_path", "missing_digest", "reference", "mode", "directory",
    "symlink", "hardlink", "existing", "same_file",
])
def test_previous_and_destination_are_checked_before_inspection(transfer, change):
    args = transfer("target", check.run(transfer("source")))
    previous = args.previous
    if change == "digest":
        args.previous_sha256 = "0" * 64
    elif change == "altered":
        previous.write_bytes(previous.read_bytes() + b" ")
    elif change == "missing_path":
        args.previous = None
    elif change == "missing_digest":
        args.previous_sha256 = None
    elif change == "reference":
        args.reference = None
    elif change == "mode":
        previous.chmod(0o644)
    elif change == "directory":
        previous.parent.chmod(0o755)
    elif change == "symlink":
        args.previous = previous.with_suffix(".alias")
        args.previous.symlink_to(previous)
    elif change == "hardlink":
        os.link(previous, previous.with_suffix(".alias"))
    elif change == "existing":
        args.report.write_bytes(b"preserve")
    elif change == "same_file":
        args.report = previous
    original = previous.read_bytes()
    check.inspect.reset_mock()
    with pytest.raises((check.base.Stop, OSError)):
        check.run(args)
    check.inspect.assert_not_called()
    assert previous.read_bytes() == original
    if change == "existing":
        assert args.report.read_bytes() == b"preserve"
    elif change != "same_file":
        assert not args.report.exists()


def test_exclusive_report_creation_protects_a_concurrent_writer(transfer):
    args = transfer("target", check.run(transfer("source")))
    original = args.previous.read_bytes()
    inspect = check.inspect.side_effect

    def concurrent_writer(args, previous, unit):
        current = inspect(args, previous, unit)
        args.report.write_bytes(b"another check completed")
        return current

    check.inspect.side_effect = concurrent_writer
    with pytest.raises((FileExistsError, check.base.Stop)):
        check.run(args)
    assert args.report.read_bytes() == b"another check completed"
    assert args.previous.read_bytes() == original


@pytest.mark.parametrize("phase", ["source", "restored"])
def test_cannot_reuse_a_source_record_to_skip_the_target_check(transfer, phase):
    prior = check.run(transfer("source"))
    args = transfer(phase, prior)
    args.report = args.report.with_suffix(".new")
    with pytest.raises(check.base.Stop, match="^report$"):
        check.run(args)
    assert not args.report.exists()
    assert sha256(args.previous.read_bytes()).hexdigest() == prior["report_sha256"]
