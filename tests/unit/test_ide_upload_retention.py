"""The IDE must not leave rejected uploads in the permanent bundle store."""
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import timedelta
import hashlib
from io import BytesIO
from threading import Barrier, Lock

import pytest

from autograde.platform_bundle import BundleStore
from autograde.platform_service import PlatformAPIError, SubmissionPolicy
from autograde.platform_state import PlatformConflict
from test_platform_service_bundle import NOW, _connect, bundle_platform


@pytest.fixture
def archives(tmp_path):
    """Client bytes are deliberately absent from the server's content store."""
    store = BundleStore(tmp_path / "ide-client")
    source = tmp_path / "ide-work"
    source.mkdir()

    def build(number):
        (source / "main.py").write_text(f"print({number})\n", encoding="utf-8")
        return store.create_from_directory(source, kind="submission").path.read_bytes()

    return build(101), build(102)


def submit(service, token, payload, key="request-1", delta=0):
    return service.submit_bundle(
        token, key, "basn_lab01", BytesIO(payload), len(payload) + delta
    )


def assert_receipt_count(state, notifications, count):
    with state._connection() as db:
        for table in ("requests", "receipts", "idempotency_keys"):
            assert db.execute(f"SELECT count(*) FROM bundle_submission_{table}").fetchone()[0] == count
        assert db.execute(
            "SELECT coalesce(sum(attempts), 0) FROM bundle_submission_admission_counters"
        ).fetchone()[0] == count
    assert len(notifications) == count


@pytest.mark.parametrize("reason,status,code", [
    ("short", 400, "invalid_request"),
    ("long", 400, "invalid_request"),
    ("limit", 413, "payload_too_large"),
    ("wrong-kind", 422, "invalid_bundle"),
    ("corrupt", 422, "invalid_bundle"),
])
def test_rejected_input_never_publishes(bundle_platform, archives, reason, status, code):
    state, store, service, token, notifications, starter, _ = bundle_platform
    original = set(store.root.rglob("*"))
    payload = archives[0]
    if reason == "limit":
        store.max_compressed_bytes = len(payload) - 1
    if reason == "wrong-kind":
        payload = starter.path.read_bytes()
    if reason == "corrupt":
        payload = payload[:len(payload) // 2]
    delta = {"short": -1, "long": 1}.get(reason, 0)
    with pytest.raises(PlatformAPIError) as error:
        submit(service, token, payload, delta=delta)
    assert (error.value.status, error.value.code) == (status, code)
    assert set(store.root.rglob("*")) == original
    assert_receipt_count(state, notifications, 0)


@pytest.mark.parametrize("quota", ["max_daily_per_student", "max_outstanding_per_student"])
def test_replay_conflict_and_quota_do_not_publish(bundle_platform, archives, monkeypatch, quota):
    state, store, service, token, notifications, _, _ = bundle_platform
    service.submission_policy = SubmissionPolicy(**{quota: 1})
    first, second = archives
    accepted = submit(service, token, first)
    sid = accepted["submission"]["submission_id"]
    receipt = state.get_bundle_receipt(sid)
    stored = store.get(receipt.source_digest)
    assert receipt.source_path == str(stored.path)
    assert receipt.source_size_bytes == len(first)
    assert stored.path.read_bytes() == first
    original = set(store.root.rglob("*"))

    def unexpected_publish(*args, **kwargs):
        pytest.fail("a replay or admission failure must not even acquire a digest lock")

    monkeypatch.setattr(store, "_digest_lock", unexpected_publish)
    replay = submit(service, token, first)
    assert replay["replayed"] and replay["submission"]["submission_id"] == sid
    with pytest.raises(PlatformAPIError) as conflict:
        submit(service, token, second)
    assert (conflict.value.status, conflict.value.code) == (409, "idempotency_conflict")
    with pytest.raises(PlatformAPIError) as limit:
        submit(service, token, second, key="request-2")
    assert (limit.value.status, limit.value.code) == (429, "submission_limit_exceeded")
    assert limit.value.headers["Retry-After"] == "60"
    assert set(store.root.rglob("*")) == original
    assert stored.path.read_bytes() == first
    assert_receipt_count(state, notifications, 1)


@pytest.mark.parametrize("loss,code", [("deadline", "assignment_closed"), ("logout", "access_denied")])
def test_authority_lost_during_upload(bundle_platform, archives, monkeypatch, loss, code):
    state, store, service, token, notifications, _, _ = bundle_platform
    original = set(store.root.rglob("*"))
    due = NOW + timedelta(days=7)
    if loss == "deadline":
        service._now = lambda: due - timedelta(seconds=1)
        token = _connect(service)  # This token remains valid across the deadline.
    write = store._write_sidecar

    def finish_staging(*args, **kwargs):
        write(*args, **kwargs)
        if loss == "deadline":
            service._now = lambda: due
        else:
            service.revoke_current(token)

    monkeypatch.setattr(store, "_write_sidecar", finish_staging)
    with pytest.raises(PlatformAPIError) as error:
        submit(service, token, archives[0])
    assert (error.value.status, error.value.code) == (403, code)
    assert set(store.root.rglob("*")) == original
    assert_receipt_count(state, notifications, 0)


def test_receipt_insert_failure_precedes_publication(bundle_platform, archives):
    state, store, service, token, notifications, _, _ = bundle_platform
    original = set(store.root.rglob("*"))
    with state._write() as db:
        db.execute("""CREATE TRIGGER fail_receipt BEFORE INSERT ON bundle_submission_receipts
                      BEGIN SELECT RAISE(ABORT, 'synthetic receipt collision'); END""")
    with pytest.raises(PlatformConflict):
        submit(service, token, archives[0])
    assert set(store.root.rglob("*")) == original
    assert_receipt_count(state, notifications, 0)


def test_busy_digest_rolls_back_receipt_and_allows_retry(bundle_platform, archives):
    state, store, service, token, notifications, _, _ = bundle_platform
    service.submission_policy = SubmissionPolicy(max_daily_per_student=1)
    original = set(store.root.rglob("bundle.tar.gz"))
    payload = archives[0]
    with ThreadPoolExecutor(max_workers=1) as pool:
        with store._digest_lock(hashlib.sha256(payload).hexdigest()):
            with pytest.raises(PlatformAPIError) as error:
                pool.submit(submit, service, token, payload).result(timeout=3)
            assert (error.value.status, error.value.code) == (503, "bundle_submission_unavailable")
            assert str(store.root) not in error.value.safe_message
    assert set(store.root.rglob("bundle.tar.gz")) == original
    assert not list(store.root.glob(".incoming-*"))
    assert_receipt_count(state, notifications, 0)
    assert not submit(service, token, payload)["replayed"]
    assert_receipt_count(state, notifications, 1)


@pytest.mark.parametrize("case,expected", [
    ("replay", ["accepted", "replayed"]),
    ("conflict", ["accepted", "idempotency_conflict"]),
    ("quota", ["accepted", "submission_limit_exceeded"]),
])
def test_only_winning_concurrent_receipt_publishes(bundle_platform, archives, monkeypatch, case, expected):
    state, store, service, token, notifications, _, _ = bundle_platform
    service.submission_policy = SubmissionPolicy(max_daily_per_student=1)
    # Model independent HTTP frontends sharing the database and the store.
    other = copy(service)
    other._submission_locks = tuple(Lock() for _ in service._submission_locks)
    first, second = archives
    original = set(store.root.rglob("bundle.tar.gz"))
    barrier = Barrier(2, timeout=5)
    write = store._write_sidecar

    def prepare(*args, **kwargs):
        write(*args, **kwargs)
        barrier.wait()

    monkeypatch.setattr(store, "_write_sidecar", prepare)

    def attempt(server, key, payload):
        try:
            result = submit(server, token, payload, key=key)
        except PlatformAPIError as exc:
            return exc.code
        return "replayed" if result["replayed"] else "accepted"

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(attempt, service, "request-1", first)
        b = pool.submit(attempt, other, "request-2" if case == "quota" else "request-1",
                        first if case == "replay" else second)
        assert sorted([a.result(), b.result()]) == expected
    assert_receipt_count(state, notifications, 1)
    receipt = state.get_bundle_receipt(notifications[0])
    stored = store.get(receipt.source_digest)
    assert stored.path.read_bytes() in archives
    assert set(store.root.rglob("bundle.tar.gz")) - original == {stored.path}
    assert not list(store.root.glob(".incoming-*"))
