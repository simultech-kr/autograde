"""A submission can save schema reloads without retaining auth state or transactions."""
from pathlib import Path
import sqlite3
import stat
from time import monotonic
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

import autograde.platform_state as platform_state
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


sqlite_codes = pytest.mark.skipif(not hasattr(sqlite3, "SQLITE_BUSY"), reason="SQLite result codes require Python 3.11")


def _sqlite_error(code):
    error = sqlite3.OperationalError("synthetic failure")
    error.sqlite_errorcode = code
    return error


@sqlite_codes
@pytest.mark.parametrize("opening", [True, False])
@pytest.mark.parametrize("code", [5, 6, 261, 262])  # BUSY, LOCKED, BUSY_RECOVERY, LOCKED_SHAREDCACHE
def test_admission_retries_only_the_blocked_statement_and_restores_timeout(tmp_path, monkeypatch, opening, code):
    state = PlatformStateStore(tmp_path / "state.db", busy_timeout_ms=500)
    blocked = "PRAGMA journal_mode = WAL" if opening else "BEGIN IMMEDIATE"
    connect, attempts, sleeps = sqlite3.connect, [], []

    def wait(seconds):
        assert not state._schema_lock.locked()
        sleeps.append(seconds)

    class BusyTwice(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == blocked:
                assert state._schema_lock.locked() == opening
                assert not self.in_transaction
                attempts.append(super().execute("PRAGMA busy_timeout").fetchone()[0])
                if len(attempts) < 3:
                    raise _sqlite_error(code)
            return super().execute(sql, *args)

    monkeypatch.setattr(platform_state, "time", SimpleNamespace(monotonic=lambda: sum(sleeps), sleep=wait))
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=BusyTwice, **kw))
    with state.request_connections():
        with state._write() as db:
            assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 500
            db.execute("CREATE TABLE probe (id INTEGER PRIMARY KEY)")
            db.execute("INSERT INTO probe DEFAULT VALUES")
        with state._connection() as same:
            assert same is db and not same.in_transaction
            assert same.execute("SELECT COUNT(*) FROM probe").fetchone()[0] == 1
    assert len(sleeps) == 2 and len(attempts) == 3
    assert attempts[0] == 500 > attempts[1] > attempts[2] > 0


@sqlite_codes
def test_schema_gate_wait_reduces_sqlite_budget_and_failure_restores_timeout(tmp_path, monkeypatch):
    state = PlatformStateStore(tmp_path / "state.db", busy_timeout_ms=100)
    elapsed, attempts, released = [], [], []

    def acquire(*, timeout):
        assert timeout == pytest.approx(0.1)
        elapsed.append(0.095)
        return True

    class Busy(sqlite3.Connection):
        def execute(self, sql, *args):
            if sql == "PRAGMA journal_mode = WAL":
                attempts.append(super().execute("PRAGMA busy_timeout").fetchone()[0])
                raise _sqlite_error(sqlite3.SQLITE_BUSY)
            return super().execute(sql, *args)

    monkeypatch.setattr(state, "_schema_lock", SimpleNamespace(acquire=acquire, release=lambda: released.append(True)))
    clock = SimpleNamespace(monotonic=lambda: sum(elapsed), sleep=lambda _: pytest.fail("exceeded shared budget"))
    monkeypatch.setattr(platform_state, "time", clock)
    db = sqlite3.connect(state.database, timeout=0.1, factory=Busy)
    try:
        with pytest.raises(sqlite3.OperationalError) as failed:
            state._enter_sqlite(db, opening=True)
        assert failed.value.autograde_stage == "wal"
        assert released == [True] and attempts == [5]
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 100
    finally:
        db.close()


@sqlite_codes
@pytest.mark.parametrize(("code", "already_active"), [(10, False), (None, False), (5, True)])
def test_admission_does_not_retry_other_errors_or_an_active_transaction(tmp_path, monkeypatch, code, already_active):
    state = PlatformStateStore(tmp_path / "state.db")
    calls = []
    error = _sqlite_error(code)

    def fail(sql):
        calls.append(sql)
        raise error

    db = SimpleNamespace(execute=fail, in_transaction=already_active)
    clock = SimpleNamespace(monotonic=lambda: 0, sleep=lambda _: pytest.fail("unexpected retry"))
    monkeypatch.setattr(platform_state, "time", clock)
    with pytest.raises(sqlite3.OperationalError) as failed:
        state._enter_sqlite(db, opening=False)
    assert failed.value is error and calls == ["BEGIN IMMEDIATE"]


@sqlite_codes
@pytest.mark.parametrize("stage", ["body", "commit"])
def test_busy_after_admission_never_replays_body_or_uncertain_commit(tmp_path, monkeypatch, stage):
    state = PlatformStateStore(tmp_path / "state.db")
    with state._connection() as db:
        db.execute("CREATE TABLE probe (v TEXT)")
    connect, calls = sqlite3.connect, []
    busy = _sqlite_error(sqlite3.SQLITE_BUSY)

    class LostConfirmation(sqlite3.Connection):
        def commit(self):
            calls.append("commit")
            super().commit()
            raise busy  # Durable change, unknown to caller.

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, factory=LostConfirmation, **kw))
    with state.request_connections():
        with pytest.raises(sqlite3.OperationalError) as raised:
            with state._write() as db:
                calls.append("body")
                db.execute("INSERT INTO probe VALUES ('grant')")
                if stage == "body":
                    raise busy
        assert raised.value is busy and not hasattr(busy, "autograde_stage")
        assert calls == (["body"] if stage == "body" else ["body", "commit"])
        with state._connection() as db:
            assert not db.in_transaction
            assert db.execute("SELECT COUNT(*) FROM probe").fetchone()[0] == int(stage == "commit")


@sqlite_codes
def test_competing_writer_exhausts_one_budget_then_next_operation_can_begin(tmp_path):
    state = PlatformStateStore(tmp_path / "state.db", busy_timeout_ms=60)
    with state._connection() as owner, state.request_connections():
        owner.execute("BEGIN IMMEDIATE")
        started = monotonic()
        with pytest.raises(sqlite3.OperationalError) as raised:
            with state._write():
                pytest.fail("entered while another writer held the lock")
        assert monotonic() - started < 1
        assert raised.value.sqlite_errorcode & 255 == sqlite3.SQLITE_BUSY
        assert raised.value.autograde_stage == "begin"
        owner.rollback()
        with state._write() as db:
            assert db.in_transaction and db.execute("PRAGMA busy_timeout").fetchone()[0] == 60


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
