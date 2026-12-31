"""One bounded admission queue shared across a portal, not per course."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest

import autograde.grading_slots as module
from autograde.grading_slots import GradingSlots, portal_grading_slots


def wait_for(slots, waiting):
    end = time.monotonic() + 3
    while slots.snapshot()["waiting"] != waiting:
        assert time.monotonic() < end, slots.snapshot()
        time.sleep(.005)


@pytest.mark.parametrize("invalid", [0, -1, False, True, 1.5, None, "2"])
def test_reject_invalid_limits(invalid):
    with pytest.raises(ValueError):
        GradingSlots(invalid)


@pytest.mark.parametrize("runtime", ["docker", "podman"])
def test_isolated_capacity_never_increases_worker_count(monkeypatch, runtime):
    monkeypatch.setattr(module, "grading_cpu_limit", lambda: 4)
    assert portal_grading_slots(runtime, 8).snapshot() == dict(limit=4, in_use=0, waiting=0)
    assert portal_grading_slots(runtime, 2).snapshot()["limit"] == 2
    assert portal_grading_slots("pilot-local", 8) is None
    monkeypatch.setattr(module, "grading_cpu_limit", lambda: None)
    assert portal_grading_slots(runtime, 8).snapshot()["limit"] == 8


def test_queue_order_and_cancelled_head_while_busy():
    slots = GradingSlots(1)
    order = []

    def run(index, cancel=None):
        with slots.acquire(cancel=cancel) as admitted:
            if admitted:
                order.append(index)
            return admitted

    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=4) as executor:
        with slots.acquire() as held:
            assert held
            first = executor.submit(run, 0, stop)
            wait_for(slots, 1)
            others = []
            for i in range(1, 4):
                others.append(executor.submit(run, i))
                wait_for(slots, i + 1)
            stop.set()
            assert first.result(timeout=2) is False
            with slots.acquire(blocking=False) as probe:
                assert not probe
            assert slots.snapshot() == dict(limit=1, in_use=1, waiting=3)
        assert all(f.result(timeout=2) for f in others)
    assert order == [1, 2, 3]
    assert slots.snapshot() == dict(limit=1, in_use=0, waiting=0)


def test_exception_returns_slot_and_a_stopped_worker_never_starts():
    slots = GradingSlots(2)
    stopped = threading.Event()
    stopped.set()
    with slots.acquire(cancel=stopped) as cancelled:
        assert not cancelled
    with slots.acquire() as one:
        with pytest.raises(RuntimeError):
            with slots.acquire(blocking=False) as two:
                assert one and two
                assert slots.snapshot()["in_use"] == 2
                raise RuntimeError("grader failure")
        assert slots.snapshot()["in_use"] == 1
    assert slots.snapshot() == dict(limit=2, in_use=0, waiting=0)
