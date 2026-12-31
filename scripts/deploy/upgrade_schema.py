"""Rehearse a single reviewed 27 -> 28 or 28 -> 29 migration with the new installed Python.

The external deployment process holds the offline locks and verifies the full
backup before and after the switch. Only a private clone is opened for writing.
No student data, paths or SQLite exceptions are part of the operator protocol.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile


_REVIEWED = {
    28: ("b27b88c107e9219cdfc69495db19cc3fc6736a78ca1d6311a695df22b29ca01c", "submission_guidance"),
    29: ("2ac9ae5eb45f5c35dcefd35b6f2f3f1b6f75c732dd325490e6afaf14d85f5d4e", "bundle_student_deadline_changes"),
}
_HISTORY = "platform_schema_migrations"
_PARENTS = {"admin_courses", "bundle_assignment_releases", "bundle_submission_receipts", "platform_students"}


def _require(condition):
    if not condition:
        raise ValueError("schema_rehearsal_failed")


def _stamp(path, *, folder=False):
    info = path.lstat()
    _require(info.st_uid == os.getuid() and not info.st_mode & 0o077)
    _require(stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size


def _source_state(path):
    _require(path.resolve(strict=True) == path)
    folder = _stamp(path.parent, folder=True)
    source = _stamp(path)
    _require(source[-1] > 0)
    sidecars = []
    for suffix in ("-wal", "-journal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if os.path.lexists(sidecar):
            info = _stamp(sidecar)
            _require(info[-1] == 0)
            sidecars.append((suffix, info))
    return folder, source, sidecars


def _schema(db):
    return {(kind, name): (owner, sql) for kind, name, owner, sql in
            db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master")}


def _inspect(db, version):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    _require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",))
    _require(db.execute("PRAGMA foreign_key_check").fetchone() is None)
    history = db.execute("SELECT version, applied_at FROM platform_schema_migrations ORDER BY version")
    for i, row in zip(range(1, version + 1), history, strict=True):
        _require(type(row[0]) is int and row[0] == i and isinstance(row[1], str) and row[1])
    return _schema(db)


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _scan(db, name, previous):
    # Keep the actual hidden rowid, even for a table with a column called
    # "rowid". In WITHOUT ROWID tables the primary key itself is the identity.
    kind, without = db.execute(
        "SELECT type, wr FROM pragma_table_list WHERE schema='main' AND name=?", (name,)
    ).fetchone()
    _require(kind == "table")
    table = _quote(name)
    columns = list(db.execute(f"PRAGMA table_xinfo({table})"))
    if without:
        order = ",".join(_quote(c[1]) for c in sorted(columns, key=lambda c: c[5]) if c[5])
        _require(order)
        fields = "*"
    else:
        reserved = {c[1].lower() for c in columns}
        order = next(alias for alias in ("rowid", "_rowid_", "oid") if alias not in reserved)
        fields = order + ", *"
    # The only permitted new record in an existing table is checked separately.
    where = f" WHERE version <= {previous}" if name == _HISTORY else ""
    return db.execute(f"SELECT {fields} FROM {table}{where} ORDER BY {order}")


def _compare(source, rehearsal, objects, previous):
    # Stream a pair of rows at a time, including BLOB bytes and sqlite_sequence.
    # SQLite treats 1 and 1.0 as equal. Their stored types must also survive.
    for kind, name in objects:
        if kind != "table":
            continue
        for before, after in zip(_scan(source, name, previous), _scan(rehearsal, name, previous), strict=True):
            _require(before == after)
            for x, y in zip(before, after, strict=True):
                _require(type(x) is type(y))
                if type(x) is float:
                    _require(x.hex() == y.hex())


def verify(root):
    # Import inside the protocol boundary so a broken installation fails closed.
    from autograde.platform_state import PlatformStateStore, _MIGRATIONS

    _require(root.is_absolute() and root.resolve(strict=True) == root)
    _stamp(root, folder=True)
    path = root / "data/state.sqlite3"
    before = _source_state(path)
    target = max(_MIGRATIONS)
    previous = target - 1
    pin, table = _REVIEWED[target]
    sql = _MIGRATIONS[target]
    _require(hashlib.sha256(sql.encode()).hexdigest() == pin)
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(sql)
        added = _schema(reference)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
        original = _inspect(source, previous)
        _require(all(("table", name) in original for name in _PARENTS))
        if previous == 28:
            _require(("table", "submission_guidance") in original)
            _require(("table", "platform_enrollments") in original)
        _require(original.keys().isdisjoint(added))
        with tempfile.TemporaryDirectory(prefix=".verify-schema-", dir=root) as work:
            clone = Path(work) / "state.sqlite3"
            with closing(sqlite3.connect(clone)) as copy:
                source.backup(copy)
            applied = None
            for _ in range(2):
                # Exercise the same migration and subsequent restart as production.
                store = PlatformStateStore(clone)
                _require(store.schema_version() == target)
                with closing(sqlite3.connect(clone)) as restored:
                    _require(_inspect(restored, target) == original | added)
                    _require(restored.execute(f"SELECT 1 FROM {_quote(table)} LIMIT 1").fetchone() is None)
                    stamp = restored.execute(
                        "SELECT * FROM platform_schema_migrations WHERE version=?", (target,)
                    ).fetchone()
                    _require(applied is None or stamp == applied)
                    applied = stamp
                    _compare(source, restored, original, previous)
    _require(before == _source_state(path))
    return previous, target


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    try:
        _require(len(args) == 2 and args[0] == "--root")
        previous, target = verify(Path(args[1]))
    except Exception:
        print('{"verified":false,"code":"schema_rehearsal_failed"}')
        return 1
    print(json.dumps(dict(verified=True, from_schema=previous, to_schema=target, data_changed=False), separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
