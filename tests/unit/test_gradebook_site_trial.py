"""Private, tiny file-only fixtures. No server, Docker, browser, or production data."""
from contextlib import nullcontext
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import signal
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Requires POSIX file descriptors", allow_module_level=True)

path = Path(__file__).resolve().parents[1] / "isolated/gradebook_site_trial.py"
spec = spec_from_file_location("gradebook_site_trial", path)
trial = module_from_spec(spec)
spec.loader.exec_module(trial)


@pytest.fixture
def args(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    monkeypatch.setattr(trial, "LAB_ROOT", root)
    probes = trial.stable_run.verified_builds
    monkeypatch.setattr(probes, "wait_idle", lambda p: None)
    monkeypatch.setattr(probes, "idle", lambda p: None)
    media = root / "media"
    offline = root / "offline"
    personal = root / "personal"
    personal.write_bytes(b"untouched")
    for name in ("wheels", "npm/_cacache"):
        (offline / name).mkdir(parents=True)
        (offline / name / "test").write_bytes(b"mirror")
    for pin in trial.release.COMMITS.values():
        candidate = media / ("Autograde-Portal-Review-" + pin[:12]) / "candidate"
        candidate.mkdir(parents=True)
        (candidate / "test").write_bytes(b"candidate")
    updater = media / "maintenance" / "test"
    updater.parent.mkdir()
    updater.write_bytes(b"tool")
    home = root / "aglab.ABCD1234"
    home.mkdir(mode=0o700)
    yield SimpleNamespace(output=home / "test", media=media, offline=offline, updater=updater, image="synthetic",
                          operator="standard")
    assert personal.read_bytes() == b"untouched"


def no_server():
    pytest.fail("Tried to acquire a live rehearsal port for a stored result")


def _passed(args, mode, row):
    fields = trial._inputs(args, mode)
    for key in ("trial", "trial_sha256"):
        del fields[key]
    row.update(fields, temporary_file_bytes=8)


def _complete(args, mode="install"):
    with trial.attempt(args, mode, nullcontext) as (work, row):
        assert work is not None
        (work / "dummy").write_bytes(b"one test")
        _passed(args, mode, row)
    assert not work.exists() and set(os.listdir(args.output)) == trial.COMPLETE
    return row


def _failed(args):
    with pytest.raises(KeyboardInterrupt):
        with trial.attempt(args, "install", nullcontext) as (work, _):
            (work / "dummy").write_bytes(b"preserve")
            (work / "link").symlink_to(args.media.parent / "personal")
            raise KeyboardInterrupt
    assert (work / "dummy").read_bytes() == b"preserve"
    assert len(list(args.output.glob("failed-*.json"))) >= 1
    return work


@pytest.mark.parametrize("mode", ["install", "update"])
def test_both_receipts_reused_without_ports_or_rewrite(args, mode):
    expected = _complete(args, mode)
    before = {p: p.stat() for p in args.output.iterdir()}
    with trial.attempt(args, mode, no_server) as (scratch, proof):
        assert scratch is None and proof == expected
    assert {p: p.stat() for p in args.output.iterdir()} == before
    assert len(proof["result_sha256"]) == len(proof["trial_sha256"]) == 64
    assert not any(str(args.output).encode() in name.read_bytes() for name in before)


@pytest.mark.parametrize("change", ["mode", "operator", "updater", "candidate", "wheels", "npm", "image",
                                    "summary", "both", "extra", "hardlink", "receipt-mode"])
def test_input_or_record_mismatch_is_not_a_success(args, change):
    _complete(args, "update")
    summary = args.output / "summary.json"
    if change == "operator":
        args.operator = "google"
    if change == "updater":
        args.updater.write_bytes(b"changed")
    if change == "candidate":
        next(args.media.glob("*/candidate/test")).write_bytes(b"changed")
    if change == "wheels":
        (args.offline / "wheels/test").write_bytes(b"changed")
    if change == "npm":
        (args.offline / "npm/_cacache/test").write_bytes(b"changed")
    if change == "image":
        args.image = "another-image"
    if change == "summary":
        summary.write_bytes(b"{}")
    if change == "both":
        for path in args.output.iterdir():
            row = json.loads(path.read_bytes())
            row["temporary_file_bytes"] += 1
            path.write_bytes(trial.stable_run._encoded(row))
    if change == "extra":
        (args.output / "course").write_bytes(b"preserve")
    if change == "hardlink":
        os.link(summary, args.output.parent / "alias")
    if change == "receipt-mode":
        summary.chmod(0o644)
    before = {p: p.read_bytes() for p in args.output.iterdir()}
    with pytest.raises(ValueError), trial.attempt(args, "install" if change == "mode" else "update", no_server):
        pytest.fail("Reused an invalid observation")
    assert before == {p: p.read_bytes() for p in args.output.iterdir()}


@pytest.mark.parametrize("change", ["owner-mode", "output-mode", "symlink", "unknown", "wrong-root", "overlap"])
def test_reject_unowned_or_ambiguous_work_tree(args, change):
    if change == "owner-mode":
        args.output.parent.chmod(0o750)
    if change == "output-mode":
        args.output.mkdir()
        args.output.chmod(0o755)
    if change == "symlink":
        args.output.symlink_to(args.offline, target_is_directory=True)
    if change == "unknown":
        args.output.mkdir(mode=0o700)
        (args.output / "preserve").write_bytes(b"mine")
    if change == "wrong-root":
        args.output = args.output.parent / "test2"
    if change == "overlap":
        args.offline = args.output.parent
    with pytest.raises(ValueError), trial.attempt(args, "install", nullcontext):
        pytest.fail("Unexpected attempt")
    if change == "unknown":
        assert (args.output / "preserve").read_bytes() == b"mine"


def test_successful_retry_removes_only_same_failed_attempt_after_durable_success(args):
    prior = _failed(args)
    with trial.attempt(args, "install", nullcontext) as (work, row):
        assert work != prior and prior.exists()
        _passed(args, "install", row)
    assert not prior.exists() and not work.exists()
    assert set(os.listdir(args.output)) == trial.COMPLETE


@pytest.mark.parametrize("change", ["different-edition", "failed-tree", "failed-marker", "second-failure"])
def test_unmatched_failure_cannot_be_retired(args, change):
    prior = _failed(args)
    if change == "different-edition":
        args.operator = "google"
    if change == "failed-tree":
        (prior / "new").write_bytes(b"course")
    if change == "failed-marker":
        next(args.output.glob("failed-*.json")).write_bytes(b"{}")
    if change == "second-failure":
        _failed(args)
    entries = set(os.listdir(args.output))
    with pytest.raises(ValueError), trial.attempt(args, "install", nullcontext):
        pytest.fail("Started despite incompatible recovery inputs")
    assert set(os.listdir(args.output)) == entries and (prior / "dummy").read_bytes() == b"preserve"


@pytest.mark.parametrize("busy", ["current", "prior"])
def test_busy_resume_does_not_start_a_second_server(args, monkeypatch, busy):
    prior = _failed(args) if busy == "prior" else None
    checks = trial.stable_run.verified_builds

    def wait(path):
        if prior is None or prior == path:
            raise checks.StillOpen("busy")

    monkeypatch.setattr(checks, "wait_idle", wait)
    with pytest.raises(ValueError):
        _complete(args)
    assert (args.output / "verified.json").exists()
    assert bool((args.output / "waiting.json").exists()) == (prior is None)
    monkeypatch.setattr(checks, "wait_idle", lambda p: None)
    with trial.attempt(args, "install", no_server) as (work, proof):
        assert work is None and proof["passed"]
    assert set(os.listdir(args.output)) == trial.COMPLETE


def test_termination_unwinds_rehearsal_and_records_failure_without_sending_real_signals(args, monkeypatch):
    handlers = {signal.SIGTERM: signal.SIG_DFL, signal.SIGHUP: signal.SIG_IGN}
    original = handlers.copy()
    monkeypatch.setattr(trial.signal, "getsignal", handlers.__getitem__)
    monkeypatch.setattr(trial.signal, "signal", handlers.__setitem__)
    closed = []
    with pytest.raises(KeyboardInterrupt):
        with trial.attempt(args, "install", nullcontext) as (scratch, _):
            try:
                handlers[signal.SIGTERM](signal.SIGTERM, None)
            finally:
                closed.append(True)
    assert closed and handlers == original and scratch.exists()
    assert list(args.output.glob("failed-*.json"))
