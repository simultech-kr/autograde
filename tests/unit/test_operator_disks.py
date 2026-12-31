"""Two tiny synthetic guest copies in a private Git checkout, no real disks or media."""
from hashlib import sha256
import json
import os
import subprocess
import time

import pytest

if os.name != "posix":
    pytest.skip("POSIX file identity and locking required", allow_module_level=True)

from scripts.maintenance import operator_disks as mod


@pytest.fixture
def site(tmp_path, monkeypatch):
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(key, raising=False)
    root = tmp_path.resolve()
    root.chmod(0o700)
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("/build/\n")
    base = root / "build/seat107"
    base.parent.mkdir(mode=0o700)
    base.mkdir(mode=0o700)
    old = time.time() - 91_000
    data, busy = {}, set()
    for name in ("guest1", "guest3"):
        guest = base / name
        guest.mkdir(mode=0o700)
        for filename in ("Image", "boot", "guest.log", "initrd", "input.tar", "report.raw", "root.img",
                         "staged.json", "staged.sha256"):
            item = guest / filename
            item.write_bytes(filename.encode())
            item.chmod(0o700 if filename == "boot" else 0o600)
            os.utime(item, (old, old))
        os.utime(guest, (old, old))
        data[name] = {str(p.relative_to(base)): list(mod.guard.stamp(p.lstat()))
                      for p in (guest, *guest.iterdir())}
    ticket = base / "waiting.json"
    ticket.write_bytes((json.dumps(data, sort_keys=True) + "\n").encode())
    ticket.chmod(0o600)
    os.utime(ticket, (old, old))
    monkeypatch.setattr(mod, "TICKET", sha256(ticket.read_bytes()).hexdigest())
    monkeypatch.setattr(mod, "authorize", lambda root, cutoff: {})

    def idle(path):
        if path.name in busy:
            raise mod.guard.StillOpen("in use")

    monkeypatch.setattr(mod.guard, "idle", idle)
    monkeypatch.setattr(mod.guard, "check_metadata", lambda path: None)
    return root, base, busy


def test_dry_run_keeps_both_disks_and_rerun_never_replaces_a_removed_copy(site):
    root, base, busy = site
    marker = (base / "waiting.json").read_bytes()
    assert mod.sweep(root) == {"guest1": "ready", "guest3": "ready"}
    busy.add("guest1")
    assert mod.sweep(root, apply=True) == {"guest1": "busy", "guest3": "removed"}
    assert (base / "guest1/root.img").read_bytes() == b"root.img" and not (base / "guest3").exists()
    busy.clear()
    assert mod.sweep(root, apply=True) == {"guest1": "removed", "guest3": "absent"}
    assert mod.sweep(root, apply=True) == {"guest1": "absent", "guest3": "absent"}
    assert (base / "waiting.json").read_bytes() == marker


def test_both_open_disks_are_rechecked_after_wait(site, monkeypatch):
    root, base, busy = site
    busy.update(("guest1", "guest3"))
    waits = []

    def release(delay):
        assert 0 < delay <= 60 and all((base / name / "root.img").is_file() for name in busy)
        waits.append(delay)
        busy.clear()

    monkeypatch.setattr(mod.time, "sleep", release)
    assert mod.sweep(root, apply=True, wait=60) == {"guest1": "removed", "guest3": "removed"}
    assert len(waits) == 1


@pytest.mark.parametrize("issue", ["extra", "modified", "symlink", "hardlink", "keep", "tracked",
                                   "metadata", "media", "ticket"])
def test_unsafe_copy_or_invalid_evidence_is_preserved(site, monkeypatch, issue):
    root, base, _ = site
    guest = base / "guest1"
    disk = guest / "root.img"

    def reject(*args, **kwargs):
        raise ValueError("evidence unavailable")

    if issue == "extra":
        (guest / "private").write_bytes(b"retain")
    elif issue == "modified":
        disk.write_bytes(b"new data")
    elif issue == "symlink":
        disk.rename(root / "outside")
        disk.symlink_to(root / "outside")
    elif issue == "hardlink":
        os.link(disk, root / "outside")
    elif issue == "keep":
        (base / ".keep").touch()
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", "--", str(disk.relative_to(root))], check=True)
    elif issue == "metadata":
        monkeypatch.setattr(mod.guard, "check_metadata", reject)
    elif issue == "media":
        monkeypatch.setattr(mod, "authorize", reject)
    else:
        (base / "waiting.json").write_bytes(b"{}")
    before = {p.name: mod.guard.stamp(p.lstat()) for p in guest.iterdir()}
    with pytest.raises((ValueError, OSError)):
        mod.sweep(root, apply=True)
    assert {p.name: mod.guard.stamp(p.lstat()) for p in guest.iterdir()} == before
    if issue in ("symlink", "hardlink"):
        assert (root / "outside").read_bytes() == b"root.img"


def test_second_waiter_cannot_touch_a_live_queue(site):
    import fcntl
    root, base, _ = site
    fd = os.open(base, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            mod.sweep(root, apply=True)
    finally:
        os.close(fd)
    assert all((base / name / "root.img").is_file() for name in mod.NAMES)


@pytest.mark.parametrize("change", ["disk", "hold", "release", "saved"])
def test_changed_before_release_is_retained(site, monkeypatch, change):
    root, base, busy = site
    busy.update(mod.NAMES)

    def release(_):
        busy.clear()
        if change == "disk":
            (base / "guest1/root.img").write_bytes(b"changed")
        elif change == "hold":
            (base / ".building").touch()
        elif change == "release":
            monkeypatch.setattr(mod, "authorize", lambda *_: {"changed": ()})
        else:
            (base / "retired-guest1.json").write_text("{}")

    monkeypatch.setattr(mod.time, "sleep", release)
    with pytest.raises(ValueError):
        mod.sweep(root, apply=True, wait=60)
    assert all((base / name / "root.img").is_file() for name in mod.NAMES)
