"""Small synthetic AMD64 cleanup tickets. No VM, Docker, real media or disk images."""
import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

fcntl = pytest.importorskip("fcntl", reason="POSIX offline AMD64 builder")

old = sys.path[:]
try:
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "tests/isolated/classroom_vm"), str(root / "tests/unit")]
    import check_first_class_x86 as trial
    import test_first_x86_verify as synthetic
finally:
    sys.path[:] = old


@pytest.fixture
def site(tmp_path, monkeypatch):
    media, home, work = (tmp_path.resolve() / name for name in ("media", "guests", "builder"))
    for folder in (media, home, work):
        folder.mkdir(mode=0o700)
    held = set()

    def reject(*_args, **_kwargs):
        pytest.fail("Cleanup must not contact Docker, start a guest or allocate new scratch")

    def busy(path):
        if path in held:
            raise trial.verified_builds.StillOpen()

    def context(edition):
        folder = home / edition
        files = trial.materials(media, edition)
        key = trial.retry_key(edition, trial.machine(), files, work)
        return trial.stable_run.attempt(folder, media, retry_key=key)

    def create(mode, edition="standard", distinct=False):
        evidence, _ = synthetic.pair(edition)
        if distinct:
            for record in evidence:
                before = sha256(record["raw"].encode()).hexdigest()
                data = json.loads(record["raw"])
                for name in ("boot", "machine", "cert"):
                    data[name] = sha256(data[name].encode()).hexdigest()
                record["raw"] = synthetic.trial.encode(data).decode().rstrip()
                record["serial"] = record["serial"].replace(before, sha256(record["raw"].encode()).hexdigest())
        receipt = trial.verified(edition, trial.materials(media, edition), evidence, ["f"*64, "e"*64], 500 << 20)
        if mode in {"prior", "failed", "both"}:
            with pytest.raises(RuntimeError, match="intentional"):
                with context(edition) as (previous, _):
                    (previous / "saved").write_bytes(b"diagnostic")
                    held.add(previous)
                    raise RuntimeError("intentional failure")
            if mode == "failed":
                return previous
        issue = trial.verified_builds.StillOpen if mode in {"waiting", "both"} else ValueError
        with pytest.raises(issue):
            with context(edition) as (current, proof):
                (current / "saved").write_bytes(b"evidence")
                if mode in {"waiting", "both"}:
                    held.add(current)
                proof.update(receipt)
        return previous if mode == "prior" else current

    inputs = {ed: synthetic.pair(ed)[1] for ed in trial.common.EDITIONS}
    monkeypatch.setattr(trial, "materials", lambda _, ed: {"payload": ed.encode()})
    monkeypatch.setattr(trial, "machine", lambda: {"init": b"synthetic"})
    monkeypatch.setattr(trial, "pins", lambda files, prior, edition: inputs[edition])
    monkeypatch.setattr(trial.runtime.profile, "trusted", reject)
    monkeypatch.setattr(trial, "observe", reject)
    monkeypatch.setattr(trial.verified_builds, "wait_idle", busy)
    monkeypatch.setattr(trial.verified_builds, "idle", busy)
    monkeypatch.setattr(trial.verified_builds, "_open_names", lambda path: {"saved"} if path in held else set())
    return SimpleNamespace(media=media, home=home, work=work, held=held, create=create,
                           clean=lambda **kwargs: trial.run(media, home, work, cleanup=True, **kwargs))


def stamps(folder):
    return {p.relative_to(folder): (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes())
            for p in folder.rglob("*") if p.is_file()}


@pytest.mark.parametrize("mode", ["prior", "waiting", "both"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_retire_after_release_never_boot_missing_edition_and_idempotent(site, mode, edition, monkeypatch):
    scratch = site.create(mode, edition)
    folder = scratch.parent
    assert trial.cleanup_state(folder)[0] is (mode != "prior")
    receipt = (folder / "verified.json").read_bytes()
    before = stamps(site.home)
    with pytest.raises(trial.verified_builds.StillOpen):
        site.clean()
    assert before == stamps(site.home)
    waits = []

    def release(delay):
        waits.append(delay)
        assert (scratch / "saved").is_file()
        site.held.clear()

    monkeypatch.setattr(trial.time, "sleep", release)
    site.clean(wait=90)
    assert waits == [60]
    assert list(site.home.iterdir()) == [folder]
    assert trial.cleanup_state(folder) == (False, [])
    assert (folder / "verified.json").read_bytes() == receipt
    proof = json.loads(receipt)
    assert json.loads((folder / "summary.json").read_bytes()) == dict(proof, scratch_removed=True)
    after = stamps(site.home)
    site.clean()
    assert stamps(site.home) == after


@pytest.mark.parametrize("mode", ["prior", "waiting"])
@pytest.mark.parametrize("change", ["ticket", "tree", "receipt", "alias", "builder", "payload", "unrelated"])
def test_changed_inputs_never_retire(site, mode, change, monkeypatch):
    scratch = site.create(mode)
    folder = scratch.parent
    site.held.clear()
    if change == "ticket":
        path = folder / "waiting.json" if mode == "waiting" else next(folder.glob("pending-*.json"))
        path.write_bytes(b"{}")
    elif change == "tree":
        (scratch / "saved").write_bytes(b"edited")
    elif change == "receipt":
        path = folder / "verified.json"
        path.write_bytes(path.read_bytes().replace(b'"previous_best": 100', b'"previous_best": 99'))
    elif change == "alias":
        scratch.rename(site.home.parent / "moved")
        scratch.symlink_to(site.home.parent / "moved", target_is_directory=True)
    elif change == "builder":
        monkeypatch.setattr(trial, "machine", lambda: {"init": b"changed"})
    elif change == "payload":
        monkeypatch.setattr(trial, "materials", lambda *_: {"payload": b"changed"})
    elif change == "unrelated":
        (folder / "unrelated").write_bytes(b"keep")
    before = stamps(site.home)
    with pytest.raises((OSError, ValueError)):
        site.clean()
    assert scratch.exists() and (scratch / "saved").exists()
    assert stamps(site.home) == before


def test_expired_wait_keeps_receipts_and_does_not_extend_deadline(site, monkeypatch):
    scratch = site.create("prior")
    delays = []
    monkeypatch.setattr(trial.time, "monotonic", lambda: 100 + sum(delays))
    monkeypatch.setattr(trial.time, "sleep", delays.append)
    before = stamps(site.home)
    with pytest.raises(trial.verified_builds.StillOpen):
        site.clean(wait=65)
    assert delays == [60, 5] and scratch.exists() and before == stamps(site.home)


def test_changed_while_waiting_is_not_retired(site, monkeypatch):
    scratch = site.create("prior")

    def change(_):
        site.held.clear()
        (scratch / "saved").write_bytes(b"changed while waiting")

    monkeypatch.setattr(trial.time, "sleep", change)
    with pytest.raises(ValueError):
        site.clean(wait=180)
    assert (scratch / "saved").read_bytes() == b"changed while waiting"


def test_same_identity_across_editions_stops_before_either_is_removed(site):
    first = site.create("prior")
    second = site.create("waiting", "google")  # Synthetic pair reuses machine and boot identities.
    site.held.clear()
    with pytest.raises(ValueError):
        site.clean()
    assert first.is_dir() and second.is_dir()


def test_two_guest_pairs_retire_independently_then_regular_verification_is_read_only(site):
    site.create("prior")
    site.create("waiting", "google", distinct=True)
    site.held.clear()
    site.clean()
    assert all(trial.cleanup_state(site.home / edition) == (False, []) for edition in trial.common.EDITIONS)
    before = stamps(site.home)
    trial.run(site.media, site.home, verify=True)
    site.clean()
    assert before == stamps(site.home)


def test_no_ticket_or_no_success_cannot_start_or_remove_anything(site):
    with pytest.raises(ValueError):
        site.clean()
    missing = site.home.parent / "new-run"
    with pytest.raises(OSError):
        trial.run(site.media, missing, site.work, cleanup=True)
    assert not missing.exists()
    scratch = site.create("failed")
    before = stamps(site.home)
    site.held.clear()
    with pytest.raises(ValueError):
        site.clean()
    assert scratch.exists() and stamps(site.home) == before


def test_parallel_cleanup_or_unsafe_directory_is_refused(site):
    scratch = site.create("waiting")
    site.held.clear()
    fd = os.open(site.home, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            site.clean()
    finally:
        os.close(fd)
    site.home.chmod(0o755)
    try:
        with pytest.raises(ValueError):
            site.clean()
    finally:
        site.home.chmod(0o700)
    assert scratch.exists()


@pytest.mark.parametrize("args", [{"wait": -1}, {"wait": 86401}, {"wait": True}, {"verify": True}])
def test_invalid_cleanup_combinations_are_rejected(site, args):
    with pytest.raises(ValueError):
        site.clean(**args)


def test_provided_node_must_match_pin_and_original_work_path_is_required(site):
    scratch = site.create("prior")
    site.held.clear()
    wrong = site.work / "changed.tgz"
    wrong.write_bytes(b"not the runtime")
    with pytest.raises(ValueError):
        site.clean(node=wrong)
    with pytest.raises(ValueError):
        trial.run(site.media, site.home, cleanup=True)
    other = site.home.parent / "other"
    other.mkdir()
    with pytest.raises(ValueError):
        trial.run(site.media, site.home, other, cleanup=True)
    assert scratch.is_dir()


def test_cli_modes_cannot_be_combined_and_wait_is_not_a_boot_flag(site):
    command = [sys.executable, "-ISB", trial.__file__, "--media", site.media, "--output", site.home]
    for choice in (["--verify", "--cleanup"], ["--verify", "--wait", "10"]):
        job = subprocess.run([*command, *choice], capture_output=True, timeout=20)
        assert job.returncode and not list(site.home.iterdir())


@pytest.mark.parametrize("mode", ["prior", "waiting", "both"])
@pytest.mark.parametrize("resume", [False, True])
def test_normal_build_finishes_a_deferred_copy_without_booting_again(site, monkeypatch, mode, resume):
    started = []
    waits = []

    def finish(*args):
        started.append(args[-1])
        site.create(mode)
        raise trial.verified_builds.StillOpen()

    def release(delay):
        waits.append(delay)
        site.held.clear()

    if resume:
        site.create(mode)
    monkeypatch.setattr(trial, "run_one", finish)
    monkeypatch.setattr(trial.time, "sleep", release)
    fd = os.open(site.home, os.O_RDONLY | os.O_DIRECTORY)
    try:
        rows = trial.finish_edition(site.media, site.home, site.work, None, "standard", fd)
    finally:
        os.close(fd)
    assert started == ([] if resume else ["standard"]) and waits == [60]
    assert len(rows) == 2 and trial.cleanup_state(site.home / "standard") == (False, [])


def test_installation_failure_is_preserved_before_any_cleanup(site, monkeypatch):
    def fail(*args):
        site.create("failed")
        raise ValueError("installation interrupted")

    monkeypatch.setattr(trial, "run_one", fail)
    with pytest.raises(ValueError, match="installation interrupted"):
        trial.finish_edition(site.media, site.home, site.work, None, "standard", -1)
    assert next((site.home / "standard").glob("work-*/saved")).read_bytes() == b"diagnostic"
