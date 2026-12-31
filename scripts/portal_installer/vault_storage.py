"""Private, atomic generations on an institution-provided mounted filesystem.

The mount marker detects missing or wrong media. Authenticity and recency
depend on the independently retained reserve digest, never on the marker.
"""
from contextlib import contextmanager, ExitStack
import ctypes
from datetime import datetime, timezone
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import stat
import sys
from types import SimpleNamespace

if __package__:
    from . import emergency as e
else:
    import emergency as e


MARKER = ".autograde-store"
ARCHIVE = "archive.tar.gz"
LIMITS = {ARCHIVE: None, "reserve.json": 8192, "source.json": 8192, "closure.json": 4 << 20}


@contextmanager
def _errors(code):
    """A caller may log the result. Never forward paths, IDs or OS messages."""
    try:
        yield
    except OSError as exc:
        raise e.base.Stop("capacity" if exc.errno in (errno.EDQUOT, errno.ENOSPC) else code) from None
    except e.base.Stop as exc:
        raise e.base.Stop(str(exc) if str(exc) in ("storage", "copy", "capacity") else code) from None
    except (e.reports.Problem, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
        raise e.base.Stop(code) from None


def _separate(root, device):
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return device not in {root.stat().st_dev, home.stat().st_dev, Path("/").stat().st_dev}


def _same(fd, folder, code):
    meta = os.fstat(fd)
    e.require(folder.resolve(strict=True) == folder and os.path.samestat(meta, folder.lstat())
              and stat.S_IMODE(meta.st_mode) == 0o700 and meta.st_uid == os.getuid(), code)


def _file(fd, name, limit=None, code="copy"):
    meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
    e.require(stat.S_ISREG(meta.st_mode) and stat.S_IMODE(meta.st_mode) == 0o600
              and meta.st_uid == os.getuid() and meta.st_nlink == 1 and meta.st_dev == os.fstat(fd).st_dev
              and meta.st_size > 0 and (limit is None or meta.st_size <= limit), code)
    return meta


@contextmanager
def mounted(storage, root, store_id, *, new=False):
    """Yield an open private storage directory and a check for media replacement."""
    with ExitStack() as stack:
        with _errors("storage"):
            target = stack.enter_context(e.reports.directory(storage / MARKER))
            fd, _ = target
            e.require(os.getuid() == os.geteuid() != 0 and type(store_id) is str
                      and re.fullmatch("[a-f0-9]{32}", store_id)
                      and root.resolve(strict=True) == root and root.is_dir()
                      and not storage.is_relative_to(root) and not root.is_relative_to(storage)
                      and _separate(root, os.fstat(fd).st_dev), "storage")
            _same(fd, storage, "storage")
            raw = f"autograde.vault.v1 {store_id}\n".encode("ascii")
            if new:
                e.require(not os.listdir(fd), "storage")
                e.reports.write_new(target, raw)
                e.require(os.listdir(fd) == [MARKER], "storage")
            first = e.base.stamp(_file(fd, MARKER, len(raw), "storage"))

        def current():
            with _errors("storage"):
                _same(fd, storage, "storage")
                e.require(e.base.stamp(_file(fd, MARKER, len(raw), "storage")) == first
                          and e.reports.read_private(target) == raw, "storage")

        current()
        yield fd, current
        current()


def initialize(storage, root, store_id):
    with mounted(storage, root, store_id, new=True):
        pass


def validate(storage, root, store_id):
    with mounted(storage, root, store_id):
        pass


def _snapshot(value):
    e.require(type(value) is str and re.fullmatch("[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", value), "copy")
    return datetime.strptime(value[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)


def _stream(fd, name, expected, output=None):
    """Read at most the checked length, including when an input grows."""
    meta = _file(fd, name)
    before = e.base.stamp(meta)
    digest = sha256()
    with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as src:
        e.require(before == e.base.stamp(os.fstat(src.fileno())), "copy")
        remaining = meta.st_size
        while remaining:
            block = src.read(min(1 << 20, remaining))
            e.require(block, "copy")
            if output is not None:
                e.require(output.write(block) == len(block), "copy")
            digest.update(block)
            remaining -= len(block)
        e.require(digest.hexdigest() == expected and before == e.base.stamp(os.fstat(src.fileno()))
                  == e.base.stamp(_file(fd, name)), "copy")


def _inventory(fd):
    e.require(set(os.listdir(fd)) == set(LIMITS), "copy")
    return {key: e.base.stamp(_file(fd, key, limit)) for key, limit in LIMITS.items()}


def _receipts(folder, snapshot_id, reserve_sha256):
    record = e.receipt(folder, "reserve.json", reserve_sha256, "copy")
    e.require(record["snapshot_id"] == snapshot_id and type(record["created_at"]) is str
              and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                               r"(?:\.[0-9]{1,6})?(?:Z|\+00:00)", record["created_at"])
              and _snapshot(snapshot_id) <= datetime.fromisoformat(record["created_at"]) <= datetime.now(timezone.utc)
              and all(e.pin(record[k]) for k in ("archive_sha256", "source_sha256", "closure_sha256")), "copy")
    doc = e.source(SimpleNamespace(vault=folder, sha256=record["archive_sha256"],
                                   source_sha256=record["source_sha256"]))
    original = doc["transfer"]["origin"]
    expected = e.record("reserve", doc, record, record["source_sha256"], record["closure_sha256"],
                        original, record["source_sha256"])
    e.exact(record, expected, "copy")
    # Rehearsal checks the keyed closure tags. The storage check has no server keys.
    raw = e.private_file(folder / "closure.json", LIMITS["closure.json"], "copy")
    e.require(e.digest(raw) == record["closure_sha256"], "copy")
    ledger = json.loads(raw)
    e.require(type(ledger) is dict and set(ledger) == {"schema", "events", "tag"}
              and ledger["schema"] == "autograde-closure-history-v1" and e.pin(ledger["tag"])
              and type(ledger["events"]) is dict and all(
                  e.pin(key) and type(item) is list and len(item) == 2
                  and item[0] in ("archived", "deleted") and e.pin(item[1])
                  for key, item in ledger["events"].items()) and raw == e.reports.encode(ledger), "copy")
    return record


def _check(fd, folder, snapshot_id, reserve_sha256):
    _same(fd, folder, "copy")
    entries = _inventory(fd)
    record = _receipts(folder, snapshot_id, reserve_sha256)
    _stream(fd, ARCHIVE, record["archive_sha256"])
    _same(fd, folder, "copy")
    e.require(entries == _inventory(fd), "copy")
    return record, entries


@contextmanager
def _generation(parent, name):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        e.require(os.fstat(parent).st_dev == os.fstat(fd).st_dev, "copy")
        yield fd
    finally:
        os.close(fd)


def verify(storage, root, store_id, snapshot_id, reserve_sha256):
    with mounted(storage, root, store_id) as (parent, _), _errors("copy"):
        _snapshot(snapshot_id)
        e.require(e.pin(reserve_sha256), "copy")
        with _generation(parent, snapshot_id) as fd:
            return _check(fd, storage / snapshot_id, snapshot_id, reserve_sha256)[0]


def _commit(parent, stage, snapshot_id):
    # os.rename can overwrite an unrelated empty directory created mid-copy.
    libc = ctypes.CDLL(None, use_errno=True)
    args = (parent, os.fsencode(stage), parent, os.fsencode(snapshot_id))
    if sys.platform == "linux" and hasattr(libc, "renameat2"):
        status = libc.renameat2(*args, 1)  # RENAME_NOREPLACE
    elif sys.platform == "darwin" and hasattr(libc, "renameatx_np"):
        status = libc.renameatx_np(*args, 4)  # RENAME_EXCL
    else:
        raise e.base.Stop("storage")
    if status:
        raise OSError(ctypes.get_errno(), "copy")
    os.fsync(parent)


def publish(storage, root, store_id, archive, vault, reserve):
    """Keep previous generations and failed staging directories for inspection."""
    with mounted(storage, root, store_id) as (parent, current), _errors("copy"), \
            e.reports.directory(archive) as (source, name), e.reports.directory(vault / "reserve.json") as (local, _):
        snapshot_id, pin = reserve["snapshot_id"], reserve["report_sha256"]
        _snapshot(snapshot_id)
        e.require(reserve["ok"] is True and reserve["phase"] == "reserve" and e.pin(pin)
                  and not storage.is_relative_to(vault) and not vault.is_relative_to(storage)
                  and not archive.is_relative_to(storage), "copy")
        _same(source, archive.parent, "copy")
        _same(local, vault, "copy")
        e.reports.unused((parent, snapshot_id))
        files = {k: (source, name) if k == ARCHIVE else (local, k) for k in LIMITS}
        pins = {ARCHIVE: reserve["archive_sha256"], "reserve.json": pin, "source.json": reserve["source_sha256"],
                "closure.json": reserve["closure_sha256"]}
        e.require(all(map(e.pin, pins.values())), "copy")
        originals = {k: _file(*pair, LIMITS[k]) for k, pair in files.items()}
        space = os.fstatvfs(parent)
        e.require(space.f_bavail * space.f_frsize >= sum(s.st_size for s in originals.values()) + 65536, "capacity")
        stage = ".pending-" + secrets.token_hex(16)
        os.mkdir(stage, 0o700, dir_fd=parent)
        with _generation(parent, stage) as fd:
            _same(fd, storage / stage, "copy")
            for key, pair in files.items():
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
                with os.fdopen(os.open(key, flags, 0o600, dir_fd=fd), "wb") as dest:
                    _stream(*pair, pins[key], output=dest)
                    dest.flush()
                    os.fsync(dest.fileno())
            os.fsync(fd)
            _, copied = _check(fd, storage / stage, snapshot_id, pin)
            _same(source, archive.parent, "copy")
            _same(local, vault, "copy")
            for key, meta in originals.items():
                e.require(e.base.stamp(_file(*files[key])) == e.base.stamp(meta), "copy")
            current()
            _same(fd, storage / stage, "copy")
            _commit(parent, stage, snapshot_id)
            _same(fd, storage / snapshot_id, "copy")
            e.require(_inventory(fd) == copied, "copy")
