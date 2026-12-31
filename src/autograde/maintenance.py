"""Read-only daily notice shared by portal HTML and the anonymous JSON route.

This is an operator announcement. It never controls jobs or submission policy.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import re
import stat


PATH = "/student/api/v1/maintenance"
_ENV = "AUTOGRADE_MAINTENANCE_UTC"
_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_CURRENT: ContextVar[str | None] = ContextVar("portal_maintenance_utc")


def _read_file(path: Path) -> str | None:
    """Accept one HH:MM line, including an optional LF or CRLF."""
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 5 <= before.st_size <= 7:
            return None
        flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_BINARY", 0))
        with os.fdopen(os.open(path, flags), "rb", buffering=0) as stream:
            info = os.fstat(stream.fileno())
            if not os.path.samestat(before, info) or info.st_nlink != 1:
                return None
            raw = stream.read(8)
        if len(raw) != before.st_size or len(raw) != info.st_size:
            return None
        return raw.removesuffix(b"\r\n").removesuffix(b"\n").decode("ascii")
    except (OSError, UnicodeError):
        return None


def load_schedule(config_source: Path | None = None) -> str | None:
    """Capture the portal's schedule at startup. An explicit blank disables it."""
    value = os.environ.get(_ENV)
    if value is None and config_source is not None:
        value = _read_file(config_source.with_name("maintenance-utc.txt"))
    return value if value is not None and _TIME.fullmatch(value) else None


@contextmanager
def for_request(schedule: str | None):
    """Bind the snapshot to this request, including static page renderers."""
    token = _CURRENT.set(schedule)
    try:
        yield
    finally:
        _CURRENT.reset(token)


def daily_utc() -> str | None:
    try:
        return _CURRENT.get()
    except LookupError:
        # Standalone renderers have no installation directory.
        return load_schedule()
