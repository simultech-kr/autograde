"""Versioned supplier register, current receiver and cross-platform evidence."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import sys
from threading import Barrier
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional delivery uses POSIX paths", allow_module_level=True)

from scripts.deadlines_school import distribution as d, registry, report
from scripts.school_ledger import store as old
from scripts.school_dispatch import receipt as earlier
from test_deadlines_delivery import media


ORG = "ORG-TEST00000001"
PIN = "SHA256:" + "A" * 43
FIRST, SECOND, OTHER = [f"ORD-TEST{n:08d}" for n in (1, 2, 3)]
store = registry.store


def register(source, db, number, **extra):
    return source.register(db, actor="OP-TEST", institution=ORG, order_id=number, edition="standard",
                           target="macos-arm64", fingerprint=PIN, bind=lambda: sha256(number.encode()).hexdigest(),
                           **extra)


def change(source, db, number, event="activate"):
    extra = dict(reason="lost") if event == "cancel" else dict(verify=lambda row: row["dispatch_sha256"])
    return source.transition(db, actor="OP-TEST", institution=ORG, order_id=number, event=event, **extra)


@pytest.fixture()
def db(tmp_path):
    path = tmp_path.resolve() / "school.sqlite3"
    old.init(path)
    register(old, path, FIRST)
    change(old, path, FIRST)
    return path


def test_frozen_profiles_unchanged_and_existing_rows_remain_original(db):
    assert d.kit.receipt is d.receipt and d.kit.receipt is not earlier
    assert d.receipt.VERSION == "3d1ca87cd4ba" and earlier.VERSION == "3405e7cc80d5"
    assert old.receipt is earlier and old._audit is not store._audit
    baseline = db.read_bytes()
    assert store.listing(db) == old.listing(db)
    assert db.read_bytes() == baseline
    with pytest.raises(ValueError, match="이전 판"):
        change(store, db, FIRST, "release")
    assert register(store, db, SECOND, replaces=FIRST)["release"] == d.VERSION
    assert change(store, db, SECOND)["state"] == "active"
    assert change(store, db, SECOND, "release")["state"] == "active"
    rows = {r["order_id"]: r for r in store.listing(db)}
    assert rows[FIRST]["state"] == "replaced" and rows[FIRST]["release"] == d.PREVIOUS
    assert rows[SECOND]["replaces"] == FIRST
    assert rows[SECOND]["history"][1]["at"] == rows[FIRST]["history"][-1]["at"]
    with sqlite3.connect(db) as connection:
        assert dict(connection.execute("SELECT order_id,release FROM orders")) == {FIRST: d.PREVIOUS, SECOND: d.VERSION}
        assert connection.execute("PRAGMA user_version").fetchone()[0] == old.VERSION
    with pytest.raises(ValueError):
        old.listing(db)


def test_unknown_or_reversed_versions_are_never_accepted(db):
    register(store, db, SECOND, replaces=FIRST)
    change(store, db, SECOND)
    for before, after in ((d.PREVIOUS, "unrecognised"), (d.VERSION, d.PREVIOUS)):
        with sqlite3.connect(db) as con:
            con.execute("UPDATE orders SET release=CASE order_id WHEN ? THEN ? ELSE ? END", (FIRST, before, after))
        with pytest.raises(ValueError):
            store.listing(db)
        with pytest.raises(ValueError):
            store.snapshot(db, db.with_suffix(".copy"))
        assert not db.with_suffix(".copy").exists()


@pytest.mark.parametrize("prior", [None, FIRST])
def test_old_drafts_must_be_retired_before_new_issue(db, prior):
    register(old, db, SECOND, replaces=prior)
    with pytest.raises(ValueError, match="이전 판"):
        change(store, db, SECOND)
    with pytest.raises(ValueError) as exc:
        register(store, db, OTHER, replaces=SECOND)
    assert str(exc.value) == store.ADVICE['replacement']
    assert change(store, db, SECOND, "cancel")["state"] == "cancelled"
    assert register(store, db, OTHER, replaces=prior)["state"] == "draft"
    assert change(store, db, OTHER)["state"] == "active"
    rows = {r["order_id"]: r for r in store.listing(db)}
    assert rows[FIRST]["state"] == ("replaced" if prior else "active")
    assert rows[SECOND]["state"] == "cancelled"


def test_retiring_an_unissued_replacement_keeps_the_original(db):
    register(store, db, SECOND, replaces=FIRST)
    assert change(store, db, SECOND, "cancel")["state"] == "cancelled"
    assert register(store, db, OTHER, replaces=FIRST)["state"] == "draft"
    items = {r["order_id"]: r for r in store.listing(db)}
    assert items[FIRST]["state"] == "active" and not items[FIRST]["replaced_by"]
    assert change(store, db, FIRST, "cancel")["state"] == "cancelled"
    with pytest.raises(ValueError):
        change(store, db, OTHER)


def test_only_one_pending_cross_release_replacement(db):
    start = Barrier(2)

    def attempt(number):
        start.wait(timeout=5)
        try:
            register(store, db, number, replaces=FIRST)
        except ValueError as exc:
            assert str(exc) == store.ADVICE["replacement"]
            return False
        return True
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, [SECOND, OTHER])) == [False, True]
    assert sorted(r["state"] for r in store.listing(db)) == ["active", "draft"]


def test_report_does_not_include_fingerprint_or_unknown_versions(db):
    register(store, db, SECOND, replaces=FIRST)
    data = store.listing(db)
    html = report.render(data, store.utc()).decode()
    assert PIN not in html and d.VERSION in html and d.PREVIOUS in html
    assert 'id="release"' in html and "직전 판" in html and "학생별 마감판" in html
    data[0]["release"] = "unknown"
    with pytest.raises(ValueError):
        report.render(data, store.utc())


def test_new_archive_has_only_guided_receiver_and_uses_local_digest(media):
    files, archive, base, supplement, config = d.payload(media)
    assert d.digest(archive) == d._index()["zip_sha256"]
    assert d.digest(base) == d.order.original.CATALOG and d.digest(supplement) == d.order.CATALOG
    assert len(config["entries"]) == 12 and len(config["pages"]) == 6
    assert set(files) == {d.TOOL, "START.html", "SHA256SUMS"}
    with ZipFile(BytesIO(archive)) as z:
        assert sorted(z.namelist()) == sorted("tool/" + name for name in files)
    with ZipFile(BytesIO(files[d.TOOL])) as z:
        main = z.read("__main__.py")
        assert b"sha256(read(Path(sys.argv[0])" in main and b"from desk import main" in main
        assert not any(n.endswith((".db", ".pub", ".zip", ".sig", ".pem")) for n in z.namelist())


def test_reviewed_package_cannot_repair_or_overwrite_media(media, tmp_path):
    folder = tmp_path.resolve()
    archive = folder / d.ZIP
    with pytest.raises((ValueError, OSError)):
        d.build(media, archive, check=True)
    assert not list(folder.iterdir())
    result = d.build(media, archive)
    assert result == d.build(media, archive, check=True) and not result["includes_order"]
    with pytest.raises(ValueError):
        d.build(media, archive)
    other = folder / d.FOLDER / "START.html"
    previous = other.read_bytes()
    other.write_bytes(b"x")
    with pytest.raises(ValueError):
        d.build(media, archive, check=True)
    other.write_bytes(previous)
    archive.write_bytes(b"truncated")
    with pytest.raises(ValueError):
        d.build(media, archive, check=True)
    assert archive.read_bytes() == b"truncated"


def test_modified_index_and_nested_target_refused(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    media = root / "media"
    sub = media / "nested"
    sub.mkdir(parents=True)
    with pytest.raises(ValueError):
        d.build(media, sub / d.ZIP)
    edited = root / "index.json"
    edited.write_bytes(d.INDEX.read_bytes() + b"\n")
    monkeypatch.setattr(d, "INDEX", edited)
    with pytest.raises(ValueError):
        d._index()


@pytest.mark.parametrize("target", ["macos-arm64", "ubuntu-arm64", "ubuntu-amd64"])
def test_prepared_from_current_archive_with_signatures_and_status(target):
    index = d._index()
    record = json.loads(d.INDEX.with_name("school-" + target + ".json").read_text())
    assert record["target"] == target and record["release"] == index["release"]
    assert record["temporary_removed"] and record["synthetic_only"] and not record["institution_orders"]
    assert record["offline_ubuntu_container"] == target.startswith("ubuntu-")
    for key, count in (("standard", 505), ("google", 506)):
        data = record["profiles"][key]
        assert data["digest_zip"] == index["zip_sha256"] and data["digest_tool"] == d.PIN
        assert data["signatures"] == 4 and data["verified_files"] == 11
        assert data["prepared_server_files"] == count and data["prepared_files"] == count + 17
        assert data["cli_runs"] == 14 and data["stale_replies_refused"] == 2
        assert data["grader_hash"] == d.kit.school_grader.PINS[target.split("-")[1]]
        assert not (data["installed"] or data["service_started"] or data["production_approved"])
        assert all(data[k] for k in ("passed", "offline_verified", "grader_verified", "issuer_bound_to_tool",
                                     "cancelled_blocked", "replaced_blocked", "waiting_resume", "partial_refused",
                                     "overwrite_refused", "unchanged"))


def test_actual_command_and_dashboard_snapshots():
    cli, ui = [json.loads(d.INDEX.with_name(n + ".json").read_text()) for n in ("registry", "board")]
    assert cli["passed"] and cli["records"] == 2 and cli["temporary_removed"]
    assert "activate/support" in cli["actions"] and "confirm/outdated" in cli["actions"]
    assert cli["linked_in_transaction"] and cli["restore_matches"] and cli["active_until_verified"]
    assert ui["layouts"] == 24 and ui["combined_filters"] and ui["linked_versions"]
    assert ui["screenshot_sha256"] == d.digest(d.INDEX.with_name("registry.png").read_bytes())
