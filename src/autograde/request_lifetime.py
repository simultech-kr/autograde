"""Cooperative cancellation for long synchronous work after HTTP drain expires.

An ordinary disconnected client does not cancel an accepted write. The shutdown
signal is private to a single request and never used by the grading queues.
"""
from contextvars import ContextVar
from threading import Event


forced_drain: ContextVar[Event | None] = ContextVar("forced_drain", default=None)


def drain_expired() -> bool:
    signal = forced_drain.get()
    return signal is not None and signal.is_set()
