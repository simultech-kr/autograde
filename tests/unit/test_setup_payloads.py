"""Check reversible Trial.pyz retirement in a private, disposable Git checkout."""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from typing import NamedTuple
import zipfile

import pytest

if os.name != "posix":
    pytest.skip("Mac build host only", allow_module_level=True)

from scripts.maintenance import setup_payloads as cleanup, verified_trial_staging as staging

KEY = "python-trial-test"
RELEASE = "10.41.5"
BODY = b"synthetic installer payload"


class Setup(NamedTuple):
    root: Path
    trial: Path
    archive: Path
    proof: Path
    sums: Path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def installer(path, *, member=staging.MEMBER, body=BODY, mode=stat.S_IFREG | 0o600, duplicate=False):
    entry = zipfile.ZipInfo(member)
    entry.external_attr = mode << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(entry, body)
        if duplicate:
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(member, body)


def seal(setup, **fields):
    _, trial, archive, proof, sums = setup
    receipt = dict(synthetic=True, passed=True, production_approved=False,
                   installed_targets_checked_twice=True, release=RELEASE,
                   setup_sha256=digest(archive), installer_sha256=digest(trial))
    proof.write_text(json.dumps({**receipt, **fields}))
    sums.write_text("".join(f"{digest(p)}  {p.name}\n" for p in (trial, archive)))
    old = int(time.time()) - 3 * staging.vb.AGE
    for i, path in enumerate((trial, archive, proof, sums)):
        path.chmod(0o600)
        os.utime(path, (old + i, old + i))
    return dict(sums=digest(sums), setup=digest(proof), mtime_ns=trial.stat().st_mtime_ns)


@pytest.fixture
def sample(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "checkout"
    subprocess.run(["git", "init", "-q", root], check=True)
    (root / ".gitignore").write_text("build/\n")
    folder = root / "build/python-class-demo" / KEY
    trial = folder / f"Autograde-Python-Trial-{RELEASE}-arm64.pyz"
    archive = folder / f"Autograde-Python-Setup-{RELEASE}-arm64.zip"
    proof = folder / "checks/setup/setup.json"
    proof.parent.mkdir(parents=True)
    for path in proof.parents:
        if path == root:
            break
        path.chmod(0o700)
    trial.write_bytes(BODY)
    installer(archive)
    setup = Setup(root, trial, archive, proof, folder / "SHA256SUMS")
    monkeypatch.setattr(staging.vb, "idle", lambda path: None)
    monkeypatch.setattr(staging.vb, "check_metadata", lambda path: None)
    return setup, seal(setup)


def test_preview_retire_verify_and_restore_exact_file(sample):
    setup, pin = sample
    root, trial, archive, proof, sums = setup
    other = trial.with_name("another.pyz")
    other.write_bytes(b"unrelated file")
    retained = {p: (p.stat().st_ino, p.read_bytes()) for p in (archive, proof, sums, other)}
    assert cleanup.process(root, KEY, pin)["status"] == "eligible"
    assert trial.read_bytes() == BODY
    assert cleanup.process(root, KEY, pin, action="apply")["status"] == "removed"
    assert not os.path.lexists(trial)
    assert cleanup.process(root, KEY, pin, action="verify")["status"] == "packed"
    assert not os.path.lexists(trial)
    assert cleanup.process(root, KEY, pin, action="restore")["status"] == "restored"
    assert trial.read_bytes() == BODY
    assert stat.S_IMODE(trial.lstat().st_mode) == 0o600
    # A restored copy is now user-owned and must not be retired again.
    assert trial.lstat().st_mtime_ns > pin["mtime_ns"]
    inode = trial.stat().st_ino
    assert cleanup.process(root, KEY, pin, action="verify")["status"] == "present"
    with pytest.raises(ValueError):
        cleanup.process(root, KEY, pin, action="apply")
    assert trial.stat().st_ino == inode
    assert all((p.stat().st_ino, p.read_bytes()) == original for p, original in retained.items())


@pytest.mark.parametrize("issue", ["replacement", "dangling-link", "archive", "manifest", "proof", ".keep"])
def test_restore_never_overwrites_or_uses_changed_evidence(sample, issue):
    setup, pin = sample
    root, trial, archive, proof, sums = setup
    cleanup.process(root, KEY, pin, action="apply")
    if issue == "replacement":
        trial.write_bytes(BODY[::-1])
        trial.chmod(0o600)
        os.utime(trial, ns=(pin["mtime_ns"],) * 2)
    elif issue == "dangling-link":
        trial.symlink_to(root / "outside")
    elif issue == ".keep":
        (trial.parent / issue).touch()
    else:
        {"archive": archive, "manifest": sums, "proof": proof}[issue].write_bytes(b"changed")
    with pytest.raises((ValueError, OSError)):
        cleanup.process(root, KEY, pin, action="restore")
    if issue == "replacement":
        assert trial.read_bytes() == BODY[::-1]
    elif issue == "dangling-link":
        assert trial.is_symlink() and not (root / "outside").exists()
    else:
        assert not os.path.lexists(trial)


@pytest.mark.parametrize("fields", [
    {"passed": False}, {"passed": 1}, {"synthetic": False}, {"production_approved": True},
    {"installed_targets_checked_twice": False}, {"release": "10.41.6"},
    {"setup_sha256": "0" * 64}, {"installer_sha256": "0" * 64},
])
def test_pinned_receipt_must_prove_this_completed_trial(sample, fields):
    setup, _ = sample
    pin = seal(setup, **fields)
    with pytest.raises((ValueError, OSError)):
        cleanup.process(setup.root, KEY, pin, action="apply")
    assert setup.trial.read_bytes() == BODY


@pytest.mark.parametrize("change", [
    {"member": "elsewhere/Trial.pyz"}, {"duplicate": True}, {"body": BODY[::-1]},
    {"mode": stat.S_IFLNK | 0o600}, {"mode": stat.S_IFREG | 0o644},
])
def test_pinned_archive_must_contain_one_exact_regular_payload(sample, change):
    setup, _ = sample
    installer(setup.archive, **change)
    pin = seal(setup)
    with pytest.raises((ValueError, OSError)):
        cleanup.process(setup.root, KEY, pin, action="apply")
    assert setup.trial.read_bytes() == BODY


@pytest.mark.parametrize("issue", [
    "changed", "archive", "proof", "manifest", "mtime", "recent-proof", "recent-payload",
    "after-proof", "permissions", "hardlink", "symlink", "folder-link", "archive-link", "proof-link",
    ".building", ".keep", ".git", ".preserve", ".retain", ".in-use", "parent-keep", "file-retain",
    "tracked", "unignored", "busy", "metadata",
])
def test_preserve_unverified_recent_or_protected_files(sample, issue, monkeypatch):
    setup, pin = sample
    root, trial, archive, proof, sums = setup
    if issue in ("changed", "archive", "proof", "manifest"):
        path = {"changed": trial, "archive": archive, "proof": proof, "manifest": sums}[issue]
        stamp = path.stat().st_mtime_ns
        path.write_bytes(path.read_bytes()[::-1])
        os.utime(path, ns=(stamp, stamp))
    elif issue == "mtime":
        pin["mtime_ns"] += 1_000_000_000
    elif issue == "recent-proof":
        os.utime(proof)
    elif issue in ("recent-payload", "after-proof"):
        stamp = time.time_ns() if issue == "recent-payload" else proof.stat().st_mtime_ns + 1_000_000_000
        os.utime(trial, ns=(stamp, stamp))
        pin["mtime_ns"] = trial.stat().st_mtime_ns
    elif issue == "permissions":
        trial.chmod(0o644)
    elif issue == "hardlink":
        os.link(trial, root / "second")
    elif issue in ("symlink", "folder-link", "archive-link", "proof-link"):
        path = {"symlink": trial, "folder-link": trial.parent, "archive-link": archive, "proof-link": proof}[issue]
        path.symlink_to(path.rename(root / "outside"))
    elif issue.startswith("."):
        (trial.parent / issue).touch()
    elif issue == "file-retain":
        trial.with_name(trial.name + ".retain").touch()
    elif issue == "parent-keep":
        (trial.parent.parent / ".keep").touch()
    elif issue == "tracked":
        subprocess.run(["git", "-C", root, "add", "-f", trial], check=True)
    elif issue == "unignored":
        (root / ".gitignore").write_text("")
    else:
        def unavailable(path):
            raise OSError("cannot verify")
        monkeypatch.setattr(staging.vb, "idle" if issue == "busy" else "check_metadata", unavailable)
    before = trial.lstat().st_ino, trial.read_bytes()
    with pytest.raises((ValueError, OSError)):
        cleanup.process(root, KEY, pin, action="apply")
    assert (trial.lstat().st_ino, trial.read_bytes()) == before


@pytest.mark.parametrize("issue", ["replacement", "marker", "tracked"])
def test_recheck_after_open_file_probe(sample, monkeypatch, issue):
    setup, pin = sample
    root, trial, *_ = setup

    def change(path):
        if path != trial:
            return
        if issue == "marker":
            (trial.parent / ".keep").touch()
        elif issue == "tracked":
            subprocess.run(["git", "-C", root, "add", "-f", trial], check=True)
        else:
            replacement = root / "replacement"
            replacement.write_bytes(BODY[::-1])
            replacement.replace(trial)

    monkeypatch.setattr(staging.vb, "idle", change)
    with pytest.raises((ValueError, OSError)):
        cleanup.process(root, KEY, pin, action="apply")
    assert trial.read_bytes() == (BODY[::-1] if issue == "replacement" else BODY)


def test_allowlist_only_contains_retired_generations():
    keys = cleanup.reviewed()
    assert len(keys) == 18
    assert "python-faculty-r1048-1" not in keys
    assert all(set(pin) == {"setup", "sums", "mtime_ns"} for pin in keys.values())


def test_concurrent_cleanup_stops_at_folder_lock(sample):
    setup, pin = sample
    with staging.vb.exclusive(setup.trial.parent), pytest.raises(BlockingIOError):
        cleanup.process(setup.root, KEY, pin, action="apply")
    assert setup.trial.read_bytes() == BODY


def test_restore_preserves_a_concurrent_replacement(sample, monkeypatch):
    setup, pin = sample
    cleanup.process(setup.root, KEY, pin, action="apply")
    link = os.link

    def publish(*args, **kwargs):
        setup.trial.write_bytes(b"keep this")
        link(*args, **kwargs)

    monkeypatch.setattr(os, "link", publish)
    with pytest.raises(FileExistsError):
        cleanup.process(setup.root, KEY, pin, action="restore")
    assert setup.trial.read_bytes() == b"keep this"
    assert not list(setup.trial.parent.glob(".payload-*"))


def test_must_still_verify_every_other_manifest_entry(sample):
    setup, pin = sample
    note = setup.trial.with_name("README.md")
    note.write_bytes(b"original")
    note.chmod(0o600)
    setup.sums.write_text(setup.sums.read_text() + f"{digest(note)}  {note.name}\n")
    pin["sums"] = digest(setup.sums)
    note.write_bytes(b"modified")
    for path in (setup.sums, note):
        os.utime(path, ns=(pin["mtime_ns"],) * 2)
    with pytest.raises(ValueError):
        cleanup.process(setup.root, KEY, pin, action="apply")
    assert setup.trial.read_bytes() == BODY
