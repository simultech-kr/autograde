"""Exercise course projections against real SQLite rows and overlapping operator checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
import time
from types import SimpleNamespace

import pytest

from autograde.instructor_course_start import course_service_check
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness, CourseSignal
from autograde.platform_bundle_worker import BundleSubmissionWorker
from test_operations_queue import active_classroom


def _ready(readiness):
    stop = time.monotonic() + 3
    while readiness.snapshot({})['checking']:
        assert time.monotonic() < stop
        time.sleep(.005)


@pytest.fixture
def lesson(active_classroom, monkeypatch):
    ops, store, submit, now = active_classroom
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=2**34, free=2**32))
    pool = object.__new__(BundleSubmissionWorker)
    pool.pool_status = lambda: (True, 2, 2)
    ops.workers = [pool]
    clock = [10]
    ops.readiness = ClassroomReadiness(
        public_api_url='https://api.invalid', public_web_url='https://web.invalid',
        portal_probe=lambda *_: dict.fromkeys(CHECKS, 'ok'),
        probe=lambda *a, **kw: dict(state='ok', code='ok', http_status=200),
        clock=lambda: clock[0], now=lambda: now + timedelta(seconds=clock[0]))
    assert ops.check_readiness()
    _ready(ops.readiness)
    return ops, store, submit, now, clock


def test_real_queued_and_running_jobs_recover_without_repeating_network_probes(lesson):
    ops, store, submit, now, clock = lesson
    sid = submit(1, 'queued', now - timedelta(seconds=301))
    running = submit(2, 'running', now - timedelta(seconds=302))
    report = ops.snapshot()
    assert {'queue_wait_high', 'grading_running_long'} <= set(report['alerts'])
    assert ops.course_signal().issues == ('delay',)
    assert 'private-' not in repr(ops.readiness._submission_sample)
    store.transition_bundle_submission(sid, 'running', at=now - timedelta(seconds=20))
    store.record_bundle_graded_result(running, result_id='private-result', score=8, max_score=10, at=now)
    clock[0] += 30
    ops.snapshot()
    signal = ops.course_signal()
    assert signal.state == 'observed' and signal.fresh_for_ms == 270000
    clock[0] += 270
    assert ops.course_signal().state == 'stale'


def test_unavailable_sqlite_and_unknown_storage_are_independent(lesson, monkeypatch):
    ops, *_ = lesson
    original = ops.paths.database
    moved = original.rename(original.with_suffix('.offline'))
    try:
        with monkeypatch.context() as patch:
            def offline(path):
                raise OSError('/private/test')
            patch.setattr('autograde.operations.shutil.disk_usage', offline)
            ops.snapshot()
            assert ops.course_signal().issues == ('records', 'storage')
        ops.snapshot()
        assert ops.course_signal().issues == ('records',)
    finally:
        moved.rename(original)
    ops.snapshot()
    assert ops.course_signal().state == 'observed'


def test_old_read_cannot_cover_a_later_check_or_hold_up_lesson(lesson, monkeypatch):
    ops, _, _, _, clock = lesson
    entered, release = Event(), Event()
    read = ops._read

    def slow():
        entered.set()
        assert release.wait(5)
        return read()

    with ThreadPoolExecutor(max_workers=2) as pool, monkeypatch.context() as patch:
        patch.setattr(ops, '_read', slow)
        reading = pool.submit(ops.snapshot)
        try:
            assert entered.wait(2)
            clock[0] += 40
            assert ops.readiness.start()
            _ready(ops.readiness)
            signal = pool.submit(ops.course_signal).result(timeout=1)
            assert signal.issues == ('submission_unknown',)
        finally:
            release.set()
        reading.result(timeout=2)
    assert ops.course_signal().issues == ('submission_unknown',)
    ops.snapshot()
    assert ops.course_signal().state == 'observed'


def test_earlier_db_observation_expires_first_even_with_repeated_cache_hits(lesson):
    ops, _, _, _, clock = lesson
    blocked = Event()
    clock[0] += 40
    ops.readiness._probe = lambda *a, **kw: (
        blocked.wait(4) and dict(state='ok', code='ok', http_status=200))
    ops.cache_seconds = 600
    assert ops.check_readiness()
    try:
        assert ops.snapshot()['readiness']['checking']
        clock[0] += 10
    finally:
        blocked.set()
    _ready(ops.readiness)
    assert ops.course_signal().fresh_for_ms == 290000
    clock[0] += 289.5
    ops.snapshot()
    assert ops.course_signal().fresh_for_ms == 500
    clock[0] += .5
    assert ops.course_signal().state == 'stale'
    ops.snapshot(force=True)
    assert ops.course_signal().fresh_for_ms == 10000


def test_failed_operator_refresh_cannot_keep_or_reuse_pass(lesson, monkeypatch):
    ops, *_ = lesson
    ops.cache_seconds = 900
    ops.snapshot()
    assert ops.course_signal().state == 'observed'
    with monkeypatch.context() as patch:
        def fail():
            raise RuntimeError('unavailable')
        patch.setattr(ops, '_read', fail)
        with pytest.raises(RuntimeError):
            ops.snapshot(force=True)
        assert ops.course_signal().issues == ('submission_unknown',)
        with pytest.raises(RuntimeError):
            ops.snapshot()
    ops.snapshot()
    assert ops.course_signal().state == 'observed'


@pytest.mark.parametrize('signal', [
    CourseSignal('attention', '2026-12-01T01:02:03Z', ('<private>',), 100),
    CourseSignal('observed', '<private>', (), 100),
    CourseSignal('observed', '2026-12-01T01:02:03Z', ('storage',), 100),
    *(CourseSignal('observed', '2026-12-01T01:02:03Z', (), t) for t in (True, -1, 0, 300001, '<private>')),
])
def test_invalid_signal_has_no_expiry_or_untrusted_fields(signal):
    service = SimpleNamespace(course_signal=lambda: signal)
    panel = course_service_check(SimpleNamespace(operations=service, principal=None), {'status': 'active'})
    assert '확인 불가' in panel
    assert 'private' not in panel and 'data-lesson-fresh-ms' not in panel
