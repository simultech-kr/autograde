"""Read the local Linux process's CPU ceiling for concurrent grading."""
from __future__ import annotations

import os
from pathlib import Path
import sys


_CGROUP = Path("/sys/fs/cgroup")
_MEMBERSHIP = Path("/proc/self/cgroup")


def _read(path: Path, limit: int = 128) -> str:
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        return data.decode("utf-8").strip() if len(data) <= limit else ""
    except (OSError, UnicodeError, ValueError):
        return ""


def _memberships():
    """Find this process's CPU groups on standard Linux and hybrid mounts."""
    found = False
    for line in _read(_MEMBERSHIP, 64 * 1024).splitlines():
        fields = line.split(":", 2)
        if len(fields) != 3:
            continue
        hierarchy, controllers, name = fields
        if (not name.startswith("/") or "\x00" in name or ".." in name.split("/")
                or len(name) > 4096):
            continue
        parts = name.lstrip("/")
        if hierarchy == "0" and not controllers:
            found = True
            yield _CGROUP, parts, True
        elif hierarchy.isdecimal() and "cpu" in controllers.split(","):
            found = True
            for mount in ("cpu", "cpu,cpuacct", "cpuacct,cpu"):
                yield _CGROUP / mount, parts, False
    if not found:
        # A private namespace may expose only its own controller root.
        yield _CGROUP, "", True
        for mount in ("cpu", "cpu,cpuacct", "cpuacct,cpu"):
            yield _CGROUP / mount, "", False


def _quotas():
    for root, relative, unified in _memberships():
        group = root / relative
        while True:
            if unified:
                pair = _read(group / "cpu.max").split()
            else:
                pair = [_read(group / f"cpu.cfs_{key}_us") for key in ("quota", "period")]
            # Ignore unlimited ("max" or -1), partial and malformed reports.
            if len(pair) == 2 and all(s.isascii() and s.isdecimal() and len(s) <= 20 for s in pair):
                quota, period = map(int, pair)
                if quota and period:
                    yield max(1, quota // period)
            if group == root:
                break
            group = group.parent


def grading_cpu_limit() -> int | None:
    """Return an optional upper bound, never a replacement for the configured count.

    A child can report unlimited bandwidth while its parent slice is restricted.
    Round fractional CPU quotas down but keep one execution slot for progress.
    """
    if sys.platform != "linux":
        return None
    limits = list(_quotas())
    try:
        affinity = len(os.sched_getaffinity(0))
        if affinity:
            limits.append(affinity)
    except (AttributeError, NotImplementedError, OSError, TypeError):
        pass
    try:
        count = os.cpu_count()
        if type(count) is int and count > 0:
            limits.append(count)
    except (NotImplementedError, OSError):
        pass
    return min(limits, default=None)
