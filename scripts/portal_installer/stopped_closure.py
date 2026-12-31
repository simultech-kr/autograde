"""Read a stopped classroom's closure ledger without creating WAL or SHM files.

Only the offline recovery tool invokes this helper, under the verified installed
interpreter. The live CLI still reads committed WAL transactions normally.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import sys


def issue(paths, output):
    from autograde import closure_history as history
    from autograde.backup_integrity import _closures, _offline, _tables
    from autograde.operations_cli import credential_output

    # _offline checks links and rejects uncheckpointed WAL and hot journals
    # before using SQLite's immutable reader. The enclosing recovery command
    # checks the entire stopped source tree against its original receipt again.
    key = history._key(paths)
    with _offline(paths.database) as db:
        db.execute("BEGIN")
        tables = _tables(db)
        if not {"admin_courses", "admin_course_privacy_archives", "admin_course_deletions"} <= tables:
            raise ValueError("Missing course ledger")
        events = history._events(key, _closures(db, tables))
    record = {"schema": history._SCHEMA, "events": events}
    raw = history._encode({**record, "tag": history._tag(key, record)}) + b"\n"
    if len(raw) > history._MAX_BYTES:
        raise ValueError("Ledger is too large")
    with credential_output(output) as stream:
        stream.buffer.write(raw)
        stream.buffer.flush()
        os.fsync(stream.fileno())
    return dict(sha256=sha256(raw).hexdigest(), closures=len(events))


if __name__ == "__main__":
    from autograde.settings import AppPaths

    os.umask(0o077)
    path = Path(sys.argv[1])
    root = Path.cwd()
    if (not sys.flags.isolated or not sys.dont_write_bytecode or len(sys.argv) != 2
            or not path.is_absolute() or path.name != "closure.json" or path.resolve() != path
            or path.is_relative_to(root)):
        raise SystemExit(1)
    print(json.dumps(dict(ok=True, result=issue(AppPaths(root / "data"), path))))
