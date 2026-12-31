"""Exercise cleanup in a private synthetic tree, without probing the host."""
import json
import os

import pytest

from scripts.maintenance import deferred_cleanup, stable_run, verified_builds

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX private scratch")
KEY = "a" * 64
PASS = {"synthetic": True, "passed": True, "production_approved": False}


@pytest.fixture
def trial(tmp_path, monkeypatch):
    output, media = tmp_path.resolve() / "check", tmp_path.resolve() / "original"
    media.mkdir()
    (media / "source").write_bytes(b"original")
    for step in ("wait_idle", "idle"):
        monkeypatch.setattr(verified_builds, step, lambda _: None)
    yield output, media
    assert (media / "source").read_bytes() == b"original"


def held(_):
    raise verified_builds.StillOpen("busy")


@pytest.fixture
def waiting(trial, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(verified_builds, "idle", held)
        with pytest.raises(verified_builds.StillOpen), stable_run.attempt(*trial, retry_key=KEY) as (work, proof):
            (work / "scratch").write_bytes(b"temporary")
            proof.update(PASS)
    return work


def test_fresh_check_is_not_repeated_when_it_produces_a_waiting_ticket(trial, monkeypatch):
    output, _ = trial
    calls = []

    def probe(path):
        calls.append(path)
        if not (output / "waiting.json").exists():
            held(path)

    monkeypatch.setattr(verified_builds, "wait_idle", probe)
    with deferred_cleanup.attempt(*trial, retry_key=KEY) as (work, proof):
        proof.update(PASS)
    assert calls == [work] * (stable_run._IDLE_ATTEMPTS + 1)
    assert not work.exists() and set(os.listdir(output)) == {"summary.json", "verified.json"}
    assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)
    # Completed receipts never authorize creating a new workspace.
    with pytest.raises(ValueError), deferred_cleanup.attempt(*trial, retry_key=KEY):
        pytest.fail("repeated completed check")


@pytest.mark.parametrize("busy", [0, 1, 2, 3])
def test_bounded_reentry_rechecks_both_probes_and_preserves_proof(trial, waiting, monkeypatch, busy):
    output, _ = trial
    original = (output / "verified.json").read_bytes()
    calls = []

    def second(path):
        calls.append("idle")
        if calls.count("idle") <= busy:
            held(path)

    monkeypatch.setattr(verified_builds, "wait_idle", lambda _: calls.append("wait"))
    monkeypatch.setattr(verified_builds, "idle", second)
    if busy == 3:
        with pytest.raises(verified_builds.StillOpen), deferred_cleanup.attempt(*trial, retry_key=KEY):
            pytest.fail("still held")
        assert waiting.is_dir() and (output / "waiting.json").exists()
    else:
        with deferred_cleanup.attempt(*trial, retry_key=KEY) as (work, result):
            assert work is None and result == PASS
        assert not waiting.exists() and not (output / "waiting.json").exists()
    assert calls == ["wait", "idle"] * min(3, busy + 1)
    assert (output / "verified.json").read_bytes() == original


@pytest.mark.parametrize("change", ["waiting.json", "verified.json", "scratch", "error"])
def test_no_new_baseline_or_retry_on_other_errors(trial, waiting, monkeypatch, change):
    output, _ = trial
    calls = []

    def intervene(path):
        calls.append(path)
        if change == "error":
            raise OSError("open file check unavailable")
        original = (waiting if change == "scratch" else output) / change
        replacement = original.with_suffix(".new")
        replacement.write_bytes(original.read_bytes())
        replacement.replace(original)
        held(path)

    monkeypatch.setattr(verified_builds, "wait_idle", intervene)
    with pytest.raises(OSError if change == "error" else ValueError), deferred_cleanup.attempt(*trial, retry_key=KEY):
        pytest.fail("changed receipt or failed probe")
    assert calls == [waiting] and (waiting / "scratch").read_bytes() == b"temporary"
    assert not (output / "summary.json").exists()


@pytest.mark.parametrize("key", [None, "b" * 64])
def test_pending_cleanup_requires_the_original_key(trial, waiting, monkeypatch, key):
    monkeypatch.setattr(verified_builds, "wait_idle", lambda _: pytest.fail("mismatched key"))
    with pytest.raises(ValueError), deferred_cleanup.attempt(*trial, retry_key=key):
        pytest.fail("mismatched key")
    assert waiting.is_dir() and (trial[0] / "waiting.json").exists()


def test_body_errors_and_pending_prior_copies_are_never_retried(trial, monkeypatch):
    output, _ = trial
    error = verified_builds.StillOpen("validation failed")
    with pytest.raises(verified_builds.StillOpen) as caught, deferred_cleanup.attempt(*trial, retry_key=KEY) as (old, _):
        raise error
    assert caught.value is error
    calls = []

    def old_held(path):
        calls.append(path)
        if path == old:
            held(path)

    monkeypatch.setattr(verified_builds, "idle", old_held)
    with pytest.raises(ValueError, match="이전 시험 사본"), deferred_cleanup.attempt(*trial, retry_key=KEY) as (new, proof):
        proof.update(PASS)
    assert calls == [new, old] and old.exists() and len(list(output.glob("pending-*.json"))) == 1
