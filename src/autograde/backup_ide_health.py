"""Bounded live comparisons against the IDE histories in the verified backup.

The status file holds two installation-bound summaries. This is an operator
warning only. Git objects, archives and VSIX payloads are verified offline.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from time import monotonic

from .backup_checkpoints import _empty_owner, _read, _stamp, _versions
from .backup_extensions import _history
from .backup_integrity import _tables
from .platform_bundle import BundleError


MAX_OWNERS = 2_000
MAX_BYTES = 32 << 20
MAX_EVENTS = 50_000
SCAN_SECONDS = .35
_EMPTY = sha256().hexdigest()
_UNKNOWN = {"checkpoints": "unknown", "extensions": "unknown"}
_ERRORS = (BundleError, sqlite3.Error, OSError, TypeError, ValueError, IndexError, KeyError,
           OverflowError, RecursionError)


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def _guard(condition):
    if not condition:
        raise ValueError("IDE inventory unavailable")


def _extension_digest(db):
    digest = sha256()
    end = monotonic() + SCAN_SECONDS
    total = 0
    for number, row in enumerate(_history(db, _tables(db)), 1):
        data = _encoded(row)
        total += len(data)
        _guard(number <= MAX_EVENTS and len(data) <= 16384 and total <= MAX_BYTES)
        digest.update(data + b"\n")
        if number % 128 == 0:
            _guard(monotonic() <= end)
    _guard(monotonic() <= end)
    return digest.hexdigest()


@contextmanager
def _directory(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _file(parent, name):
    try:
        info = os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _guard(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return _stamp(info)


def _inventory(folder, end):
    """Collect change keys, not student files. Never traverse Git or archives."""
    entries = {}
    total = 0
    with os.scandir(folder) as stream:
        for entry in stream:
            _guard(len(entries) < MAX_OWNERS and monotonic() <= end)
            info = entry.stat(follow_symlinks=False)
            scoped = re.fullmatch("[a-f0-9]{64}", entry.name)
            if stat.S_ISREG(info.st_mode):
                # Legacy standalone files have no index. Read only small ones.
                _guard(not scoped and info.st_nlink == 1 and info.st_size <= 1 << 20)
                total += info.st_size
                entries[entry.name] = (_stamp(info),)
            else:
                _guard(scoped and stat.S_ISDIR(info.st_mode))
                with _directory(entry.name, folder) as owner:
                    _guard(os.path.samestat(info, os.fstat(owner)))
                    scope, index = _file(owner, "owner.json"), _file(owner, "index.json")
                    # Adding a file inside archives does not touch its parent.
                    # Compare the directory itself across both inventory passes.
                    try:
                        archives = os.stat("archives", dir_fd=owner, follow_symlinks=False)
                    except FileNotFoundError:
                        archive_stamp = None
                    else:
                        _guard(stat.S_ISDIR(archives.st_mode))
                        archive_stamp = _stamp(archives)
                total += (scope[-1] if scope else 0) + (index[-1] if index else 0)
                entries[entry.name] = (_stamp(info), scope, index, archive_stamp)
            _guard(total <= MAX_BYTES)
    return entries


def _version_digest(parent, name, key):
    if len(key) == 1:
        return sha256(_read(name, 1 << 20, dir_fd=parent)).digest()
    directory, scope, index, _ = key
    with _directory(name, parent) as owner:
        _guard(directory == _stamp(os.fstat(owner)))
        identity, versions = _versions(_read("owner.json", 4096, dir_fd=owner) if scope else None,
                                       _read("index.json", 1 << 20, dir_fd=owner) if index else None)
        if not versions:
            _empty_owner(owner)
            return None
        return sha256(_encoded([identity, versions])).digest()


def _checkpoint_digest(root, monitor):
    base = Path(root) / "state.sqlite3.learning-checkpoints"
    end = monotonic() + SCAN_SECONDS
    try:
        before = base.lstat()
    except FileNotFoundError:
        if monitor is not None:
            monitor.ide_files = {}
        return _EMPTY
    _guard(stat.S_ISDIR(before.st_mode))
    cache = monitor.ide_files if monitor is not None else {}
    updates = {}
    digest = sha256()
    with _directory(base) as folder:
        _guard(os.path.samestat(before, os.fstat(folder)))
        entries = _inventory(folder, end)
        for name, key in sorted(entries.items()):
            _guard(monotonic() <= end)
            # No student identifiers, paths or code are kept in the service cache.
            value = cache[key] if key in cache else _version_digest(folder, name, key)
            if value is not None:
                # Recheck empty owners on every observation, even when the
                # filesystem cannot distinguish two writes by timestamp.
                updates[key] = value
                digest.update(sha256(os.fsencode(name)).digest() + value)
        # The filesystem is independent of SQLite/WAL. Never report "same" on
        # a partial scan, a replaced directory or an index changed mid-read.
        _guard(entries == _inventory(folder, end) and _stamp(before) == _stamp(base.lstat()))
    _guard(monotonic() <= end)
    if monitor is not None:
        monitor.ide_files = updates
    return digest.hexdigest()


def _read_both(db, root, monitor=None):
    # Failure in either channel must not conceal a change in the other one.
    values = {}
    try:
        values["extensions"] = _extension_digest(db)
    except _ERRORS:
        values["extensions"] = None
    try:
        values["checkpoints"] = _checkpoint_digest(root, monitor)
    except _ERRORS:
        values["checkpoints"] = None
    return values


def _proof(kind, digest, binding):
    return sha256(_encoded(["ide-v1", kind, digest, binding])).hexdigest()


def ide_stamp(staged, data, identity, snapshot_id, created_at):
    """Only called after verification, on the same staged files that were packed."""
    binding = (identity, snapshot_id, created_at)
    values = _read_both(staged, data)
    return {name: [value, _proof(name, value, binding)] if value is not None else None
            for name, value in values.items()}


def changes(db, root, marker, identity, monitor=None):
    if identity is None:
        return _UNKNOWN.copy()
    values = _read_both(db, root, monitor)
    if "ide_stamp" not in marker and all(value == _EMPTY for value in values.values()):
        # An older status record with no live IDE activity has no comparison
        # to display. In particular, do not manufacture two "same" results.
        return None
    evidence = marker.get("ide_stamp")
    states = _UNKNOWN.copy()
    if not isinstance(evidence, dict):
        return states
    binding = (identity, marker.get("snapshot_id"), marker.get("last_success_at"))
    for kind, now in values.items():
        record = evidence.get(kind)
        if (now is not None and isinstance(record, list) and len(record) == 2
                and isinstance(record[0], str) and re.fullmatch("[0-9a-f]{64}", record[0])
                and record[1] == _proof(kind, record[0], binding)):
            states[kind] = "same" if now == record[0] else "changed"
    return states
