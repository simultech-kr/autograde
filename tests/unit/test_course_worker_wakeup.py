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

    def list_bundle_submissions_for_processing(self, *, course_key, limit=1000):
        with self.lock:
            return [SimpleNamespace(submission_id=sid, received_at=f"2026-01-01T00:00:00.{index:06d}Z")
                    for index, sid in enumerate(self.rows[course_key][:limit])]

    def list_publishable_bundle_submissions(self, *, course_key, at, limit=1000):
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


def test_later_course_enters_the_next_wave_ahead_of_a_full_course():
    backlog = [f"a-{n}" for n in range(40)]
    receipts = Receipts(a=backlog.copy(), b=[])
    pool = receipts.worker(workers=1)
    started, proceed = threading.Event(), threading.Event()

    def grade(sid):
        if sid == backlog[0]:
            started.set()
            assert proceed.wait(3)
        receipts.process(sid)

    pool.processor.process = grade
    pool.start()
    try:
        assert started.wait(2)
        with receipts.lock:
            receipts.rows["b"].append("late")
        pool.submission_available("late")
        proceed.set()
        assert receipts.done.wait(2)
    finally:
        proceed.set()
        _assert_stopped(pool)
    assert receipts.processed == [backlog[0], "late", *backlog[1:]]


def test_scan_window_and_cursor_are_bounded_even_with_many_courses():
    from autograde.grading_slots import GradingSlots

    receipts = Receipts(**{k: [f"{k}-{i}" for i in range(500)] for k in "abcdefg"})
    pool = SharedCourseWorker(receipts, list(receipts.rows), worker_count=8, grading_slots=GradingSlots(2))
    scans, chosen = [], []
    original = receipts.list_bundle_submissions_for_processing

    def tracked(**kwargs):
        scans.append((kwargs["course_key"], kwargs.get("limit", 1000)))
        return original(**kwargs)

    receipts.list_bundle_submissions_for_processing = tracked
    # Drain two slots at a time, checking FIFO across a partial round. No
    # worker threads here so the order is independent of thread scheduling.
    for _ in range(7):
        assert pool.recover() == 2
        for _ in range(2):
            sid = pool._queue.get_nowait()
            chosen.append(sid)
            receipts.process(sid)
            pool._enqueued.remove(sid)
            pool._queue.task_done()
    assert chosen == [f"{k}-{i}" for i in range(2) for k in "abcdefg"]
    assert len(scans) <= 7 * 3
    assert max(limit for _, limit in scans) <= 3


def test_finished_during_scan_does_not_requeue_a_stale_running_id():
    receipts = Receipts(a=["active"])
    pool = receipts.worker(workers=2)
    assert pool.recover() == 1
    active = pool._queue.get_nowait()
    original = receipts.list_bundle_submissions_for_processing

    def complete_during_read(**kwargs):
        stale = original(**kwargs)
        receipts.process(active)
        with pool._lock:
            pool._enqueued.remove(active)
        pool._queue.task_done()
        return stale

    receipts.list_bundle_submissions_for_processing = complete_during_read
    assert pool.recover() == 0
    _assert_stopped(pool)


def test_late_course_with_slot_limit_dispatches_before_old_backlog_drains():
    from autograde.grading_slots import GradingSlots

    backlog = [f"a-{n}" for n in range(40)]
    receipts = Receipts(a=backlog.copy(), b=[])
    slots = GradingSlots(2)
    pool = SharedCourseWorker(receipts, list(receipts.rows), worker_count=4, grading_slots=slots)
    assigned, admitted_ids = [], []
    proceed, full = threading.Event(), threading.Event()
    notify = pool.notify

    def admit(sid):
        accepted = notify(sid)
        if accepted:
            admitted_ids.append(sid)
        return accepted

    def grade(sid, *, grading_slots, cancel):
        with receipts.lock:
            assigned.append(sid)
            if len(assigned) == 4:
                full.set()
        with grading_slots.acquire(cancel=cancel) as admitted:
            assert admitted
            assert proceed.wait(3)
            receipts.process(sid)

    pool.notify = admit
    pool.processor.process = grade
    pool.start()
    try:
        assert full.wait(2)
        with receipts.lock:
            receipts.rows["b"].append("late")
        assert pool.submission_available("late")
        proceed.set()
        assert receipts.done.wait(2)
    finally:
        proceed.set()
        _assert_stopped(pool)
    assert Counter(receipts.processed) == Counter(backlog + ["late"])
    assert Counter(assigned) == Counter(receipts.processed)
    # Thread scheduling can reorder starts within a wave. The recovery
    # decision is ordered and must give the next turn to the second course.
    assert admitted_ids[4] == "late"


def test_already_due_publication_does_not_starve_behind_new_submissions():
    receipts = Receipts(a=["new-a", "new-b"], b=["new-c"])
    pool = receipts.worker(workers=1)

    def scheduled(*, course_key, at, limit=1000):
        if course_key == "a" and "due" not in receipts.processed:
            return [SimpleNamespace(submission_id="due", received_at="2025-12-01")]
        return []

    receipts.list_publishable_bundle_submissions = scheduled
    pool.start()
    try:
        assert receipts.done.wait(2)
    finally:
        _assert_stopped(pool)
    assert receipts.processed == ["due", "new-c", "new-a", "new-b"]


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


def test_all_courses_use_one_limit_and_still_recover_each_receipt_once():
    from autograde.grading_slots import GradingSlots

    receipts = Receipts(py=[f"py-{n}" for n in range(10)], cs=[f"cs-{n}" for n in range(10)])
    expected = [sid for bucket in receipts.rows.values() for sid in bucket]
    slots = GradingSlots(2)
    started = threading.Event()
    proceed = threading.Event()
    assigned = []
    active = []

    class Processor:
        def __init__(self, course):
            self.course = course

        def process(self, sid, *, grading_slots, cancel):
            assert grading_slots is slots and sid.startswith(self.course + "-")
            with receipts.lock:
                assigned.append(self.course)
                if len(assigned) == 8:
                    started.set()
            with grading_slots.acquire(cancel=cancel) as admitted:
                assert admitted
                with receipts.lock:
                    active.append(slots.snapshot()["in_use"])
                assert proceed.wait(5)
                receipts.process(sid)

    class Registry:
        def __iter__(self):
            return iter(receipts.rows)

        def processor(self, course):
            return Processor(course)

    receipts.get_bundle_submission = lambda sid: SimpleNamespace(assignment_id=sid.split("-")[0])
    receipts.get_bundle_assignment = lambda name: SimpleNamespace(course_key=name)
    pool = SharedCourseWorker(receipts, Registry(), worker_count=8, grading_slots=slots)
    pool.start()
    try:
        assert started.wait(3)
        assert Counter(assigned) == {"py": 4, "cs": 4}
        assert pool.pool_status() == (True, 8, 8)
        proceed.set()
        assert receipts.done.wait(3)
    finally:
        proceed.set()
        _assert_stopped(pool)
    assert Counter(receipts.processed) == Counter(expected)
    assert max(active) <= 2
    assert slots.snapshot() == dict(limit=2, in_use=0, waiting=0)
