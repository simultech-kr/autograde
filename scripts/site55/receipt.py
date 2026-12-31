"""A seat result carries fixed public observations only. It is never a signed attestation."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import stat

from scripts.public_check_entry import origin
from scripts.site55.catalog import LABELS, GUIDANCE, SCHEMA, VERSION

MAX_SIZE = 4096
MAX_AGE = 7200
CLOCK_SKEW = 120
ID = re.compile(r"[0-9a-f]{32}")


class Invalid(ValueError):
    """Only codes from the CLI's local error vocabulary are displayed."""


def require(value, code="format"):
    if not value:
        raise Invalid(code)


def canonical(value):
    # A restricted, identical grammar for the offline command generator and CLI.
    require(isinstance(value, str) and value.isascii() and len(value) <= 270, "address")
    match = re.fullmatch(r"https://([a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?/?", value.lower())
    require(match and not match[1].endswith("."), "address")
    require(not match[1].endswith(".example.edu") and match[2] not in ("18080", "18081", "18082"),
            "address")
    try:
        return origin(value.lower()).removesuffix(":443")
    except ValueError:
        raise Invalid("address") from None


def fingerprint(visit, portal, api):
    require(isinstance(visit, str) and ID.fullmatch(visit), "visit")
    portal, api = canonical(portal), canonical(api)
    require(portal != api, "separate")
    return sha256(f"{visit}\n{portal}\n{api}".encode("ascii")).hexdigest()


def _checks(checks):
    require(type(checks) is dict and checks.keys() == LABELS.keys())
    require(all(isinstance(v, str) and v in GUIDANCE for v in checks.values()))
    return {name: checks[name] for name in LABELS}


def create(visit, seat, portal, api, checks, now):
    require(seat in ("A", "B") and type(now) is int and now > 0)
    observed = _checks(checks)
    return dict(schema=SCHEMA, release=VERSION, visit=visit, seat=seat,
                target=fingerprint(visit, portal, api), run=secrets.token_hex(16),
                checked_at=now, checks=observed, passed=all(c == "ok" for c in observed.values()),
                production_approved=False)


def encode(record):
    return (json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def validate(raw, *, visit, seat, target, now):
    """Reject duplicate keys, extra fields, noncanonical bytes and retyped scalar values."""
    require(type(raw) is bytes and 0 < len(raw) <= MAX_SIZE)
    try:
        row = json.loads(raw.decode("ascii"))
    except (ValueError, RecursionError):
        raise Invalid("format") from None
    require(type(row) is dict and list(row) == ["schema", "release", "visit", "seat", "target", "run",
                                                "checked_at", "checks", "passed", "production_approved"])
    require(row["schema"] == SCHEMA and row["release"] == VERSION, "release")
    require(row["seat"] == seat and seat in ("A", "B"), "seat")
    require(row["visit"] == visit and isinstance(visit, str) and ID.fullmatch(visit), "visit")
    require(row["target"] == target and isinstance(target, str) and re.fullmatch("[0-9a-f]{64}", target), "target")
    require(isinstance(row["run"], str) and ID.fullmatch(row["run"]))
    require(type(row["checked_at"]) is int and -CLOCK_SKEW <= now - row["checked_at"] <= MAX_AGE, "time")
    checks = _checks(row["checks"])
    require(list(checks) == list(row["checks"]) and row["passed"] is all(c == "ok" for c in checks.values()))
    require(row["production_approved"] is False and raw == encode(row))
    return row


def compare(raw_a, raw_b, *, visit, portal, api, now):
    target = fingerprint(visit, portal, api)
    first, second = [validate(raw, visit=visit, seat=seat, target=target, now=now)
                     for seat, raw in (("A", raw_a), ("B", raw_b))]
    require(first["run"] != second["run"], "duplicate")
    require(abs(first["checked_at"] - second["checked_at"]) <= MAX_AGE, "time")
    return {name: {row["seat"]: row["checks"][name] for row in (first, second)} for name in LABELS}


def local_file(value, *, new=False):
    path = Path(value).absolute()
    require(path.suffix == ".json" and ".." not in path.parts and not path.drive.startswith("\\\\"), "path")
    if os.name == "nt":
        require(not path.is_reserved() and all(":" not in p and not p.endswith((".", " "))
                                               for p in path.parts[1:]), "path")
    require(path.parent.is_dir() and path.parent.resolve(strict=True) == path.parent, "path")
    if new:
        require(not os.path.lexists(path), "exists")
    return path


def read(value):
    path = local_file(value)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= MAX_SIZE
            and path.resolve(strict=True) == path, "path")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        def stamp(info):
            return (info.st_mode, info.st_dev, info.st_ino, info.st_size, info.st_nlink, info.st_mtime_ns)
        require(stamp(os.fstat(fd)) == stamp(before), "path")
        data = f.read(MAX_SIZE + 1)
        require(len(data) == before.st_size and stamp(os.fstat(fd)) == stamp(before) == stamp(path.lstat()), "path")
    return data


def write(value, record):
    path = local_file(value, new=True)
    raw = encode(record)
    require(0 < len(raw) <= MAX_SIZE)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                           0o600), "wb") as f:
        require(f.write(raw) == len(raw), "write")
        f.flush()
        os.fsync(f.fileno())
    require(read(path) == raw, "write")
