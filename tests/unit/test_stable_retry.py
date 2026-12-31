"""Only a fresh, matching, successful web rehearsal can retire a failed staging copy."""
import json
import os
from hashlib import sha256

import pytest

from scripts.maintenance import stable_run as runner

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX private scratch")
KEY = sha256(b"shared-seat source and test inputs").hexdigest()
PASS = {"passed": True, "production_approved": False, "synthetic": True}


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    media = home / "input"
    media.mkdir()
    (media / "source").write_bytes(b"original")
    output = home / "screens" / "trial"
    output.parent.mkdir(mode=0o700)
    (output.parent / "failure.png").write_bytes(b"diagnostic")
    monkeypatch.setattr(runner.verified_builds, "wait_idle", lambda _: None)
    monkeypatch.setattr(runner.verified_builds, "idle", lambda _: None)
    yield output, media
    assert (media / "source").read_bytes() == b"original"
    assert (output.parent / "failure.png").read_bytes() == b"diagnostic"


@pytest.mark.parametrize("interruption", [SystemExit, KeyboardInterrupt])
def test_interruption_is_propagated_and_preserved_until_verified_retry(dirs, interruption):
    output, media = dirs
    with pytest.raises(interruption), runner.attempt(output, media, retry_key=KEY) as (old, _):
        (old / "cache").write_bytes(b"unfinished")
        raise interruption(1)
    assert len(list(output.glob("failed-*.json"))) == 1
    with runner.attempt(output, media, retry_key=KEY) as (new, result):
        assert (old / "cache").read_bytes() == b"unfinished"
        assert new != old
        result.update(PASS)
    assert not old.exists() and not new.exists()
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}


def _fail(output, media):
    with (pytest.raises(RuntimeError, match="browser failure"),
          runner.attempt(output, media, retry_key=KEY) as (work, _)):
        (work / "cache").write_bytes(b"private cache")
        (work / "node_modules").symlink_to(media, target_is_directory=True)
        raise RuntimeError("browser failure")
    return work


def test_multiple_failed_trials_retire_after_both_new_receipts(dirs, monkeypatch):
    output, media = dirs
    old = [_fail(output, media), _fail(output, media)]
    assert old[0] != old[1] and all(path.is_dir() for path in old)
    markers = list(output.glob("failed-*.json"))
    assert len(markers) == 2 and not (output / "verified.json").exists()
    for marker in markers:
        data = marker.read_bytes()
        assert len(data) < 1024 and b"private cache" not in data and b"browser failure" not in data
        assert json.loads(data)["retry_key"] == KEY
    seen = []

    def inspect(path):
        if path in old:
            assert json.loads((output / "verified.json").read_bytes()) == PASS
            assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)
        seen.append(path)

    monkeypatch.setattr(runner.verified_builds, "wait_idle", inspect)
    monkeypatch.setattr(runner.verified_builds, "idle", inspect)
    with runner.attempt(output, media, retry_key=KEY) as (current, record):
        assert current not in old and not list(current.iterdir()) and all(p.exists() for p in old)
        record.update(PASS)
    assert all(seen.count(p) == 2 for p in [*old, current])
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}
    with pytest.raises(ValueError), runner.attempt(output, media, retry_key=KEY):
        pytest.fail("a completed rehearsal cannot be reused")


@pytest.mark.parametrize("case", ["changed", "marker", "unmarked", "extra", "alias", "key", "perms", "media"])
def test_reject_unrelated_or_changed_trials_before_retry(dirs, case):
    output, media = dirs
    work = _fail(output, media)
    marker, = output.glob("failed-*.json")
    if case == "changed":
        (work / "cache").write_bytes(b"edited")
    elif case == "marker":
        marker.write_text("{}")
    elif case == "unmarked":
        marker.unlink()
    elif case == "extra":
        (output / "work-1111111111111111").mkdir()
    elif case == "alias":
        work.rename(output.parent / "saved")
        work.symlink_to(media)
    elif case == "perms":
        output.chmod(0o755)
    elif case == "media":
        media = media.parent / "other"
        media.mkdir()
    key = "f" * 64 if case == "key" else KEY
    with pytest.raises(ValueError), runner.attempt(output, media, retry_key=key):
        pytest.fail("cannot adopt this staging directory")
    assert work.exists() and not (output / "verified.json").exists()


@pytest.mark.parametrize("step", ["wait_idle", "idle"])
@pytest.mark.parametrize("change", ["busy", "modified", "marker", "proof", "summary"])
def test_old_copy_rechecked_around_idle_probes(dirs, monkeypatch, step, change):
    output, media = dirs
    old = _fail(output, media)
    marker, = output.glob("failed-*.json")

    def intervene(path):
        if path != old:
            return
        if change == "busy":
            raise runner.verified_builds.StillOpen()
        if change == "modified":
            (old / "keep").touch()
        if change == "marker":
            marker.write_bytes(marker.read_bytes())
        if change == "proof":
            (output / "verified.json").write_text("{}")
        if change == "summary":
            (output / "summary.json").write_text("{}")

    monkeypatch.setattr(runner.verified_builds, step, intervene)

    def retry():
        with runner.attempt(output, media, retry_key=KEY) as (_, record):
            record.update(PASS)

    with pytest.raises(ValueError, match="이전 시험 사본이 사용 중" if change == "busy" else None):
        retry()
    assert old.is_dir() and marker.exists() and (old / "cache").read_bytes() == b"private cache"
    if change == "busy":
        pending, = output.glob("pending-*.json")
        assert json.loads(pending.read_bytes())["schema"] == "busy-retry-v1"
        assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)
        monkeypatch.setattr(runner.verified_builds, step, lambda _: None)
        with runner.attempt(output, media, retry_key=KEY) as (scratch, proof):
            assert scratch is None and proof == PASS
        assert not any(p.exists() for p in (old, pending, marker))
        assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}


def test_lock_and_nonpassing_retry_preserve_both_copies(dirs):
    output, media = dirs
    old = _fail(output, media)
    with pytest.raises(ValueError), runner.attempt(output, media, retry_key=KEY) as (work, record):
        with pytest.raises(BlockingIOError), runner.attempt(output, media, retry_key=KEY):
            pytest.fail("concurrent retry")
        record.update(PASS, passed=False)
    assert old.exists() and work.exists() and len(list(output.glob("failed-*.json"))) == 2


@pytest.mark.parametrize("receipt", ["marker", "verified.json", "summary.json"])
def test_receipt_write_failure_preserves_prior_scratch_and_original_error(dirs, monkeypatch, receipt):
    output, media = dirs
    old = _fail(output, media)
    original = runner.qa_run._record

    def fail(parent, name, data):
        if name == receipt or receipt == "marker" and name.startswith("failed-"):
            raise OSError("no space")
        original(parent, name, data)

    monkeypatch.setattr(runner.qa_run, "_record", fail)
    if receipt == "marker":
        other = _fail(output, media)
        assert other.is_dir()
        with pytest.raises(ValueError), runner.attempt(output, media, retry_key=KEY):
            pytest.fail("missing marker")
    else:
        with (pytest.raises(OSError, match="no space"),
              runner.attempt(output, media, retry_key=KEY) as (_, record)):
            record.update(PASS)
    assert old.is_dir() and not (output / "summary.json").exists()


@pytest.mark.parametrize("invalid", ["", True, 123, "f" * 63, "x" * 64, "../elsewhere"])
def test_reject_invalid_retry_key_before_creating_output(dirs, invalid):
    output, media = dirs
    with pytest.raises(ValueError), runner.attempt(output, media, retry_key=invalid):
        pytest.fail("invalid retry key")
    assert not output.exists()


def test_busy_fresh_run_does_not_release_any_old_trial(dirs, monkeypatch):
    output, media = dirs
    old = _fail(output, media)

    def busy(path):
        assert path != old
        raise runner.verified_builds.StillOpen()

    monkeypatch.setattr(runner.verified_builds, "idle", busy)
    with (pytest.raises(runner.verified_builds.StillOpen),
          runner.attempt(output, media, retry_key=KEY) as (work, record)):
        record.update(PASS)
    assert not (output / "summary.json").exists()
    ticket = json.loads((output / "waiting.json").read_bytes())
    assert ticket["schema"] == "busy-success-v1" and ticket["scratch"] == work.name
    assert work.exists() and old.exists() and len(list(output.glob("failed-*.json"))) == 1
    monkeypatch.setattr(runner.verified_builds, "idle", lambda _: None)
    with runner.attempt(output, media, retry_key=KEY) as (scratch, proof):
        assert scratch is None and proof == PASS
    assert {p.name for p in output.iterdir()} == {"verified.json", "summary.json"}
    assert json.loads((output / "summary.json").read_bytes()) == dict(PASS, scratch_removed=True)
