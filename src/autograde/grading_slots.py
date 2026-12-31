"""Process-wide admission shared by the isolated portal's OCI jobs."""
from __future__ import annotations

import threading
from collections import deque
from contextlib import contextmanager

from .grading_capacity import grading_cpu_limit


class GradingSlots:
    """Admit a whole submission or validation job, in arrival order.

    Callers wait outside the SQLite transaction and the execution deadline.
    The queue is bounded by the number of worker threads. A readiness probe
    can try an idle slot but cannot jump ahead of a waiting submission.
    """

    def __init__(self, limit: int):
        if type(limit) is not int or limit < 1:
            raise ValueError("grading limit must be a positive integer")
        self._limit = limit
        self._condition = threading.Condition()
        self._in_use = 0
        self._waiting = deque()

    def snapshot(self) -> dict[str, int]:
        with self._condition:
            return dict(limit=self._limit, in_use=self._in_use, waiting=len(self._waiting))

    def _enter(self, cancel, blocking):
        with self._condition:
            ticket = object()
            self._waiting.append(ticket)
            try:
                while cancel is None or not cancel.is_set():
                    if self._waiting[0] is ticket and self._in_use < self._limit:
                        self._in_use += 1
                        return True
                    if not blocking:
                        break
                    self._condition.wait(timeout=None if cancel is None else 0.1)
                return False
            finally:
                self._waiting.remove(ticket)
                # The head may have been cancelled or left another slot free.
                if self._waiting and self._in_use < self._limit:
                    self._condition.notify_all()

    @contextmanager
    def acquire(self, *, cancel: threading.Event | None = None, blocking: bool = True):
        admitted = self._enter(cancel, blocking)
        try:
            yield admitted
        finally:
            if admitted:
                with self._condition:
                    self._in_use -= 1
                    self._condition.notify_all()


def portal_grading_slots(runtime: str, workers: int) -> GradingSlots | None:
    """One shared cap per isolated portal, keeping the configured worker pool."""
    if runtime not in {"docker", "podman"}:
        return None
    cpus = grading_cpu_limit()
    # Docker Desktop can use a separate VM. Avoid estimating its CPU count
    # from the Mac host, but still share the explicit operator limit.
    return GradingSlots(min(cpus, workers) if cpus is not None else workers)
