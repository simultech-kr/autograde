"""Verify aggregate site-test data against the checker selected before the trial."""
from functools import lru_cache
from hashlib import sha256
from math import isfinite
from pathlib import Path
import re
from types import ModuleType, SimpleNamespace
from zipimport import zipimporter

from scripts.delivery_signature.verify import _require


RULES = "88fe80c24a5bf182f412e1d5bbb5606380811f4eb99dc81d340433ef97858995"
INVALID = "모의 수업 인원, 설치판, 기록과 집계 수치가 일치하는지 확인하세요."


def packed_rules(capacity, guest):
    """Use exactly the reviewed VM reader without its reporting UI, host code or historical kits."""
    source = (b"import math\nfrom scripts.delivery_signature.verify import _require\n\n"
              + capacity[capacity.index(b"LABELS = "):capacity.index(b"def validate(data):")]
              + capacity[capacity.index(b"def validate_installation("):capacity.index(b"def chart(")]
              + guest[guest.index(b"def _validate_refresh("):guest.index(b"def validate_capacity(")])
    _require(sha256(source).hexdigest() == RULES, "Review the .61 site receipt reader")
    return source


@lru_cache(maxsize=1)
def _rules():
    if isinstance(__loader__, zipimporter):
        from scripts import station61_rules
        return station61_rules
    # Source-tree checks exercise the same hash-pinned subset as the zipapp.
    tests = Path(__file__).resolve().parents[1] / "tests/isolated"
    source = packed_rules((tests / "capacity_report.py").read_bytes(),
                          (tests / "classroom_vm/first_class_verify.py").read_bytes())
    module = ModuleType("station61_rules")
    exec(compile(source, "station61_rules.py", "exec"), vars(module))
    return module


def _shape(value, depth=0):
    _require(depth <= 8, INVALID)
    if type(value) is dict:
        for key, item in value.items():
            _require(type(key) is str, INVALID)
            _shape(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _shape(item, depth + 1)
    elif type(value) is float:
        _require(isfinite(value), INVALID)
    elif type(value) is int:
        _require(0 <= value < 2 ** 53, INVALID)
    else:
        _require(value is None or type(value) in (bool, str), INVALID)


def _consistent(row, refresh, n):
    """Bound delayed publications using both nearest-rank percentiles and rounded maxima."""
    visible = low = high = 0
    for key, wave in row["waves"].items():
        timeline = wave["timeline"]
        _require(type(timeline) is list and all(type(sample) is list for sample in timeline), INVALID)
        seen = row["metrics"][key + "_visible_seconds"]
        visible += seen["max"]
        bounds = wave["receipt_to_publication_seconds"]
        _require(all(bounds[k] <= seen[k] for k in ("p95", "max")), INVALID)
        # At 60.000 s rounding permits either side of the one-minute threshold.
        tail = n // 20
        low += tail + 1 if bounds["p95"] > 60 else int(bounds["max"] > 60)
        high += 0 if bounds["max"] < 60 else tail if bounds["p95"] < 60 else n
    # First and repeat submissions are separate, serial waves. The total is rounded to 0.1 s.
    _require(visible <= row["elapsed_seconds"] + .051, INVALID)
    _require(low <= refresh["published_after_minute"] <= high, INVALID)
    states, waits = row["portal_reads"]["states"], refresh["pauses"]
    _require(all(count > 0 for count in states.values()), INVALID)
    # Only running jobs use the one-second timer. Older jobs can switch to 15 seconds.
    quick = waits.get("1", 0)
    _require(quick <= states.get("running", 0) <= quick + waits.get("15", 0), INVALID)


def validate(data, spec, edition, students):
    """Reject unexpected fields or contradictory evidence. Never use client-supplied artifact pins."""
    rules = _rules()
    try:
        _shape(data)
        cpu = spec["cpu"]
        _require(type(data) is dict and spec["release"] == "R10.49.61" and cpu in ("arm64", "amd64")
                 and edition in ("standard", "google") and data["edition"] == edition
                 and type(students) is int and students in (20, 40) and data["students"] == students, INVALID)
        target = "ubuntu-" + cpu
        name = f"Autograde-Server-{spec['release']}-{edition}-{target}.zip"
        server, pins = spec["servers"][name], spec["capacity"]
        _require(server["edition"] == edition, INVALID)
        kit = pins["kits"][edition]
        for pin in (kit, pins["wheel"], pins["setup"], server["sha256"]):
            _require(re.fullmatch("[0-9a-f]{64}", pin), INVALID)
        version = SimpleNamespace(VERSION=spec["release"], DELIVERIES={name: server["sha256"]},
                                  WHEEL=pins["wheel"], SETUP_PIN=pins["setup"])
        row = data.copy()
        refresh = row.pop("refresh")
        rules.validate_installation(row, version, target, dict(kit_sha256=kit, page_sha256=None))
        rules._validate_refresh(refresh, row, rules)
        _consistent(row, refresh, students)
    except (KeyError, TypeError, AttributeError, IndexError, ArithmeticError, ValueError, RecursionError):
        raise ValueError(INVALID) from None
