"""A submission can save schema reloads without retaining auth state or transactions."""
from pathlib import Path
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from autograde.platform_state import PlatformStateError, PlatformStateStore


def test_borrow_checks_private_paths_without_rewriting_existing_permissions(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    state = PlatformStateStore(folder / "state.db")
    calls = []
    chmod = Path.chmod

    def record(path, mode, **kwargs):
        calls.append((path, mode))
        return chmod(path, mode, **kwargs)

    with state.request_connections():
        monkeypatch.setattr(Path, "chmod", record)
        with state._connection():
            pass
        assert calls == []
        chmod(folder, 0o750)
        chmod(state.database, 0o640)
        with state._connection():
            assert stat.S_IMODE(folder.lstat().st_mode) == 0o700
            assert stat.S_IMODE(state.database.lstat().st_mode) == 0o600
        assert calls == [(folder, 0o700), (state.database, 0o600)]


def test_borrow_rejects_indirect_parent_even_when_database_inode_matches(tmp_path):
    folder, moved = tmp_path / "private", tmp_path / "renamed"
    state = PlatformStateStore(folder / "state.db")
    with state.request_connections():
        folder.rename(moved)
        try:
            folder.symlink_to(moved, target_is_directory=True)
            with pytest.raises(PlatformStateError, match="parent must not be a symlink"):
                with state._connection():
                    pytest.fail("followed a replacement parent")
        finally:
            folder.unlink(missing_ok=True)
            moved.rename(folder)


def test_schema_initialization_is_bounded_and_does_not_serialize_transactions(tmp_path, monkeypatch):
    state = PlatformStateStore(tmp_path / "state.db", busy_timeout_ms=0)
    with state._schema_lock, state._connection() as fallback:
        assert fallback.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert fallback.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert state._schema_lock.locked()
    with state._write():
        assert not state._schema_lock.locked()
    connect = sqlite3.connect

    class Failure(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "PRAGMA journal_mode = WAL":
                assert state._schema_lock.locked()
                raise sqlite3.OperationalError("initialization failed")
            return super().execute(sql, *args)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=Failure, **kw))
        with pytest.raises(sqlite3.OperationalError, match="initialization failed"):
            with state._connection():
                pytest.fail("accepted incomplete database initialization")
        assert not state._schema_lock.locked()
    with state._connection() as recovered:
        assert recovered.execute("SELECT 1").fetchone()[0] == 1


def test_submission_checks_see_fresh_commits_and_do_not_share_transactions(tmp_path):
    state = PlatformStateStore(tmp_path / "state.db")
    other = PlatformStateStore(state.database, initialize=False)
    with state.request_connections():
        with state._connection() as first:
            first.execute("CREATE TABLE probe (value TEXT)")
            first.execute("BEGIN IMMEDIATE")
            first.execute("INSERT INTO probe VALUES ('uncommitted')")
            with state._connection() as nested:
                assert nested is not first
                assert not nested.execute("SELECT * FROM probe").fetchall()
        with other._write() as writer:
            writer.execute("INSERT INTO probe VALUES ('changed')")
        with state._connection() as second:
            assert first is second and not second.in_transaction
            assert [row[0] for row in second.execute("SELECT * FROM probe")] == ["changed"]
            assert second.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        first.execute("SELECT 1")


def test_submission_error_releases_resources_and_thread_state(tmp_path):
    state = PlatformStateStore(tmp_path / "state.db")
    with pytest.raises(ValueError, match="bad archive"):
        with state.request_connections():
            with state._write() as first:
                first.execute("CREATE TABLE probe (v)")
                raise ValueError("bad archive")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        first.execute("SELECT 1")
    with state.request_connections():
        with state._connection() as next_request:
            assert next_request is not first
            assert not next_request.execute("SELECT 1 FROM sqlite_master WHERE name='probe'").fetchone()
        with pytest.raises(RuntimeError, match="nested"):
            with state.request_connections():
                pytest.fail("nested scope accepted")


def test_submission_threads_have_separate_connections(tmp_path):
    state = PlatformStateStore(tmp_path / "state.db")

    def get_connection():
        with state.request_connections(), state._connection() as second:
            assert second.execute("SELECT 1").fetchone()[0] == 1
            return second

    with state.request_connections():
        with state._connection() as first:
            pass
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(get_connection).result(timeout=5) is not first
        with state._connection() as again:
            assert again is first


def test_submission_rejects_replaced_database(tmp_path):
    state = PlatformStateStore(tmp_path / "state.db")
    with state.request_connections():
        original = tmp_path / "original.db"
        state.database.rename(original)
        try:
            state.database.touch()
            with pytest.raises(PlatformStateError, match="replaced"):
                with state._connection():
                    pytest.fail("borrowed stale database")
        finally:
            original.replace(state.database)


def test_submission_rejects_replacement_during_connection_setup(tmp_path, monkeypatch):
    state = PlatformStateStore(tmp_path / "state.db")
    open_connection = state._connection

    @contextmanager
    def replace_after_open():
        with open_connection() as connection:
            original = tmp_path / "original.db"
            state.database.rename(original)
            try:
                state.database.touch()
                yield connection
            finally:
                original.replace(state.database)

    monkeypatch.setattr(state, "_connection", replace_after_open)
    with pytest.raises(PlatformStateError, match="replaced"):
        with state.request_connections():
            pytest.fail("accepted an unrelated database identity")
