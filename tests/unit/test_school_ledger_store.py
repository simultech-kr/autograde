"""Exercise supplier issuance with private temporary SQLite files and synthetic dispatches."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from hashlib import sha256
import os
import sqlite3
import sys
from threading import Barrier
import time

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional dispatch requires POSIX", allow_module_level=True)

from scripts.school_ledger import store


ORG, OTHER = "ORG-TEST00000001", "ORG-TEST00000002"
FIRST, SECOND, THIRD = ("ORD-TEST0000000" + k for k in "123")
PIN = "SHA256:" + "A" * 43
ISSUER, REVIEWER = "OP-A001", "OP-A002"
REJECTED = (ValueError, OSError)


def digest(order):
    return sha256(order.encode("ascii")).hexdigest()


def register(db, order=FIRST, **overrides):
    fields = dict(order_id=order, institution=ORG, actor=ISSUER, fingerprint=PIN, edition="standard",
                  target="macos-arm64", bind=lambda: digest(order))
    return store.register(db, **{**fields, **overrides})


def change(db, event, order=FIRST, **overrides):
    fields = dict(order_id=order, institution=ORG, actor=REVIEWER, event=event)
    if event == "cancel":
        fields.update(reason="withdrawn")
    else:
        fields.update(verify=lambda row: digest(row["order_id"]))
    return store.transition(db, **{**fields, **overrides})


def orders(db):
    rows = store.listing(db)
    assert isinstance(rows, list)
    table = {row["order_id"]: row for row in rows}
    assert len(table) == len(rows)
    return table


def events(row):
    history = row["history"]
    assert row["created_at"] == history[0]["at"]
    assert row["updated_at"] == history[-1]["at"]
    for entry in history:
        datetime.strptime(entry["at"], "%Y-%m-%dT%H:%M:%SZ")
    return [entry["event"] for entry in history]


@pytest.fixture
def db(tmp_path):
    home = tmp_path.resolve() / "공급사 장부"
    home.mkdir(mode=0o700)
    path = home / "ledger.sqlite3"
    store.init(path)
    assert store.listing(path) == []
    return path


def test_release_requires_validated_dispatch_and_preserves_history(db):
    row = register(db)
    assert row == orders(db)[FIRST]
    assert row["state"] == "draft" and row["release"] == "3405e7cc80d5"
    assert row["dispatch_sha256"] == digest(FIRST)
    assert row["institution"] == ORG and row["target"] == "macos-arm64" and row["edition"] == "standard"
    assert row["replaces"] is row["replaced_by"] is None
    assert events(row) == ["draft"]
    checked = []

    def verify(record):
        checked.append((record["order_id"], record["dispatch_sha256"]))
        return digest(FIRST)

    assert change(db, "activate", verify=verify)["state"] == "active"
    latest = change(db, "release", verify=verify)
    assert latest["state"] == "active" and events(latest) == ["draft", "activate", "release"]
    assert checked == [(FIRST, digest(FIRST))] * 2
    assert [event["actor"] for event in latest["history"]] == [ISSUER, REVIEWER, REVIEWER]
    assert all(event["reason"] is None for event in latest["history"])
    latest["history"].clear()
    assert events(orders(db)[FIRST]) == ["draft", "activate", "release"]


@pytest.mark.parametrize("field,value", [
    ("institution", "ORG-1234"), ("institution", "ORG-" + "Z" * 25), ("institution", FIRST),
    ("order_id", "ORD-abcdefgh1234"), ("order_id", "ORD-TEST00000001\n"), ("order_id", ORG),
    ("actor", "OP-ABC"), ("actor", "OP-" + "A" * 25), ("actor", "test@example.org"),
    ("edition", "enterprise"), ("target", "ubuntu"), ("fingerprint", "invalid"),
])
def test_invalid_registration_never_stages_files(db, field, value):
    with pytest.raises(REJECTED):
        register(db, bind=lambda: pytest.fail("unexpected draft"), **{field: value})
    assert not orders(db)


@pytest.mark.parametrize("value", [None, True, "a" * 63, "F" * 64, "0" * 64 + "\n"])
def test_invalid_draft_digest_does_not_consume_the_number(db, value):
    with pytest.raises(REJECTED):
        register(db, bind=lambda: value)
    assert not orders(db)
    assert register(db)["state"] == "draft"


def test_draft_callback_failure_is_retryable(db):
    def error():
        raise OSError("staging unavailable")

    with pytest.raises(REJECTED):
        register(db, bind=error)
    assert register(db)["order_id"] == FIRST
    assert events(orders(db)[FIRST]) == ["draft"]


def test_dispatch_digest_cannot_be_reused_for_another_order(db):
    register(db)
    first = change(db, "cancel")
    with pytest.raises(REJECTED):
        register(db, SECOND, institution=OTHER, bind=lambda: digest(FIRST))
    assert orders(db) == {FIRST: first}
    assert register(db, SECOND)["dispatch_sha256"] == digest(SECOND)


@pytest.mark.parametrize("event", ["activate", "release", "cancel"])
def test_wrong_institution_and_unknown_order_cannot_change_a_record(db, event):
    register(db)
    if event == "release":
        change(db, "activate")
    before = orders(db)
    for invalid in (dict(institution=OTHER), dict(order_id=SECOND), dict(actor="anonymous")):
        with pytest.raises(REJECTED):
            change(db, event, **invalid)
        assert orders(db) == before


@pytest.mark.parametrize("event", ["activate", "release"])
@pytest.mark.parametrize("fault", ["absent", "wrong-dispatch", "exception"])
def test_verification_failure_rolls_back_even_when_replacing(db, event, fault):
    register(db)
    change(db, "activate")
    register(db, SECOND, replaces=FIRST)
    before = orders(db)

    def verify(row):
        if fault == "exception":
            raise ValueError("unverified")
        return digest(FIRST if event == "activate" else SECOND)

    with pytest.raises(REJECTED):
        change(db, event, SECOND if event == "activate" else FIRST, verify=None if fault == "absent" else verify)
    assert orders(db) == before
    assert change(db, "activate", SECOND)["state"] == "active"
    assert orders(db)[FIRST]["state"] == "replaced"


def test_replacement_is_atomic_and_allows_a_new_target_for_the_same_school(db):
    register(db)
    original = change(db, "activate")
    register(db, SECOND, replaces=FIRST, target="ubuntu-amd64", edition="google")
    assert orders(db)[FIRST] == original
    change(db, "activate", SECOND)
    first, second = (orders(db)[key] for key in (FIRST, SECOND))
    assert first["state"] == "replaced" and first["replaced_by"] == SECOND
    assert second["state"] == "active" and second["replaces"] == FIRST
    assert second["target"] == "ubuntu-amd64" and second["edition"] == "google"
    assert events(first) == ["draft", "activate", "replace"]
    assert events(second) == ["draft", "activate"]
    for event in ("activate", "release", "cancel"):
        with pytest.raises(REJECTED):
            change(db, event)
    assert orders(db) == {FIRST: first, SECOND: second}


@pytest.mark.parametrize("state", ["absent", "draft", "cancelled", "replaced", "other-school"])
def test_replacement_requires_an_active_record_of_the_same_school(db, state):
    if state != "absent":
        register(db)
    if state not in ("absent", "draft"):
        change(db, "activate")
    if state == "cancelled":
        change(db, "cancel")
    if state == "replaced":
        register(db, SECOND, replaces=FIRST)
        change(db, "activate", SECOND)
    before = orders(db)
    with pytest.raises(REJECTED):
        register(db, THIRD, institution=OTHER if state == "other-school" else ORG, replaces=FIRST)
    assert orders(db) == before


def test_cancel_draft_keeps_previous_active_and_number_reserved(db):
    register(db)
    first = change(db, "activate")
    register(db, SECOND, replaces=FIRST)
    change(db, "cancel", SECOND, reason="mistake")
    with pytest.raises(REJECTED):
        register(db, SECOND, institution=OTHER)
    assert orders(db)[FIRST] == first
    register(db, THIRD, replaces=FIRST)
    change(db, "activate", THIRD)
    assert orders(db)[FIRST]["replaced_by"] == THIRD
    assert orders(db)[SECOND]["state"] == "cancelled"


@pytest.mark.parametrize("reason", ("mistake", "lost", "withdrawn", "changed", "other"))
def test_cancel_is_terminal_and_reason_is_recorded(db, reason):
    register(db)
    change(db, "activate")
    row = change(db, "cancel", reason=reason)
    assert row["state"] == "cancelled" and row["history"][-1]["reason"] == reason
    assert events(row) == ["draft", "activate", "cancel"]
    for event in ("activate", "release", "cancel"):
        with pytest.raises(REJECTED):
            change(db, event)
    with pytest.raises(REJECTED):
        register(db)
    assert orders(db)[FIRST] == row


@pytest.mark.parametrize("event,overrides", [
    ("release", {}), ("replace", {}), ("unknown", {}),
    ("cancel", {"reason": None}), ("cancel", {"reason": "staff member's note"}),
])
def test_rejected_actions_do_not_leave_audit_entries(db, event, overrides):
    draft = register(db)
    with pytest.raises(REJECTED):
        change(db, event, **overrides)
    assert orders(db)[FIRST] == draft


def race(names, attempt):
    gate = Barrier(len(names))

    def worker(name):
        gate.wait(timeout=10)
        try:
            attempt(name)
        except REJECTED:
            return False
        return True

    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        return list(pool.map(worker, names))


def test_concurrent_duplicate_number_reaches_binder_once(db):
    staged = []

    def attempt(name):
        def bind():
            staged.append(name)
            time.sleep(.035)
            return digest(name)
        register(db, institution=name, bind=bind)

    results = race((ORG, OTHER), attempt)
    assert sum(results) == 1
    assert staged == [(ORG, OTHER)[results.index(True)]]
    row, = orders(db).values()
    assert row["institution"] == staged[0] and row["dispatch_sha256"] == digest(staged[0])
    assert events(row) == ["draft"]


def test_concurrent_replacements_leave_exactly_one_active_successor(db):
    register(db)
    change(db, "activate")

    def attempt(name):
        register(db, name, replaces=FIRST)
        change(db, "activate", name)

    results = race((SECOND, THIRD), attempt)
    assert sum(results) == 1
    winner = (SECOND, THIRD)[results.index(True)]
    table = orders(db)
    assert [k for k, row in table.items() if row["state"] == "active"] == [winner]
    assert table[FIRST]["replaced_by"] == winner
    assert events(table[FIRST]) == ["draft", "activate", "replace"]


def test_cancel_and_replacement_activation_serialize(db):
    register(db)
    change(db, "activate")
    register(db, SECOND, replaces=FIRST)
    replaced, cancelled = race(("activate", "cancel"),
                               lambda event: change(db, event, SECOND if event == "activate" else FIRST))
    assert replaced != cancelled
    table = orders(db)
    assert table[FIRST]["state"] == ("replaced" if replaced else "cancelled")
    assert (table[SECOND]["state"] == "active") is replaced


def test_existing_file_is_not_overwritten_and_absent_db_is_not_created(db):
    register(db)
    before = orders(db)
    with pytest.raises(REJECTED):
        store.init(db)
    assert orders(db) == before
    absent = db.with_name("missing.sqlite3")
    with pytest.raises(REJECTED):
        store.listing(absent)
    assert not absent.exists()
    assert db.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("kind", ["file-link", "directory-link", "hard-link", "public-file", "public-directory"])
def test_only_private_direct_files_are_accepted(db, kind):
    register(db)
    candidate = db
    if kind == "file-link":
        candidate = db.with_name("alias")
        candidate.symlink_to(db)
    elif kind == "directory-link":
        parent = db.parent.with_name("alias")
        parent.symlink_to(db.parent, target_is_directory=True)
        candidate = parent / db.name
    elif kind == "hard-link":
        os.link(db, db.with_name("alias"))
    elif kind == "public-file":
        db.chmod(0o644)
    else:
        db.parent.chmod(0o755)
    before = db.read_bytes()
    with pytest.raises(REJECTED):
        store.listing(candidate)
    with pytest.raises(REJECTED):
        register(candidate, SECOND)
    assert db.read_bytes() == before


def test_receipt_status_matches_the_exact_issued_digest(db):
    register(db)
    for unknown in (digest(SECOND), digest(FIRST)):
        with pytest.raises(REJECTED), store.status_for(db, unknown):
            pytest.fail("missing and draft orders have no issued status")
    first = change(db, "activate")
    register(db, SECOND, replaces=FIRST)
    with store.status_for(db, digest(FIRST)) as row:
        assert row == first
    change(db, "activate", SECOND)
    change(db, "cancel", SECOND, reason="lost")
    with store.status_for(db, digest(FIRST)) as row:
        assert row["state"] == "replaced" and row["replaced_by"] == SECOND
    with store.status_for(db, digest(SECOND)) as row:
        assert row["state"] == "cancelled" and row["history"][-1]["reason"] == "lost"


def test_snapshot_and_pinned_restore_are_independent_and_preserve_history(db):
    register(db)
    change(db, "activate")
    change(db, "release")
    register(db, SECOND, replaces=FIRST, target="ubuntu-arm64")
    change(db, "activate", SECOND)
    expected = orders(db)
    backup, restored = (db.with_name(name + ".sqlite3") for name in ("backup", "restored"))
    saved = store.snapshot(db, backup)
    assert saved == dict(records=2, sha256=sha256(backup.read_bytes()).hexdigest())
    assert backup.stat().st_mode & 0o077 == 0
    change(db, "cancel", SECOND)
    recovered = store.snapshot(backup, restored, expected=saved["sha256"])
    assert recovered == dict(records=2, sha256=sha256(restored.read_bytes()).hexdigest())
    assert restored.stat().st_mode & 0o077 == 0
    assert orders(restored) == orders(backup) == expected
    change(restored, "release", SECOND)
    assert orders(backup) == expected
    assert orders(db)[SECOND]["state"] == "cancelled"


def test_snapshot_rejects_wrong_pin_existing_output_and_leftover_journal(db):
    register(db)
    backup = db.with_name("backup.sqlite3")
    before = db.read_bytes()
    with pytest.raises(REJECTED):
        store.snapshot(db, backup, expected=digest("wrong"))
    assert not backup.exists()
    with pytest.raises(REJECTED):
        store.snapshot(db, db)
    journal = backup.with_name(backup.name + "-journal")
    journal.write_bytes(b"interrupted")
    with pytest.raises(REJECTED):
        store.snapshot(db, backup)
    assert journal.read_bytes() == b"interrupted" and not backup.exists()
    assert db.read_bytes() == before


def test_partial_replacement_history_is_not_reported_or_backed_up(db):
    register(db)
    change(db, "activate")
    register(db, SECOND, replaces=FIRST)
    change(db, "activate", SECOND)
    con = sqlite3.connect(db)
    try:
        with con:
            con.execute("DELETE FROM history WHERE order_id=? AND event='activate'", (SECOND,))
    finally:
        con.close()
    backup = db.with_name("backup.sqlite3")
    with pytest.raises(REJECTED):
        store.listing(db)
    with pytest.raises(REJECTED):
        store.snapshot(db, backup)
    assert not backup.exists()
