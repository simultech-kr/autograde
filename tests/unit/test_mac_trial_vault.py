"""Private synthetic instructor material only, never the user's actual recovery folder."""
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

fcntl = pytest.importorskip("fcntl")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial import trial_vault as storage
finally:
    sys.path.pop(0)


SECRET = "연습 복구 암호 123!"
DATA = b"PK\x03\x04" + b"synthetic teaching answer" * 123
VaultError = storage.VaultError


@pytest.fixture
def vault(tmp_path):
    return storage.Vault(tmp_path.resolve() / "Autograde Python Recovery")


def test_no_persistence_before_save_then_reopen_and_delete(vault):
    assert vault.status() is None
    key = vault.create(SECRET)
    assert SECRET not in repr(key)
    assert not vault.folder.exists()
    stamp = vault.save(key, DATA, None)
    path = vault.folder / "current.agrec"
    assert list(vault.folder.iterdir()) == [path]
    assert stat.S_IMODE(vault.folder.stat().st_mode) == 0o700 and stat.S_IMODE(path.stat().st_mode) == 0o600
    first = path.read_bytes()
    assert SECRET.encode() not in first and DATA[4:32] not in first
    assert stamp == vault.status() and stamp.size == len(first) and stamp.mtime_ns == path.stat().st_mtime_ns
    assert vault.read(key, stamp) == DATA
    other = storage.Vault(vault.folder)
    with pytest.raises(VaultError) as error:
        other.unlock("unrelated secret", stamp)
    assert "secret" not in str(error.value) and str(vault.folder) not in str(error.value)
    unlocked, raw = other.unlock(SECRET, stamp)
    assert raw == DATA and other.read(unlocked, stamp) == DATA
    updated = other.save(unlocked, DATA, stamp)
    assert vault.status() == updated != stamp
    first_header = storage._HEADER.unpack_from(first)
    second_header = storage._HEADER.unpack_from(path.read_bytes())
    assert first_header[1] == second_header[1] and first_header[2] != second_header[2]
    assert first[storage._HEADER.size:] != path.read_bytes()[storage._HEADER.size:]
    for stale in (lambda: vault.unlock(SECRET, stamp), lambda: vault.delete(stamp),
                  lambda: vault.save(key, DATA, stamp), lambda: vault.save(key, DATA, updated),
                  lambda: vault.read(key, updated), lambda: vault.read(unlocked, stamp)):
        with pytest.raises(VaultError):
            stale()
        assert vault.status() == updated
    latest = other.save(unlocked, b"changed", updated)
    assert vault.read(unlocked, latest) == b"changed"
    vault.delete(latest)
    assert vault.status() is None and not list(vault.folder.iterdir())
    with pytest.raises(VaultError):
        other.save(unlocked, DATA, latest)


@pytest.mark.parametrize("secret", ["short", "123456789", "x" * 129, " " * 10, None, b"not a string", "\ud800" * 10])
def test_invalid_passphrase_is_not_written_or_truncated(vault, secret):
    with pytest.raises(VaultError):
        vault.create(secret)
    assert not vault.folder.exists()


def test_new_key_cannot_claim_an_existing_file_even_for_same_password(vault):
    old = vault.create(SECRET)
    new = vault.create(SECRET)
    assert old.salt != new.salt
    stamp = vault.save(old, DATA, None)
    for attempt in (lambda: vault.save(new, b"new", None), lambda: vault.save(new, b"new", stamp),
                    lambda: vault.save(old, b"new", None), lambda: vault.read(new, stamp),
                    lambda: vault.delete(None), lambda: vault.delete(tuple(stamp))):
        with pytest.raises(VaultError):
            attempt()
        assert vault.read(old, stamp) == DATA


def test_tampered_salt_nonce_version_tag_or_ciphertext_never_returns_bytes(vault):
    key = vault.create(SECRET)
    stamp = vault.save(key, DATA, None)
    path = vault.folder / storage._SLOT
    original = path.read_bytes()
    for i in (0, len(storage._MAGIC), storage._HEADER.size - 1, storage._HEADER.size + 4, -1):
        changed = bytearray(original)
        changed[i] ^= 0x04
        path.write_bytes(changed)
        with pytest.raises(VaultError):
            vault.unlock(SECRET, vault.status())
        with pytest.raises(VaultError):
            vault.save(key, b"second", stamp)
        assert path.read_bytes() == changed


def test_empty_oversize_or_invalid_plaintext_never_written(vault, monkeypatch):
    key = vault.create(SECRET)
    monkeypatch.setattr(storage, "_MAX", 5)
    for invalid in (None, b"", "text", memoryview(b"a"), b"012345"):
        with pytest.raises(VaultError):
            vault.save(key, invalid, None)
    assert not vault.folder.exists()


def test_simultaneous_process_lock_is_respected(vault):
    key = vault.create(SECRET)
    stamp = vault.save(key, DATA, None)
    fd = os.open(vault.folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for blocked in (vault.status, lambda: vault.save(key, DATA, stamp),
                        lambda: vault.unlock(SECRET, stamp), lambda: vault.delete(stamp)):
            with pytest.raises(VaultError):
                blocked()
    finally:
        os.close(fd)
    assert vault.status() == stamp and vault.read(key, stamp) == DATA


def test_abrupt_writer_exit_cannot_lose_the_previous_version(vault):
    key = vault.create(SECRET)
    stamp = vault.save(key, DATA, None)
    script = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import trial_vault
vault = trial_vault.Vault(Path(sys.argv[2]))
stamp = vault.status()
key, _ = vault.unlock(sys.stdin.read(), stamp)
trial_vault._replace = lambda *_: os._exit(23)
vault.save(key, b"new exercise", stamp)
"""
    child = subprocess.run([sys.executable, "-IB", "-c", script, str(Path(storage.__file__).resolve().parent),
                            str(vault.folder)], input=SECRET.encode(), timeout=25)
    assert child.returncode == 23
    assert vault.status() == stamp and vault.read(key, stamp) == DATA
    assert b"new exercise" not in (vault.folder / storage._STAGE).read_bytes()
    current = vault.save(key, b"replacement", stamp)
    assert vault.read(key, current) == b"replacement" and not (vault.folder / storage._STAGE).exists()


@pytest.mark.parametrize("part", ["parent", "folder", "perms", "relative", "traversal"])
def test_directory_aliases_and_unsafe_permissions_rejected(tmp_path, part):
    root = tmp_path.resolve()
    outside = root / "outside"
    outside.mkdir(mode=0o700)
    alias = root / "alias"
    alias.symlink_to(outside, target_is_directory=True)
    folder = {"parent": alias / "sub", "folder": alias, "perms": outside,
              "relative": Path("relative"), "traversal": outside / ".." / "sub"}[part]
    if part == "perms":
        outside.chmod(0o755)
    with pytest.raises(VaultError):
        storage.Vault(folder).status()
    assert not list(outside.iterdir())


@pytest.mark.parametrize("part", ["symlink", "hardlink", "fifo", "permissions", "truncated", "oversized"])
def test_invalid_slot_does_not_modify_other_files(vault, part):
    folder = vault.folder
    folder.mkdir(mode=0o700)
    slot = folder / storage._SLOT
    outside = folder.parent / "personal"
    outside.write_bytes(DATA)
    outside.chmod(0o600)
    if part == "symlink":
        slot.symlink_to(outside)
    elif part == "hardlink":
        os.link(outside, slot)
    elif part == "fifo":
        os.mkfifo(slot, mode=0o600)
    elif part == "permissions":
        slot.write_bytes(DATA)
        slot.chmod(0o644)
    else:
        with slot.open("wb") as f:
            f.truncate(20 if part == "truncated" else storage._LIMIT + 1)
        slot.chmod(0o600)
    with pytest.raises(VaultError):
        vault.status()
    assert outside.read_bytes() == DATA and slot.exists()


def test_interrupted_staging_only_cleans_known_ciphertext(vault):
    key = vault.create(SECRET)
    stamp = vault.save(key, DATA, None)
    unrelated = vault.folder / "notes.txt"
    unrelated.write_bytes(DATA)
    unrelated.chmod(0o600)
    stage = vault.folder / storage._STAGE
    for write in (lambda: stage.symlink_to(unrelated), lambda: os.link(unrelated, stage),
                  lambda: stage.write_bytes(b"unrelated")):
        write()
        with pytest.raises(VaultError):
            vault.save(key, DATA, stamp)
        assert stage.exists() and unrelated.read_bytes() == DATA
        assert vault.read(key, stamp) == DATA
        stage.unlink()
    for partial in (b"", storage._MAGIC[:4], storage._MAGIC + b"partial"):
        stage.write_bytes(partial)
        stage.chmod(0o600)
        stamp = vault.save(key, DATA, stamp)
        assert not stage.exists() and vault.read(key, stamp) == DATA
    assert unrelated.read_bytes() == DATA


@pytest.mark.parametrize("failure", ["sync-file", "rename", "sync-directory", "concurrent"])
def test_publication_failure_preserves_previous_ciphertext_and_foreign_replacement(vault, monkeypatch, failure):
    key = vault.create(SECRET)
    stamp = vault.save(key, DATA, None)
    path = vault.folder / storage._SLOT
    original = path.read_bytes()
    real_sync = os.fsync

    def sync(fd):
        directory = stat.S_ISDIR(os.fstat(fd).st_mode)
        if failure == "concurrent":
            path.write_bytes(b"unrelated change")
        if failure == ("sync-directory" if directory else "sync-file"):
            raise OSError("disk full")
        real_sync(fd)

    def reject(*args, **kwargs):
        raise OSError("rename failed")

    monkeypatch.setattr(os, "fsync", sync)
    if failure == "rename":
        monkeypatch.setattr(os, "replace", reject)
    with pytest.raises(VaultError):
        vault.save(key, b"new secret exercise", stamp)
    assert path.read_bytes() == (b"unrelated change" if failure == "concurrent" else original)
    assert not (vault.folder / storage._STAGE).exists()
    if failure != "concurrent":
        assert vault.unlock(SECRET, vault.status())[1] == DATA
