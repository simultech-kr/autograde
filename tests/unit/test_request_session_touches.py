"""Repeated API checks must always authenticate against fresh SQLite state."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import sqlite3

import pytest

from autograde.domain import utc_iso
from autograde.platform_state import PlatformAccessDenied, PlatformStateStore
from test_platform_state import COURSE, NOW, PlatformFixture, verifier


@pytest.fixture
def state(tmp_path):
    store = PlatformStateStore(tmp_path / "student.db")
    PlatformFixture(store).session()
    return store


def check(state, seconds, *, access="1", course=COURSE, touch=True):
    return state.authorize_access_token(
        access_token_hash=verifier(access), course_key=course,
        at=NOW + timedelta(seconds=seconds), touch=touch,
    )[0]


def test_only_first_committed_touch_writes_in_one_request(state):
    with state.request_connections():
        statements = []
        with state._connection() as db:
            db.set_trace_callback(statements.append)
            initial_changes = db.total_changes
        assert check(state, 10, touch=False).last_seen_at is None
        first = check(state, 11)
        assert first.last_seen_at == utc_iso(NOW + timedelta(seconds=11))
        assert check(state, 12) == check(state, 13) == first
        with state._connection() as db:
            assert db.total_changes - initial_changes == 1
        assert sum(s.startswith("BEGIN IMMEDIATE") for s in statements) == 1
    with state.request_connections():
        assert check(state, 14).last_seen_at == utc_iso(NOW + timedelta(seconds=14))
    # Standalone store calls keep the original per-call behavior.
    assert check(state, 15).last_seen_at != check(state, 16).last_seen_at


@pytest.mark.parametrize("change", ["revoked", "enrollment", "student", "family", "expired"])
def test_repeat_checks_reject_changed_access(state, change):
    other = PlatformStateStore(state.database, initialize=False)
    with state.request_connections():
        first = check(state, 10)
        if change == "revoked":
            other.revoke_session(session_id=first.session_id, course_key=COURSE, at=NOW + timedelta(seconds=11))
        elif change == "enrollment":
            with other._write() as db:
                db.execute("UPDATE platform_enrollments SET active=0")
        elif change == "student":
            with other._write() as db:
                db.execute("UPDATE platform_students SET active=0")
        elif change == "family":
            with other._write() as db:
                db.execute("UPDATE platform_token_families SET compromised_at=?", (utc_iso(NOW),))
        with pytest.raises(PlatformAccessDenied):
            check(state, 900 if change == "expired" else 12)


def test_refresh_in_same_request_invalidates_old_verifier_and_touches_new_one(state):
    with state.request_connections():
        check(state, 10)
        with pytest.raises(PlatformAccessDenied):
            check(state, 11, course="different-course")
        state.rotate_refresh_token(
            presented_refresh_token_hash=verifier("2"), replacement_refresh_token_hash=verifier("5"),
            replacement_refresh_token_expires_at=NOW + timedelta(days=1), course_key=COURSE,
            access_token_hash=verifier("6"), access_token_expires_at=NOW + timedelta(minutes=30),
            at=NOW + timedelta(seconds=12),
        )
        with pytest.raises(PlatformAccessDenied):
            check(state, 13)
        assert check(state, 14, access="6").last_seen_at == utc_iso(NOW + timedelta(seconds=14))


def test_failed_commit_does_not_suppress_retry(state):
    def reject_commit(action, operation, *_):
        if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    with state.request_connections():
        with state._connection() as db:
            db.set_authorizer(reject_commit)
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            check(state, 10)
        with state._connection() as db:
            db.set_authorizer(None)
            assert not db.in_transaction
        assert check(state, 11, touch=False).last_seen_at is None
        assert check(state, 12).last_seen_at == utc_iso(NOW + timedelta(seconds=12))


def test_nested_connections_and_other_threads_do_not_borrow_touch_state(state):
    def another_request():
        with state.request_connections():
            return check(state, 13)

    with state.request_connections():
        with state._connection():
            assert check(state, 10).last_seen_at == utc_iso(NOW + timedelta(seconds=10))
        assert check(state, 11).last_seen_at == utc_iso(NOW + timedelta(seconds=11))
        with state._connection():
            assert check(state, 12).last_seen_at == utc_iso(NOW + timedelta(seconds=12))
        with ThreadPoolExecutor(max_workers=1) as executor:
            updated = executor.submit(another_request).result(timeout=5)
        assert updated.last_seen_at == utc_iso(NOW + timedelta(seconds=13))
        assert check(state, 14) == updated
