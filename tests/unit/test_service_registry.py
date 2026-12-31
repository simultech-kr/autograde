"""Issue only the latest school release while preserving both historical SQLite generations."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Barrier

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School dispatch requires POSIX paths", allow_module_level=True)

from scripts.deadlines_school.registry import store as previous
from scripts.school_ledger import store as original, status
from scripts.service_school import registry
from scripts.service_school.registry import store

CLI = Path(__file__).resolve().parents[2] / "scripts/service_ledger.py"
PIN = "SHA256:" + "A" * 43
ORG = "ORG-TEST00000001"
OP = "OP-TEST"
FIRST, SECOND, THIRD, FOURTH = (f"ORD-TEST{n:08d}" for n in range(1, 5))


def register(engine, db, number, replaces=None, org=ORG):
    return engine.register(db, actor=OP, institution=org, order_id=number, edition="google",
                           target="macos-arm64", fingerprint=PIN, replaces=replaces,
                           bind=lambda: sha256(number.encode()).hexdigest())


def change(engine, db, number, event="activate", *, callback=None):
    extra = (dict(reason="withdrawn") if event == "cancel"
             else dict(verify=callback or (lambda row: row["dispatch_sha256"])))
    return engine.transition(db, actor=OP, institution=ORG, order_id=number, event=event, **extra)


@pytest.fixture
def db(tmp_path):
    folder = tmp_path.resolve()
    folder.chmod(0o700)
    root = folder / "발급 대장.db"
    original.init(root)
    return root


def call(db, action, *args, error=None):
    child = subprocess.run([sys.executable, "-ISB", CLI, action, "--db", db, *args],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=20, cwd=db.parent)
    assert os.fsencode(db.parent) not in child.stdout and PIN.encode() not in child.stdout and not child.stderr
    row = json.loads(child.stdout)
    assert child.returncode == (1 if error else 0) and row["ok"] == (not error)
    assert not row["production_approved"] and row.get("stage") == error
    return row


def test_three_generations_read_in_place_and_restore_without_schema_changes(db):
    assert registry.RELEASES == ("3405e7cc80d5", "3d1ca87cd4ba", "81c570880dc0")
    assert tuple(e.receipt.VERSION for e in (original, previous, store)) == registry.RELEASES
    for engine, number, replaces in [(original, FIRST, None), (previous, SECOND, FIRST), (store, THIRD, SECOND)]:
        register(engine, db, number, replaces)
        change(engine, db, number)
        change(engine, db, number, "release")
        before = db.read_bytes()
        assert engine.listing(db) == store.listing(db)
        assert db.read_bytes() == before
    rows = {r["order_id"]: r for r in call(db, "show")["rows"]}
    assert rows[FIRST]["replaced_by"] == SECOND and rows[SECOND]["replaced_by"] == THIRD
    assert [rows[n]["state"] for n in (FIRST, SECOND, THIRD)] == ["replaced", "replaced", "active"]
    assert all("fingerprint" not in row for row in rows.values())
    assert rows[SECOND]["history"][-1]["at"] == rows[THIRD]["history"][1]["at"]
    with sqlite3.connect(db) as con:
        assert dict(con.execute("SELECT order_id, release FROM orders")) == dict(zip((FIRST, SECOND, THIRD), registry.RELEASES))
        assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    backup, restored = db.parent / "copy.db", db.parent / "new.db"
    result = call(db, "backup", "--output", backup)
    call(backup, "restore", "--output", restored, "--sha256", "0"*64, error="backup")
    assert not restored.exists()
    assert call(backup, "restore", "--output", restored, "--sha256", result["sha256"])["records"] == 3
    assert store.listing(restored) == store.listing(db) and db.read_bytes() == before
    call(backup, "restore", "--output", db, "--sha256", result["sha256"], error="new")
    for archived in (previous, original):
        with pytest.raises(ValueError):
            archived.listing(db)


@pytest.mark.parametrize("engine", [original, previous])
@pytest.mark.parametrize("operation", ["activate", "release"])
def test_earlier_record_cannot_be_issued_but_can_be_cancelled(db, engine, operation):
    register(engine, db, FIRST)
    if operation == "release":
        change(engine, db, FIRST)
    before = db.read_bytes()
    with pytest.raises(ValueError, match="이전 판"):
        change(store, db, FIRST, operation, callback=lambda _: pytest.fail("must refuse before opening the receipt"))
    call(db, operation, "--actor", OP, "--institution", ORG, "--order-id", FIRST,
         "--media", db.parent / "media", "--shipment", db.parent / "shipment", error="previous")
    assert db.read_bytes() == before
    assert change(store, db, FIRST, "cancel")["state"] == "cancelled"


@pytest.mark.parametrize("engine", [original, previous, store])
def test_replacement_is_atomic_across_all_supported_generations(db, engine):
    register(engine, db, FIRST)
    change(engine, db, FIRST)
    with pytest.raises(ValueError):
        register(store, db, SECOND, FIRST, "ORG-TEST00000002")
    register(store, db, SECOND, FIRST)
    before = db.read_bytes()
    with pytest.raises(ValueError):
        change(store, db, SECOND, callback=lambda _: "0"*64)
    assert db.read_bytes() == before
    assert change(store, db, SECOND, "cancel")["state"] == "cancelled"
    register(store, db, THIRD, FIRST)
    assert change(store, db, THIRD)["state"] == "active"
    assert change(store, db, THIRD, "release")["state"] == "active"
    states = {r["order_id"]: r["state"] for r in store.listing(db)}
    assert states == {FIRST: "replaced", SECOND: "cancelled", THIRD: "active"}
    with pytest.raises(ValueError):
        register(store, db, FOURTH, FIRST)


@pytest.mark.parametrize("older,newer", [(0, 1), (0, 2), (1, 2)])
def test_unrecognised_release_and_backwards_chain_fail_closed(db, older, newer):
    register(store, db, FIRST)
    change(store, db, FIRST)
    register(store, db, SECOND, FIRST)
    change(store, db, SECOND)
    for code in ["unknown", registry.RELEASES[older]]:
        with sqlite3.connect(db) as con:
            con.execute("UPDATE orders SET release=CASE WHEN order_id=? THEN ? ELSE ? END",
                        (FIRST, registry.RELEASES[newer], code))
        before = db.read_bytes()
        dest = db.parent / "copy.db"
        with pytest.raises(ValueError):
            store.listing(db)
        with pytest.raises(ValueError):
            store.snapshot(db, dest)
        with pytest.raises(ValueError):
            change(store, db, SECOND, "cancel")
        assert not dest.exists() and db.read_bytes() == before


def test_no_competing_replacement_drafts_and_no_activation_after_cancellation(db):
    register(previous, db, FIRST)
    change(previous, db, FIRST)
    start = Barrier(2)

    def race(number):
        start.wait(timeout=5)
        try:
            return register(store, db, number, FIRST)["order_id"]
        except ValueError as exc:
            assert str(exc) == store.ADVICE["replacement"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        won, = [n for n in pool.map(race, (SECOND, THIRD)) if n]
    change(store, db, FIRST, "cancel")
    with pytest.raises(ValueError):
        change(store, db, won)
    assert change(store, db, won, "cancel")["state"] == "cancelled"


@pytest.mark.parametrize("engine", [original, previous])
def test_school_status_challenge_interprets_all_historical_states(db, engine):
    dispatch = register(engine, db, FIRST)["dispatch_sha256"]
    req = db.parent / "request.json"
    req.write_bytes(status.request(dispatch))
    req.chmod(0o600)

    def respond(step, expected):
        target = db.parent / f"{step}.json"
        result = call(db, "respond", "--request", req, "--output", target,
                      error="transition" if expected == "draft" else None)
        if expected == "draft":
            assert not target.exists()
        else:
            assert result["signing_required"] and result["state"] == expected
            assert json.loads(target.read_bytes())["state"] == expected

    respond(0, "draft")
    change(engine, db, FIRST)
    register(store, db, SECOND, FIRST)
    respond(1, "active")
    change(store, db, SECOND)
    respond(2, "replaced")


def test_report_rejects_unknown_releases_and_never_includes_private_fields(db):
    register(store, db, FIRST)
    rows = store.listing(db)
    report = registry.report.render(rows, store.utc()).decode()
    assert PIN not in report and all(code in report for code in registry.RELEASES)
    rows[0]["release"] = "unknown"
    with pytest.raises(ValueError):
        registry.report.render(rows, store.utc())
