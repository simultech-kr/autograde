"""Count optional worker hints for verified, unretried sandbox failures."""
from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat


_WINDOW = 1 << 20
_MAX_LINE = 1024
_PHASES = (
    "sandbox_create_failed", "sandbox_cleanup_failed", "fixed_stdio_execution_failed",
    "fixed_stdio_protocol_error", "fixed_stdio_toolchain_unavailable",
    "fixed_stdio_input_permissions", "fixed_stdio_invalid_recipe", "sandbox_execution_failed",
)
_FIELDS = {"component", "level", "event", "submission_id"}


@contextmanager
def _private(name, parent=None, *, directory=False):
    """Open each path component relative to its checked parent, including on macOS."""
    def check(info):
        kind = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        if not kind or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise OSError

    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    check(before)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(name, flags | (os.O_DIRECTORY if directory else 0), dir_fd=parent)
    try:
        opened = os.fstat(fd)
        check(opened)
        if not os.path.samestat(opened, before):
            raise OSError
        yield fd, opened
        after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        check(after)
        if not os.path.samestat(opened, after):
            raise OSError
    finally:
        os.close(fd)


def _snapshot(root):
    if root.resolve(strict=True) != root:
        raise OSError
    with (_private(root, directory=True) as (base, _),
          _private("logs", base, directory=True) as (logs, _),
          _private("portal.log", logs) as (fd, start)):
        # The supervisor appends both streams. Freeze the end offset before reading.
        length = min(start.st_size, _WINDOW)
        offset = start.st_size - length
        data = os.pread(fd, length, offset)
        end = os.fstat(fd)
        if len(data) != length or end.st_size < start.st_size:
            raise OSError
        if end.st_size == start.st_size:
            if (end.st_mtime_ns, end.st_ctime_ns) != (start.st_mtime_ns, start.st_ctime_ns):
                raise OSError
        elif os.pread(fd, length, offset) != data:
            # A truncate-and-rewrite could also have grown the file.
            raise OSError
    if root.resolve(strict=True) != root:
        raise OSError
    if offset:
        # Without the preceding byte, the first line may be the suffix of another record.
        return "tail", data.partition(b"\n")[2]
    return "complete", data


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError
    return row


def _observations(data, ids):
    for line in BytesIO(data):
        # The supervisor also captures stdout. Skip unrelated lines before decoding.
        if len(line) > _MAX_LINE or not line.endswith(b"\n") or b'"submission_id"' not in line:
            continue
        try:
            row = json.loads(line.decode("ascii"), object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            continue
        if (type(row) is not dict or row.keys() != _FIELDS or any(type(v) is not str for v in row.values())
                or row["component"] != "worker" or row["level"] != "error"):
            continue
        sid = row["submission_id"]
        if (sid not in ids or not re.fullmatch(r"bsub_[A-Za-z0-9._:-]{1,122}", sid)
                or not re.fullmatch(r"bundle_[a-z0-9_]{1,57}", row["event"])):
            continue
        phase = row["event"].removeprefix("bundle_")
        if phase == "fixed_stdio_budget_exhausted":
            # The caller has already excluded receipts with the budget failure message.
            yield sid, "ambiguous"
        else:
            yield sid, phase if phase in _PHASES else "unknown"


def hints(root: Path, ids: set[str]) -> tuple[str, dict]:
    """Return a coverage label and exactly one aggregate count per requested receipt."""
    counts = dict.fromkeys((*_PHASES, "unknown", "ambiguous"), 0)
    if not ids:
        return "not_needed", counts
    counts["unknown"] = len(ids)
    try:
        coverage, data = _snapshot(root)
    except (OSError, ValueError, RuntimeError):
        return "unavailable", counts
    found = {}
    for sid, phase in _observations(data, ids):
        found[sid] = "ambiguous" if sid in found else phase
    counts["unknown"] -= len(found)
    for phase in found.values():
        counts[phase] += 1
    return coverage, counts
