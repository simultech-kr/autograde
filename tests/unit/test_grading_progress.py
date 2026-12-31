"""Synthetic trial folders only. No runtime, process inspection, installed media or live records."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

if os.name != "posix":
    pytest.skip("POSIX Ubuntu trial records", allow_module_level=True)

from test_grading_observer import guarded, manifests

saved = sys.path[:]
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
    import grading_progress as view
finally:
    sys.path[:] = saved

RETRY = "work-0123456789abcdef"
STOP = b"[grade-check] interrupted 1 sandbox_execution_failed 231\n"
HINT = b"[grade-check] receipt fixed_stdio_execution_failed tail\n"
ENGINE = b"[grade-check] engine 2 2 2 2 0 0 1 229\n"


@pytest.fixture
def room(guarded, monkeypatch):
    monkeypatch.setattr(view.history, "writing", lambda path: False)
    monkeypatch.setattr(view.control, "amd64", lambda media: guarded.host)
    monkeypatch.setattr(view.control, "execute", Mock())
    guarded.standard = view.control.OUTPUT / "standard"
    guarded.host.pair = guarded.host.run_one = Mock(side_effect=AssertionError("unexpected trial"))
    return guarded


def mark(room, path):
    guard = room.host.stable_run
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        marker = guard._failure(path.parent, fd, room.media, room.retry.return_value,
                                path.name, guard.qa_run._identity(path.stat()))
        guard.qa_run._record(fd, guard._marker(path.name), marker)
    finally:
        os.close(fd)


@pytest.fixture
def first(room, monkeypatch):
    stage = room.standard / view.control.ORIGINAL
    stage.mkdir(parents=True)
    data = b"PRIVATE FIRST\n" + view.baseline._SUBMISSION_STOP
    (stage / "guest.log").write_bytes(data)
    monkeypatch.setattr(view.control, "FIRST", view.control.digest(data))
    mark(room, stage)
    return room


def test_absent_trial_is_waiting_without_creating_files(room):
    report = view.status(room.media)
    assert not report["first_failure_retained"] and not report["both_verified"]
    assert all(row == {"state": "waiting"} for row in report["editions"].values())
    assert not view.control.OUTPUT.exists()


def test_original_interruption_alone_is_not_a_diagnosis(first):
    report = view.status(first.media)
    row = report["editions"]["standard"]
    assert row["state"] == "failed" and row["failures"] == 1 and "grading" not in row
    assert row["diagnostics"] == ["guest_error", "submission.infra_failed"]
    assert report["editions"]["google"] == {"state": "waiting"}
    assert report["first_failure_retained"] and not report["both_verified"]
    assert not report["production_approved"] and not report["physical_server"]


@pytest.mark.parametrize("live", [True, False])
def test_log_text_cannot_prove_liveness_or_a_verified_result(first, monkeypatch, live):
    stage = first.standard / RETRY
    stage.mkdir()
    lines = b"".join(f"[grade-check] published {n}\n".encode() for n in range(1, 5))
    (stage / "guest.log").write_bytes(lines + b"FINISHED\n[VM] complete\n")
    monkeypatch.setattr(view.history, "writing", lambda path: live)
    report = view.status(first.media)
    row = report["editions"]["standard"]
    assert row["state"] == ("writing" if live else "unconfirmed")
    assert row["grading"] == {"published": 4} and row["failures"] == 1
    assert not report["both_verified"]
    view.control.execute.assert_not_called()


def test_second_failure_has_separate_aggregate_evidence_and_preserves_both_records(first, capsys):
    stage = first.standard / RETRY
    stage.mkdir()
    raw = (STOP + HINT + ENGINE + b"AG-ERROR PRIVATE /tmp/example\n").replace(b"\n", b"\r\n")
    (stage / "guest.log").write_bytes(raw)
    mark(first, stage)
    os.utime(first.standard / first.host.stable_run._marker(RETRY), (1, 1))
    before = {p: p.read_bytes() for p in first.standard.rglob("*") if p.is_file()}
    report = view.status(first.media)
    row = report["editions"]["standard"]
    assert row["state"] == "failed" and row["failures"] == 2
    assert row["earlier"][0]["diagnostics"] == ["guest_error", "submission.infra_failed"]
    assert row["grading"] == dict(published=0, interrupted=1, code="sandbox_execution_failed", elapsed_ms=231,
                                  receipt="fixed_stdio_execution_failed", log="tail",
                                  engine=dict(create=2, start=2, die=2, destroy=2, kill=0, oom=0,
                                              nonzero=1, last_die_ms=229))
    view.describe(report)
    output = capsys.readouterr().out + json.dumps(report)
    assert "두 차례 실패" in output and all(text not in output for text in (
        "PRIVATE", "example", RETRY, view.control.ORIGINAL, "guest.log", str(first.standard)))
    assert before == {p: p.read_bytes() for p in first.standard.rglob("*") if p.is_file()}
    first.host.run_one.assert_not_called()


@pytest.mark.parametrize("phase,log", [("unknown", "unavailable"), ("error_busy", "unavailable"),
                                        ("unavailable", "unavailable"), ("budget_exhausted", "not_needed")])
def test_allowlisted_partial_receipt_does_not_infer_engine_results(phase, log):
    result = view.observations(STOP + f"[grade-check] receipt {phase} {log}\n".encode() + ENGINE[:-1], "standard")
    assert result["grading"]["receipt"] == phase and "engine" not in result["grading"]


def test_worker_interruption_after_one_publication():
    result = view.observations(b"[grade-check] published 1\n[grade-check] interrupted 2 worker_interrupted 0\n"
                               b"[grade-check] receipt worker_interrupted not_needed\n"
                               b"[grade-check] engine unavailable\n", "standard")
    assert result["grading"] == dict(published=1, interrupted=2, code="worker_interrupted", elapsed_ms=0,
                                     receipt="worker_interrupted", log="not_needed", engine=None)


@pytest.mark.parametrize("data", [
    b"[grade-check] published 2\n", b"[grade-check] published 1\n" + STOP, STOP + STOP, ENGINE,
    STOP.replace(b"231", b"10000000"), STOP.replace(b"sandbox_execution_failed", b"PRIVATE"),
    STOP + HINT.replace(b"tail", b"unavailable"), STOP.replace(b"sandbox_execution_failed", b"worker_interrupted") + HINT,
    STOP + HINT + ENGINE.replace(b"229", b"232"), STOP + HINT + ENGINE.replace(b"2 2", b"17 2"),
    STOP + HINT + ENGINE.replace(b"1 229", b"3 229"), STOP + HINT + ENGINE[:-1] + b" PRIVATE\n",
])
def test_invalid_markers_cannot_supply_a_partial_diagnosis(data):
    row = view.observations(data, "standard")
    assert "grading" not in row and row["diagnostics"] == ["grading.invalid"] and "PRIVATE" not in str(row)


@pytest.mark.parametrize("change", ["inputs", "first", "second", "third", "symlink"])
def test_reject_unbound_or_ambiguous_files(first, monkeypatch, change):
    stage = first.standard / RETRY
    stage.mkdir()
    log = stage / "guest.log"
    log.write_bytes(STOP)
    if change == "inputs":
        monkeypatch.setattr(view.control, "OBSERVED", {"standard": "f" * 64})
    elif change == "first":
        (first.standard / view.control.ORIGINAL / "guest.log").write_bytes(b"altered")
    elif change == "second":
        mark(first, stage)
        log.write_bytes(b"altered")
    elif change == "third":
        (first.standard / ("work-" + "f" * 16)).mkdir()
    elif change == "symlink":
        log.unlink()
        log.symlink_to(first.standard / view.control.ORIGINAL / "guest.log")
    with pytest.raises(ValueError):
        view.status(first.media)
    first.host.run_one.assert_not_called()


def test_success_requires_ordered_verification_and_keeps_original(first):
    for edition in ("standard", "google"):
        folder = view.control.OUTPUT / edition
        folder.mkdir(exist_ok=True)
        for name in first.host.COMPLETE:
            (folder / name).touch()
    report = view.status(first.media)
    assert report["both_verified"] and report["first_failure_retained"]
    assert all(row["state"] == "record" for row in report["editions"].values())
    assert [item.args[1] for item in first.read.call_args_list] == ["standard", "google"]
    view.control.execute.assert_called_once_with(first.media, "verify")
    assert first.host.preserved <= set(os.listdir(first.standard))
    first.host.run_one.assert_not_called()
