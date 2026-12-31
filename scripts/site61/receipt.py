"""Minimal, offline-comparable observations from a single numbered classroom seat."""
import json
import re
import secrets

from scripts.site55.catalog import LABELS
from scripts.site55.receipt import (
    CLOCK_SKEW, ID, MAX_AGE, MAX_SIZE as MAX_BYTES, Invalid, _checks, canonical,
    encode, fingerprint, local_file, read, require, write,
)

VERSION = "R10.49.61"
SCHEMA = "autograde.room-seat.v1"
MIN_SIZE, MAX_SIZE = 2, 60
FIELDS = ("schema", "release", "visit", "room_size", "seat", "target", "run",
          "checked_at", "checks", "passed", "production_approved")


def room(size):
    require(type(size) is int and MIN_SIZE <= size <= MAX_SIZE, "room_size")
    return size


def number(seat, room_size):
    require(type(seat) is int and 1 <= seat <= room(room_size), "seat")
    return seat


def create(visit, room_size, seat, portal, api, checks, now, *, run=None):
    number(seat, room_size)
    require(type(now) is int and now > 0, "time")
    if run is None:
        run = secrets.token_hex(16)
    require(isinstance(run, str) and ID.fullmatch(run))
    observed = _checks(checks)
    return dict(schema=SCHEMA, release=VERSION, visit=visit, room_size=room_size, seat=seat,
                target=fingerprint(visit, portal, api), run=run, checked_at=now, checks=observed,
                passed=all(c == "ok" for c in observed.values()), production_approved=False)


def validate(raw, *, visit, room_size, target, now):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
    try:
        row = json.loads(raw.decode("ascii"))
    except (ValueError, RecursionError):
        raise Invalid("format") from None
    require(type(row) is dict and tuple(row) == FIELDS)
    require(row["schema"] == SCHEMA and row["release"] == VERSION, "release")
    require(room(row["room_size"]) == room(room_size), "room_size")
    number(row["seat"], room_size)
    require(row["visit"] == visit and isinstance(visit, str) and ID.fullmatch(visit), "visit")
    require(row["target"] == target and isinstance(target, str) and re.fullmatch("[a-f0-9]{64}", target), "target")
    require(isinstance(row["run"], str) and ID.fullmatch(row["run"]))
    checked = row["checked_at"]
    require(type(now) is int and now > 0 and type(checked) is int and checked > 0
            and -CLOCK_SKEW <= now - checked <= MAX_AGE, "time")
    checks = _checks(row["checks"])
    require(list(checks) == list(row["checks"]) and row["passed"] is all(c == "ok" for c in checks.values()))
    # Canonical bytes also rule out duplicate JSON fields, alternate encodings and reordered checks.
    require(row["production_approved"] is False and raw == encode(row))
    return row


def compare(raws, *, visit, room_size, portal, api, now):
    """Reconcile a single visit without assuming the file order or trusting filenames."""
    room(room_size)
    target = fingerprint(visit, portal, api)
    rows, runs = {}, set()
    for raw in raws:
        row = validate(raw, visit=visit, room_size=room_size, target=target, now=now)
        seat = row["seat"]
        require(seat not in rows and row["run"] not in runs, "duplicate")
        rows[seat] = row
        runs.add(row["run"])
    require(rows, "arguments")
    times = [row["checked_at"] for row in rows.values()]
    require(max(times) - min(times) <= MAX_AGE, "time")
    checked = sorted(rows)
    missing = [n for n in range(1, room_size + 1) if n not in rows]
    affected = [n for n in checked if not rows[n]["passed"]]
    checks = {key: {str(n): rows[n]["checks"][key] for n in checked} for key in LABELS}
    return dict(action="compare", release=VERSION, room_size=room_size, checked=checked, missing=missing,
                affected=affected, checks=checks, passed=not (missing or affected), production_approved=False)
