"""Local change detection during issuance of an offline final-backup receipt.

The caller owns the installation and supervisor locks and performs the full
.61 source/backup comparison. The stamp is for this process only. Never
serialize it as independent proof of freshness after the source has gone.
"""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tarfile
from tempfile import TemporaryDirectory

from scripts.delivery_signature.verify import _regular


_IDENTITY = "instructor-identities.sqlite3"
_DATABASES = ("state.sqlite3", _IDENTITY)
_SIDECARS = {name + suffix for name in _DATABASES for suffix in ("-wal", "-journal", "-shm")}
_MARKER = ".operations/backup-status.json"
_BAD = "Stopped source or final backup could not be confirmed"


def _need(value):
    if not value:
        raise ValueError(_BAD)


def _unique(pairs):
    row = dict(pairs)
    _need(len(row) == len(pairs))
    return row


def _marker(path, sid):
    with _regular(path) as (stream, size):
        _need(0 < size <= 8192)
        raw = stream.read(size + 1)
        _need(len(raw) == size)
    row = json.loads(raw, object_pairs_hook=_unique)
    _need(type(row) is dict and row["status"] == "verified" and row["error_code"] is None
          and row["snapshot_id"] == sid and re.fullmatch(r"empty|[0-9a-f]{64}", row["closure_stamp"]))
    success, attempted = (datetime.fromisoformat(row[key]) for key in ("last_success_at", "attempted_at"))
    _need(success <= attempted <= datetime.now(timezone.utc))
    return sha256(raw).digest()


def _info(info, *, folder=False, private=False):
    _need(info.st_uid == os.geteuid() and (not private or not info.st_mode & 0o077))
    if folder:
        _need(stat.S_ISDIR(info.st_mode))
        # A read-only SQLite connection can create empty WAL/SHM sidecars.
        return info.st_dev, info.st_ino, info.st_mode
    _need(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _fail(_):
    raise ValueError(_BAD)


def _inventory(data):
    import fcntl

    result = sha256()
    pending = {".": _info(data.lstat(), folder=True, private=True)}
    for folder, dirs, files, fd in os.fwalk(data, onerror=_fail, follow_symlinks=False):
        parent = Path(folder).relative_to(data)
        identity = _info(os.fstat(fd), folder=True)
        _need(pending.pop(str(parent)) == identity)
        result.update(os.fsencode(parent) + b"\0" + repr(identity).encode() + b"\0")
        dirs.sort()
        for name in dirs:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            pending[str(parent / name)] = _info(info, folder=True)
        for name in sorted(files):
            rel = str(parent / name)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            stamp = _info(info, private=rel == _MARKER)
            if rel in _DATABASES:
                _need(info.st_size > 0)
            if rel in _SIDECARS:
                _need(rel.endswith("-shm") or not info.st_size)
                continue
            if re.fullmatch(r"\.autograde-platform-service-[a-f0-9]{32}\.lock", rel):
                # Independent CLI writers use these locks even if the supervisor is stopped.
                with _regular(data / rel) as (stream, _):
                    fcntl.flock(stream.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    _need(stamp == _info(os.fstat(stream.fileno())))
            result.update(os.fsencode(rel) + b"\0" + repr(stamp).encode() + b"\0")
        if parent == Path("."):
            _need(all(db in files for db in _DATABASES))
    _need(not pending)
    return result.digest()


def capture(root: Path, sid: str, digest: str):
    """Bracket the complete comparison with two equal private stamps."""
    try:
        _need(root.is_absolute() and root.resolve(strict=True) == root
              and re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", sid)
              and re.fullmatch(r"[0-9a-f]{64}", digest))
        dirs = tuple(_info(path.lstat(), folder=True, private=True)
                     for path in (root, root / "run", root / "data"))
        _need(not any(os.path.lexists(root / "run" / name) for name in ("control.sock", "upgrade.json")))
        fixed = tuple(_info((root / name).lstat(), private=True) for name in
                      ("installation.json", "run/supervisor.lock", "deployment.json", "pilot.csv"))
        marker = root / "data" / _MARKER
        status = _marker(marker, sid)
        inventory = _inventory(root / "data")
        _need(status == _marker(marker, sid))
        return sid, digest, dirs, fixed, status, inventory
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RuntimeError):
        raise ValueError(_BAD) from None


def _counters(db):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    _need(db.execute("PRAGMA application_id").fetchone() == (0x41474944,)
          and db.execute("PRAGMA user_version").fetchone() == (1,))
    for key, counter in db.execute("SELECT user_id,last_counter FROM instructor_mfa ORDER BY user_id"):
        _need(type(key) is str and key and type(counter) is int and counter >= -1)
        yield key, counter


def compare_counters(root: Path, archive: Path, digest: str):
    """Compare stored MFA replay counters, including those merged only in a live-copy rehearsal."""
    try:
        source = root / "data" / _IDENTITY
        with _regular(source), _regular(archive) as (stream, size), TemporaryDirectory() as tmp:
            _need(size and file_digest(stream, "sha256").hexdigest() == digest)
            stream.seek(0)
            copy = Path(tmp).resolve() / _IDENTITY
            with tarfile.open(fileobj=stream, mode="r|gz") as package:
                for entry in package:
                    if entry.name == "data/" + _IDENTITY:
                        _need(entry.isfile() and 0 < entry.size <= 128 << 30)
                        with package.extractfile(entry) as raw, copy.open("xb") as output:
                            shutil.copyfileobj(raw, output, length=1 << 20)
                        _need(copy.stat().st_size == entry.size)
                        break
                else:
                    raise ValueError(_BAD)
            for suffix in ("-wal", "-journal"):
                sidecar = source.with_name(source.name + suffix)
                if os.path.lexists(sidecar):
                    info = sidecar.lstat()
                    _info(info)
                    _need(info.st_size == 0)
            with (closing(sqlite3.connect(copy.as_uri() + "?mode=ro&immutable=1", uri=True)) as saved,
                  closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as live):
                for a, b in zip_longest(_counters(saved), _counters(live)):
                    _need(a == b)
    except (OSError, ValueError, TypeError, EOFError, sqlite3.Error, tarfile.TarError, RuntimeError):
        raise ValueError(_BAD) from None
