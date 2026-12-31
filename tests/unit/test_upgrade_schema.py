"""An offline rehearsal can only migrate a throwaway copy of a complete v27 or v28 DB."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import runpy
import sqlite3

import pytest

from autograde import platform_state


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/deploy/upgrade_schema.py"
main = runpy.run_path(str(SCRIPT))["main"]


@pytest.fixture(params=[28, 29], ids=["guidance", "individual-deadlines"])
def target(request, monkeypatch):
    # The rehearsal reads only the migrations available to the target binary.
    version = request.param
    if version == 28:
        monkeypatch.delitem(platform_state._MIGRATIONS, 29)
        monkeypatch.setattr(platform_state, "_LATEST_SCHEMA_VERSION", 28)
    return version


@pytest.fixture
def campus(tmp_path, monkeypatch, target):
    root = tmp_path.resolve() / "private-school"
    root.mkdir(mode=0o700)
    with monkeypatch.context() as patch:
        patch.setattr(platform_state, "_LATEST_SCHEMA_VERSION", target - 1)
        store = platform_state.PlatformStateStore(root / "data/state.sqlite3")
    with closing(sqlite3.connect(store.database)) as db:
        db.executescript("""
            CREATE TABLE "private work" (student TEXT, answer BLOB, mark);
            INSERT INTO "private work" (rowid, student, answer, mark)
              VALUES (8,'private-user',X'00FFAA',5), (10,'private-user',NULL,5.5);
            CREATE TABLE "key""table" (id INTEGER, branch TEXT, note TEXT,
              PRIMARY KEY (branch DESC, id)) WITHOUT ROWID;
            INSERT INTO "key""table" VALUES (1,'lab','private-note'),(2,'home','second');
            CREATE TABLE alternate(rowid TEXT, value INTEGER);
            INSERT INTO alternate VALUES ('explicit', 1);
            CREATE TABLE numbered(id INTEGER PRIMARY KEY AUTOINCREMENT);
            INSERT INTO numbered VALUES (45);
            DELETE FROM numbered;
            CREATE INDEX idx_private ON "private work"(student);
            CREATE VIEW answers AS SELECT answer FROM "private work";
            CREATE TRIGGER retain AFTER DELETE ON "private work"
              BEGIN SELECT RAISE(ABORT, 'private-student'); END;
        """)
    return root


def _inventory(root):
    result = {}
    for path in root.rglob("*"):
        info = path.lstat()
        content = None
        if path.is_symlink():
            content = os.readlink(path)
        elif path.is_file():
            content = hashlib.sha256(path.read_bytes()).hexdigest()
        result[path] = info.st_ino, info.st_mtime_ns, info.st_mode, content
    return result


def _check(campus, capsys, success=False, args=None):
    before = _inventory(campus)
    result = main(["--root", str(campus)] if args is None else args)
    output = capsys.readouterr()
    assert _inventory(campus) == before
    assert not output.err
    if success:
        target = max(platform_state._MIGRATIONS)
        assert result == 0
        assert json.loads(output.out) == {
            "verified": True, "from_schema": target - 1, "to_schema": target, "data_changed": False,
        }
    else:
        assert result != 0
        assert output.out == '{"verified":false,"code":"schema_rehearsal_failed"}\n'


def test_rehearse_twice_preserves_live_records_and_migrates_only_private_copy(campus, capsys, monkeypatch, target):
    original = platform_state.PlatformStateStore.migrate
    calls = []

    def observe(self, **kwargs):
        assert self.database.parent.parent == campus
        assert self.database.parent != campus / "data"
        assert self.database.parent.stat().st_mode & 0o777 == 0o700
        calls.append(self.schema_version())
        return original(self, **kwargs)

    monkeypatch.setattr(platform_state.PlatformStateStore, "migrate", observe)
    for _ in range(2):
        _check(campus, capsys, success=True)
    assert calls == [target - 1, target] * 2


@pytest.mark.parametrize("mutation", [
    'UPDATE "private work" SET answer=X\'00FFAB\' WHERE rowid=8',
    'UPDATE "private work" SET mark=5.0 WHERE rowid=8',
    'UPDATE "private work" SET rowid=7 WHERE rowid=8',
    "UPDATE alternate SET _rowid_=99",
    'UPDATE "key""table" SET note=\'changed\' WHERE id=2',
    "UPDATE sqlite_sequence SET seq=44 WHERE name='numbered'",
    "UPDATE platform_schema_migrations SET applied_at='changed' WHERE version=1",
    "INSERT INTO alternate VALUES ('explicit',1)",
    "DROP VIEW answers",
    "DROP TRIGGER retain",
    "DROP INDEX idx_private",
    "CREATE TABLE injected (id)",
    "DROP TRIGGER trg_submission_guidance_receipt",
    "DROP INDEX idx_guidance_owner",
])
def test_even_single_row_type_key_shape_or_history_change_on_clone_fails(campus, capsys, monkeypatch, mutation):
    original = platform_state.PlatformStateStore.migrate

    def drift(self, **kwargs):
        version = original(self, **kwargs)
        assert self.database.parent != campus / "data"
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(mutation)
        return version

    monkeypatch.setattr(platform_state.PlatformStateStore, "migrate", drift)
    _check(campus, capsys)


def test_interrupted_clone_and_non_idempotent_restart_never_publish_or_keep_staging(campus, capsys, monkeypatch, target):
    original = platform_state.PlatformStateStore.migrate

    def broken(self, **kwargs):
        raise RuntimeError("private-user")

    monkeypatch.setattr(platform_state.PlatformStateStore, "migrate", broken)
    _check(campus, capsys)

    def second(self, **kwargs):
        prior = self.schema_version()
        version = original(self, **kwargs)
        if prior == target:
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute("UPDATE platform_schema_migrations SET applied_at='changed' WHERE version=?", (target,))
        return version

    monkeypatch.setattr(platform_state.PlatformStateStore, "migrate", second)
    _check(campus, capsys)


@pytest.mark.parametrize("ddl", [
    "DELETE FROM platform_schema_migrations WHERE version=27",
    "DELETE FROM platform_schema_migrations WHERE version=12",
    "INSERT INTO platform_schema_migrations VALUES(28, 'unexpected')",
    "CREATE TABLE submission_guidance(submission_id TEXT)",
    "CREATE TABLE stray(id REFERENCES numbered(id)); INSERT INTO stray VALUES (999)",
    "DROP TABLE bundle_submission_receipts",
    "CREATE TABLE ambiguous(rowid, _rowid_, oid)",
])
def test_rejects_incomplete_or_unverifiable_input(campus, capsys, ddl, target):
    if target == 29:
        ddl = ddl.replace("version=27", "version=28").replace("VALUES(28,", "VALUES(29,")
        ddl = ddl.replace("CREATE TABLE submission_guidance", "CREATE TABLE bundle_student_deadline_changes")
    with closing(sqlite3.connect(campus / "data/state.sqlite3")) as db:
        db.executescript(ddl)
    _check(campus, capsys)


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
@pytest.mark.parametrize("condition", ["not-empty", "symlink", "hardlink"])
def test_unsafe_sidecar_is_not_ignored(campus, capsys, suffix, condition):
    marker = campus / "data" / ("state.sqlite3" + suffix)
    if condition == "not-empty":
        marker.write_bytes(b"uncommitted")
        marker.chmod(0o600)
    else:
        target = campus.parent / "exterior"
        target.touch(mode=0o600)
        if condition == "symlink":
            marker.symlink_to(target)
        else:
            os.link(target, marker)
    _check(campus, capsys)


@pytest.mark.parametrize("condition", ["corrupt", "symlink", "hardlink", "public", "directory", "missing"])
def test_rejects_unknown_and_redirected_database(campus, capsys, condition):
    path = campus / "data/state.sqlite3"
    if condition == "corrupt":
        path.write_bytes(b"private-school")
    elif condition == "symlink":
        target = path.rename(campus.parent / "outside")
        path.symlink_to(target)
    elif condition == "hardlink":
        os.link(path, campus.parent / "other")
    elif condition == "public":
        path.chmod(0o644)
    elif condition == "directory":
        folder = path.parent
        target = folder.rename(campus.parent / "outside")
        folder.symlink_to(target, target_is_directory=True)
    else:
        path.unlink()
    _check(campus, capsys)


def test_only_reviewed_migration_and_exact_invocation_allowed(campus, capsys, monkeypatch, target):
    alias = campus.parent / "alias"
    alias.symlink_to(campus, target_is_directory=True)
    for argv in ([], ["--root", str(alias)], ["--root", "."], ["--root", str(campus), "--other"]):
        _check(campus, capsys, args=argv)
    monkeypatch.setitem(platform_state._MIGRATIONS, target, platform_state._MIGRATIONS[target] + "\n")
    _check(campus, capsys)
