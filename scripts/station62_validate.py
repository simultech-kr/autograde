"""Bind the shared timer and queue validator to the .62 Classroom ZIP and its compact."""
import re
from types import SimpleNamespace

from scripts.delivery_signature.verify import _require
from scripts.station61_validate import INVALID, _consistent, _rules, _shape, packed_rules


def validate(data, spec, edition, students):
    """Use the trusted station manifest, never pins supplied by a submitted report."""
    rules = _rules()
    try:
        _shape(data)
        cpu = spec["cpu"]
        _require(type(data) is dict and spec["release"] == "R10.49.62" and cpu in ("arm64", "amd64")
                 and edition in ("standard", "google") and data["edition"] == edition
                 and type(students) is int and students in (20, 40) and data["students"] == students, INVALID)
        target = "ubuntu-" + cpu
        name = f"Autograde-Classroom-{spec['release']}-{edition}-{target}.zip"
        server, pins = spec["servers"][name], spec["capacity"]
        _require(server["edition"] == edition, INVALID)
        kit = pins["kits"][edition]
        for pin in (kit, pins["wheel"], pins["setup"], server["sha256"]):
            _require(re.fullmatch("[0-9a-f]{64}", pin), INVALID)
        # The pinned VM validator calls its input Autograde-Server. Its expected
        # value is always the issued Classroom ZIP digest, not an update archive.
        alias = name.replace("Autograde-Classroom-", "Autograde-Server-")
        version = SimpleNamespace(VERSION=spec["release"], DELIVERIES={alias: server["sha256"]},
                                  WHEEL=pins["wheel"], SETUP_PIN=pins["setup"])
        row = data.copy()
        refresh = row.pop("refresh")
        rules.validate_installation(row, version, target, dict(kit_sha256=kit, page_sha256=None))
        rules._validate_refresh(refresh, row, rules)
        _consistent(row, refresh, students)
    except (KeyError, TypeError, AttributeError, IndexError, ArithmeticError, ValueError, RecursionError):
        raise ValueError(INVALID) from None
