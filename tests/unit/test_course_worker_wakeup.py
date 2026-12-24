"""Shared grading pool dispatch, including races with a durable recovery scan."""
from collections import Counter
from contextlib import nullcontext
import threading
from types import SimpleNamespace

from autograde.course_runtime import SharedCourseWorker


class Receipts:
    """A job stays recoverable until its processor completes, as in SQLite."""

    def __init__(self, **courses):
        self.rows = courses
        self.scans = []
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.processed = []

    def request_connections(self):
        self.scans.append(threading.get_ident())
        return nullcontext()

    def list_bundle_submissions_for_processing(self, *, course_key):
        with self.lock:
            return [SimpleNamespace(submission_id=sid) for sid in self.rows[course_key]]

    def list_publishable_bundle_submissions(self, *, course_key, at):
        return []

    def process(self, sid):
        with self.lock:
            self.processed.append(sid)
            for bucket in self.rows.values():
                if sid in bucket:
                    bucket.remove(sid)
                    break
            if not any(self.rows.values()):
                self.done.set()

    def worker(self, *, workers=4, interval=60.0):
        pool = SharedCourseWorker(self, list(self.rows), worker_count=workers,
                                  recovery_interval_seconds=interval)
        pool.processor.process = self.process
        return pool


def _idle_observer(pool):
    """Observe the pool parking without races from sleeping on the test thread."""
    wait = pool._available.wait
    asleep = set()
    idle = threading.Event()

    def observe(timeout=None):
        if timeout is not None:
            asleep.add(threading.get_ident())
            if len(asleep) == pool.worker_count:
                idle.set()
        return wait(timeout)

    pool._available.wait = observe
    return asleep, idle


def _assert_stopped(pool):
    assert pool.stop(timeout=2)
    assert not pool._enqueued
    assert pool._queue.empty() and pool._queue.unfinished_tasks == 0


def test_four_idle_workers_share_one_scan_and_upload_wakes_immediately():
    receipts = Receipts(py=[])
    pool = receipts.worker()
    asleep, idle = _idle_observer(pool)
    pool.start()
    try:
        assert idle.wait(2)
        assert len(receipts.scans) == 1  # synchronous startup
        # Make a single deadline due for all four parked workers at once.
        with pool._available:
            asleep.clear()
            idle.clear()
            pool._next_recovery = 0
            pool._available.notify_all()
        assert idle.wait(2)
        assert len(receipts.scans) == 2
        receipts.rows["py"].append("new")
        assert pool.submission_available("new")
        # The periodic fallback is deliberately 60 seconds, not a fast poll.
        assert receipts.done.wait(0.4)
    finally:
        _assert_stopped(pool)
    assert receipts.processed == ["new"]
    assert len(receipts.scans) == 3
    assert all(thread_id != threading.get_ident() for thread_id in receipts.scans[1:])


def test_notifications_during_a_paused_scan_coalesce_without_losing_work():
    receipts = Receipts(py=[])
    pool = receipts.worker()
    snapshot, release = threading.Event(), threading.Event()
    original = receipts.list_bundle_submissions_for_processing

    def pause(**kwargs):
        rows = original(**kwargs)
        if len(receipts.scans) == 2:
            snapshot.set()
            release.wait(3)
        return rows

    receipts.list_bundle_submissions_for_processing = pause
    pool.start()
    try:
        assert pool.submission_available("already-finished")
        assert snapshot.wait(2)
        receipts.rows["py"].append("late")
        for _ in range(1000):
            assert pool.submission_available("late")
        assert len(receipts.scans) == 2
        release.set()
        assert receipts.done.wait(2)
    finally:
        release.set()
        _assert_stopped(pool)
    assert len(receipts.scans) == 3
    assert receipts.processed == ["late"]


def test_durable_order_is_round_robin_and_does_not_follow_signal_ids():
    receipts = Receipts(py=[], cpp=[])
    pool = receipts.worker(workers=1)
    pool.start()
    try:
        receipts.rows.update(py=["p1", "p2", "p3"], cpp=["c1", "c2"])
        assert pool.submission_available("p3")
        assert receipts.done.wait(2)
    finally:
        _assert_stopped(pool)
    # Startup scanned py first. The next scan begins with cpp.
    assert receipts.processed == ["c1", "p1", "c2", "p2", "p3"]


def test_upload_while_all_workers_are_grading_does_not_duplicate_running_ids():
    initial = ["a", "b", "c", "d"]
    receipts = Receipts(py=initial.copy())
    pool = receipts.worker()
    barrier = threading.Barrier(5, timeout=2)
    release = threading.Event()

    def grade(sid):
        if sid in initial:
            barrier.wait()
            release.wait(3)
        receipts.process(sid)

    pool.processor.process = grade
    pool.start()
    try:
        barrier.wait()
        receipts.rows["py"].append("e")
        assert pool.submission_available("e")
        release.set()
        assert receipts.done.wait(2)
    finally:
        release.set()
        _assert_stopped(pool)
    assert Counter(receipts.processed) == Counter(initial + ["e"])


def test_saturated_queue_refills_after_restart_without_periodic_poll():
    rows = [f"id-{n}" for n in range(260)]
    receipts = Receipts(py=rows.copy())
    pool = receipts.worker(workers=1)
    started, release = threading.Event(), threading.Event()

    def grade(sid):
        if sid == rows[0]:
            started.set()
            release.wait(3)
        receipts.process(sid)

    pool.processor.process = grade
    pool.start()
    try:
        assert started.wait(2)
        assert not pool.stop(timeout=0)
        release.set()
        assert pool.stop(timeout=2)
        assert receipts.processed == [rows[0]]
        pool.start()
        assert receipts.done.wait(2)
    finally:
        release.set()
        _assert_stopped(pool)
    assert receipts.processed == rows


def test_lost_hint_and_failed_recovery_are_retried_by_the_next_idle_poll():
    receipts = Receipts(py=[])
    pool = receipts.worker(interval=0.035)
    original = receipts.list_bundle_submissions_for_processing
    failed = threading.Event()

    def scan(**kwargs):
        if len(receipts.scans) == 2:
            failed.set()
            raise OSError("storage temporarily unavailable")
        return original(**kwargs)

    receipts.list_bundle_submissions_for_processing = scan
    pool.start()
    try:
        with receipts.lock:
            receipts.rows["py"].append("unannounced")
        assert failed.wait(2)
        assert receipts.done.wait(2)
    finally:
        _assert_stopped(pool)
    assert receipts.processed == ["unannounced"]
