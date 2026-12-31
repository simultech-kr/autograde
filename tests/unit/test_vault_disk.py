"""Exercise the vault queue on a private synthetic tree, never a VM image."""
from hashlib import sha256
import json
import os
import subprocess
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("POSIX file identity and locking required", allow_module_level=True)

from scripts.maintenance import vault_disk as mod


@pytest.fixture
def lab(tmp_path, monkeypatch):
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path.resolve() / "fixture"
    root.mkdir(mode=0o700)
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    home, folder = root / mod.HOME, root / mod.SOURCE
    folder.mkdir(parents=True)
    home.chmod(0o700)
    folder.chmod(0o700)
    disk, log = folder / "root.img", folder / "serial.log"
    disk.write_bytes(b"disposable simulated classroom")
    log.write_bytes(b"saved synthetic diagnostics")
    for path in (disk, log):
        path.chmod(0o600)
    for key, path in (("HOME_ID", home), ("SOURCE_ID", folder)):
        monkeypatch.setattr(mod, key, mod.guard.stamp(path.lstat())[:2])
    monkeypatch.setattr(mod, "DISK", mod.guard.stamp(disk.lstat()))
    monkeypatch.setattr(mod, "IMAGE_HASH", sha256(disk.read_bytes()).hexdigest())
    monkeypatch.setattr(mod, "LOG_HASH", sha256(log.read_bytes()).hexdigest())
    monkeypatch.setattr(mod.guard, "check_metadata", lambda path: None)
    monkeypatch.setattr(mod.guard, "idle", lambda path: None)
    monkeypatch.setattr(mod, "time", SimpleNamespace(time=mod.time.time, monotonic=lambda: 0,
                                                   sleep=lambda _: pytest.fail("unexpected wait")))
    replay = mod.authorize
    monkeypatch.setattr(mod, "authorize", lambda root: {})
    return SimpleNamespace(root=root, home=home, folder=folder, disk=disk, log=log,
                           record=home / "removed.json", replay=replay)


def _resume(lab):
    return mod.sweep(lab.root, apply=True, wait=86400)


def _busy(_):
    raise mod.guard.StillOpen("busy")


def test_read_only_then_release_retains_log_and_exact_receipt(lab, monkeypatch):
    original = lab.log.read_bytes()
    assert mod.sweep(lab.root) == "ready"
    assert lab.disk.is_file() and not lab.record.exists()
    monkeypatch.setattr(mod.guard, "idle", _busy)
    assert mod.sweep(lab.root) == "busy" and mod.EXIT["busy"] == 2

    def release(delay):
        assert delay == 300 and lab.disk.exists()
        monkeypatch.setattr(mod.guard, "idle", lambda path: None)

    monkeypatch.setattr(mod.time, "sleep", release)
    assert _resume(lab) == "removed"
    assert not lab.disk.exists() and lab.log.read_bytes() == original
    receipt = lab.record.read_bytes()
    assert json.loads(receipt) == mod._receipt()
    assert _resume(lab) == "removed" and lab.record.read_bytes() == receipt


def test_timeout_is_distinct_from_busy_and_does_not_touch_files(lab, monkeypatch):
    now = [0]
    monkeypatch.setattr(mod.guard, "idle", _busy)
    monkeypatch.setattr(mod, "_hash_image", lambda fd: pytest.fail("opened a busy file"))
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(mod.time, "sleep", lambda _: now.__setitem__(0, 86400))
    assert _resume(lab) == "expired" and mod.EXIT["expired"] == 4
    assert lab.disk.is_file() and not lab.record.exists()


@pytest.mark.parametrize("change", ["reopened", "new-hold", "replaced", "record"])
def test_rechecks_after_hash_and_before_unlink(lab, monkeypatch, change):
    calls = []

    def idle(path):
        calls.append(path)
        if len(calls) == 2:
            if change == "reopened":
                _busy(path)
            elif change == "new-hold":
                (lab.home / ".keep").touch()
            elif change == "replaced":
                path.rename(lab.root / "before")
                path.write_bytes(b"new data")
            else:
                lab.record.write_bytes(b"new record")

    monkeypatch.setattr(mod.guard, "idle", idle)
    if change == "reopened":
        assert mod.sweep(lab.root) == "busy"
    else:
        with pytest.raises(ValueError):
            _resume(lab)
    assert calls == [lab.disk, lab.disk] and lab.disk.exists()
    if change == "replaced":
        assert lab.disk.read_bytes() == b"new data"
    if change == "record":
        assert lab.record.read_bytes() == b"new record"


def test_legacy_supervisor_lock_prevents_a_second_waiter(lab, monkeypatch):
    import fcntl
    monkeypatch.setattr(mod, "authorize", lambda _: pytest.fail("duplicate work"))
    fd = os.open(lab.folder, mod.guard.DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert _resume(lab) == "locked" and mod.EXIT["locked"] == 3
    finally:
        os.close(fd)
    assert lab.disk.exists()


@pytest.mark.parametrize("args", [["--apply"], ["--wait", "86400"], ["--wait", "0"],
                                  ["--apply", "--wait", "1"], ["--apply", "--wait", "86401"]])
def test_refuse_ambiguous_or_unbounded_requests(args, lab, monkeypatch):
    monkeypatch.setattr(mod, "sweep", lambda *a, **kw: pytest.fail("would start queue"))
    with pytest.raises(SystemExit, match="2"):
        mod.main(args)


@pytest.mark.parametrize("issue", ["log", "disk", "new-file", "hold", "building", "receipt", "part", "tracked",
                                   "hard-link", "link", "wrong-content", "identity", "busy-check-failed", "evidence"])
def test_recheck_after_wait_does_not_retire_changed_work(lab, monkeypatch, issue):
    monkeypatch.setattr(mod.guard, "idle", _busy)
    outside = lab.root / "other"
    outside.write_bytes(b"unrelated")

    def change(_):
        monkeypatch.setattr(mod.guard, "idle", lambda path: None)
        if issue == "log":
            lab.log.write_text("edited")
        elif issue == "disk":
            lab.disk.write_text("edited")
        elif issue == "new-file":
            (lab.folder / "notes").touch()
        elif issue == "hold":
            (lab.home / ".keep").touch()
        elif issue == "building":
            (lab.folder.parent / ".building").touch()
        elif issue == "receipt":
            lab.record.symlink_to(lab.home / "missing")
        elif issue == "part":
            (lab.home / ".removed.json.part").touch()
        elif issue == "tracked":
            subprocess.run(["git", "-C", lab.root, "add", "-f", "--", lab.disk], check=True)
        elif issue == "hard-link":
            os.link(lab.disk, lab.root / "link")
        elif issue == "link":
            lab.disk.rename(lab.root / "original")
            lab.disk.symlink_to(outside)
        elif issue == "wrong-content":
            monkeypatch.setattr(mod, "IMAGE_HASH", "0" * 64)
        elif issue == "identity":
            monkeypatch.setattr(mod, "SOURCE_ID", mod.HOME_ID)
        elif issue == "busy-check-failed":
            monkeypatch.setattr(mod.guard, "idle", lambda _: mod.guard.require(False, "unavailable"))
        elif issue == "evidence":
            monkeypatch.setattr(mod, "authorize", lambda _: {outside: ()})

    monkeypatch.setattr(mod.time, "sleep", change)
    with pytest.raises(ValueError):
        _resume(lab)
    assert lab.disk.exists() and lab.log.exists() and outside.read_bytes() == b"unrelated"


def test_legacy_claim_requires_both_missing_file_and_original_receipt(lab):
    lab.disk.unlink()
    with pytest.raises(OSError):
        mod.sweep(lab.root)
    lab.record.write_text(json.dumps(dict(synthetic=True, bytes=mod.DISK[3], removed=True)))
    assert mod.sweep(lab.root) == "removed"
    lab.record.write_text("{}")
    with pytest.raises(ValueError):
        mod.sweep(lab.root)


def test_only_pinned_evidence_and_read_only_replay_may_authorize(lab, monkeypatch):
    root = lab.root
    proof = root / "docs/testing/assets/seat141"
    proof.mkdir(parents=True)
    data = proof / "sample.json"
    data.write_bytes(b"complete")
    inventory = f"{sha256(data.read_bytes()).hexdigest()}  sample.json\n".encode()
    (proof / "SHA256SUMS").write_bytes(inventory)
    monkeypatch.setattr(mod, "PROOF_HASH", sha256(inventory).hexdigest())
    media = root.parent / "output"
    for pin, path in (("KIT_HASH", media / "Autograde-Ubuntu-Continuity-f199b2ad85c3.zip"),
                      ("CHECKER_HASH", root / "tests/isolated/check_vault_delivery.py")):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"synthetic")
        monkeypatch.setattr(mod, pin, sha256(path.read_bytes()).hexdigest())
    called = []

    def replay(args, **kwargs):
        called.append(args)
        assert args[1:] == ["-ISB", path, "--media", media, "--verify", proof]
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(mod.subprocess, "run", replay)
    assert len(lab.replay(root)) == 4 and len(called) == 1
    data.write_bytes(b"changed")
    with pytest.raises(ValueError):
        lab.replay(root)
    assert len(called) == 1
