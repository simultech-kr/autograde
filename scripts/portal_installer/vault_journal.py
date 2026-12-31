"""An independent, append-only-by-convention ledger and bounded local workspace."""
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import stat

if __package__:
    from . import emergency as e, vault_storage as store
else:
    import emergency as e
    import vault_storage as store

require = e.require
SNAPSHOT = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
KEYS = ("archive_sha256", "source_sha256", "closure_sha256", "report_sha256")
SCHEMA = "autograde.vault.receipt.v1"


def private(folder):
    require(folder.is_absolute() and folder.resolve(strict=True) == folder and folder.is_dir()
            and stat.S_IMODE(folder.stat().st_mode) == 0o700 and folder.stat().st_uid == os.getuid(), "layout")


def write(path, item, *, replace=False):
    """Never replace a generation or a configuration. Only the attempt pointer can rotate."""
    with e.reports.directory(path) as (fd, name):
        if replace:
            require(name == "attempt.json", "work")
            if name in os.listdir(fd):
                e.reports.read_private((fd, name))
            temp = ".attempt-" + secrets.token_hex(16)
            e.reports.write_new((fd, temp), e.reports.encode(item))
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)
        else:
            e.reports.write_new((fd, name), e.reports.encode(item))


def safe_devices(cfg, *, registering=False):
    paths = (cfg.storage, cfg.ledger)
    local = cfg.home.parent if registering else cfg.home
    if not registering:
        private(local)
    for p in paths:
        private(p)
        require(os.access(p, os.W_OK | os.X_OK) and not os.statvfs(p).f_flag & os.ST_RDONLY, "storage")
        require(all(not a.is_relative_to(b) and not b.is_relative_to(a)
                    for a, b in ((p, cfg.home), (p, cfg.root))), "storage")
    require(not cfg.ledger.is_relative_to(cfg.storage) and not cfg.storage.is_relative_to(cfg.ledger)
            and len({p.stat().st_dev for p in paths}) == 2
            and {p.stat().st_dev for p in paths}.isdisjoint(
                (p.stat().st_dev for p in (local, cfg.root, Path("/")))), "storage")


def available(cfg):
    """Detect the common unmount, replacement and out-of-space cases before stopping a live service."""
    safe_devices(cfg)
    store.validate(cfg.storage, cfg.root, cfg.store_id)
    store.validate(cfg.ledger, cfg.root, cfg.ledger_id)
    require(not os.path.lexists(cfg.home / "pending"), "work")
    total = 0
    for folder, dirs, files, fd in os.fwalk(cfg.root / "data", follow_symlinks=False,
                                             onerror=lambda exc: fail_layout()):
        for name in dirs + files:
            try:
                meta = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                continue  # SQLite transient files while the portal is running.
            require(stat.S_ISDIR(meta.st_mode) or stat.S_ISREG(meta.st_mode), "layout")
            total += meta.st_size
    for folder, needed in ((cfg.home, 3 * total + (64 << 20)), (Path("/tmp"), total + (64 << 20)),
                           (cfg.storage, total + (8 << 20)),
                           (cfg.ledger, 1 << 20)):
        require(shutil.disk_usage(folder).free >= needed, "capacity")


def fail_layout():
    raise e.base.Stop("layout")


def idle(root):
    """Refuse to interrupt an official submission which is still awaiting grading."""
    path = root / "data" / "state.sqlite3"
    require(path.resolve(strict=True) == path and path.is_file(), "layout")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        require(not db.execute("SELECT 1 FROM bundle_submission_requests "
                               "WHERE state IN ('received','accepted','queued','running') LIMIT 1").fetchone(),
                "queued")
    finally:
        db.close()


def receipt(record, pin, store_id):
    return dict(schema=SCHEMA, release=e.RELEASE, store_id=store_id, snapshot_id=record["snapshot_id"],
                created_at=record["created_at"], report_sha256=pin, edition=record["edition"], cpu=record["cpu"],
                **{k: record[k] for k in KEYS[:-1]}, production_approved=False)


def latest(cfg):
    """Only the newest generation is eligible. Never fall back past a missing or damaged one."""
    safe_devices(cfg)
    with store.mounted(cfg.ledger, cfg.root, cfg.ledger_id) as (fd, current), \
            store.mounted(cfg.storage, cfg.root, cfg.store_id) as (vf, unchanged):
        names = set(os.listdir(fd)) - {store.MARKER}
        ids = set(os.listdir(vf)) - {store.MARKER}
        require(all(SNAPSHOT.fullmatch(name) for name in ids)
                and names == {name + ".json" for name in ids}, "ledger")
        if not ids:
            return None
        newest = max(ids)
        require(sum(key[:16] == newest[:16] for key in ids) == 1, "clock")
        target = (fd, newest + ".json")
        raw = e.reports.read_private(target)
        row = json.loads(raw)
        require(type(row) is dict and row.get("snapshot_id") == newest and e.pin(row.get("report_sha256"))
                and row.get("store_id") == cfg.store_id and raw == e.reports.encode(row), "ledger")
        current()
        unchanged()
        return row


def inspect(cfg, row):
    require(row is not None, "missing")
    record = store.verify(cfg.storage, cfg.root, cfg.store_id, row["snapshot_id"], row["report_sha256"])
    expected = receipt(record, row["report_sha256"], cfg.store_id)
    e.exact(row, expected, "ledger")
    e.exact(latest(cfg), row, "changed")
    return expected


def commit(cfg, archive, work, reserve):
    """Commit the data first. A failed ledger write never yields a successful backup."""
    prior = latest(cfg)
    ident = reserve["snapshot_id"]
    require(SNAPSHOT.fullmatch(ident) and (not prior or prior["snapshot_id"][:16] < ident[:16]), "clock")
    store.publish(cfg.storage, cfg.root, cfg.store_id, archive, work, reserve)
    saved = store.verify(cfg.storage, cfg.root, cfg.store_id, ident, reserve["report_sha256"])
    row = receipt(saved, reserve["report_sha256"], cfg.store_id)
    require(all(row[k] == reserve[k] for k in (*KEYS, "snapshot_id", "created_at")), "copy")
    with store.mounted(cfg.ledger, cfg.root, cfg.ledger_id) as (fd, current):
        current()
        e.reports.write_new((fd, ident + ".json"), e.reports.encode(row))
    e.exact(latest(cfg), row, "ledger")
    return row


def retire(work, archive, row, owner):
    """Remove precisely the four verified, unlinked local staging files, never a recursive tree."""
    files = {archive.name: row["archive_sha256"], "reserve.json": row["report_sha256"],
             "source.json": row["source_sha256"], "closure.json": row["closure_sha256"]}
    require(archive == work / ("autograde-backup-" + row["snapshot_id"] + ".tar.gz"), "work")
    with e.reports.directory(work / archive.name) as (fd, _):
        def anchored():
            require(os.path.samestat(os.fstat(fd), owner) and os.path.samestat(work.lstat(), owner)
                    and work.resolve(strict=True) == work, "work")

        anchored()
        require(set(os.listdir(fd)) == set(files), "work")
        before = {name: e.base.stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) for name in files}
        for name, pin in files.items():
            require(e.base.read_file(work / name) == pin, "changed")
        for name in files:
            anchored()
            require(before[name] == e.base.stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)), "changed")
        for name in files:
            anchored()
            require(before[name] == e.base.stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)), "changed")
            os.unlink(name, dir_fd=fd)
        os.fsync(fd)
        anchored()
        work.rmdir()
