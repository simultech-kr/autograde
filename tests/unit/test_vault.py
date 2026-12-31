"""Exercise the scheduler's gates without service or network access."""
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

pytest.importorskip("fcntl")
from scripts import build_ubuntu_vault as kit
from scripts.portal_installer import vault as v

j, e = v.journal, v.e


def denied(key):
    return pytest.raises(e.base.Stop, match=f"^{key}$")


@pytest.mark.parametrize("at,now,allow", [
    ("18:00", "18:00:00", True), ("18:00", "18:04:59", True), ("18:00", "18:05:00", False),
    ("18:00", "17:59:59", False), ("23:58", "00:02:59", True), ("23:58", "00:03:00", False)])
def test_no_catch_up_outside_window(at, now, allow):
    dt = datetime.fromisoformat("2026-03-01T"+now).replace(tzinfo=timezone.utc)
    if allow:
        v.on_time(at, dt)
    else:
        with denied("window"):
            v.on_time(at, dt)


@pytest.mark.parametrize("args,why", [
    (["suspend", "ubuntu"], "unit"), (["resume", "ubuntu"], "unit"),
    (["unit", "--kind", "timer", "--at", "24:00"], "schedule"),
    (["unit", "--kind", "timer"], "schedule"), (["unit", "--kind", "timer", "--at", "3:00"], "schedule"),
    (["unit", "--kind", "timer", "--at", "03:00", "--at", "04:00"], "input"),
    (["unit", "--kind", "service", "--at", "18:00"], "schedule"),
    (["verify", "--storage", "/do-not-print"], "input"), (["resume", "ubuntu", "--root", "/do-not-print"], "input"),
    (["save", "--no-checks"], "input"), (["unexpected"], "input")])
def test_invalid_cli(args, why, capsys):
    before = os.umask(0o077)
    try:
        assert v.main(args) == 1
    finally:
        os.umask(before)
    out, err = capsys.readouterr()
    result = json.loads(out)
    assert not result["ok"] and not result["restore_authorized"] and not result["production_approved"]
    assert result["error"] == why and not err and "do-not-print" not in out


@pytest.mark.parametrize("confirmation", [0, 2])
def test_must_confirm_maintenance(confirmation):
    with denied("schedule"):
        v.configure(None, None, SimpleNamespace(confirm_interruption=confirmation))


def test_local_same_disk_rejected_before_marking_or_creating_work(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    cfg = SimpleNamespace(home=root / ".autograde-vault", root=root / "install")
    args = SimpleNamespace(at="18:00", storage=root / "storage", ledger=root / "ledger", confirm_interruption=1)
    for folder in (cfg.root, args.storage, args.ledger):
        folder.mkdir(mode=0o700)
    monkeypatch.setattr(v, "healthy", lambda *args: None)
    with denied("storage"):
        v.configure(cfg, "portal", args)
    assert not cfg.home.exists() and not list(args.storage.iterdir()) and not list(args.ledger.iterdir())


@pytest.mark.parametrize("state", ["received", "accepted", "queued", "running", "rejected", "graded",
                                   "published", "assessment_failed", "infra_failed"])
def test_queue(tmp_path, state):
    root = tmp_path.resolve()
    (root/"data").mkdir()
    db = sqlite3.connect(root/"data/state.sqlite3")
    db.execute("CREATE TABLE bundle_submission_requests(state)")
    db.execute("INSERT INTO bundle_submission_requests VALUES (?)", (state,))
    db.commit()
    db.close()
    if state in ("received", "accepted", "queued", "running"):
        with denied("queued"):
            j.idle(root)
    else:
        j.idle(root)


def test_queued_during_shutdown_leaves_no_work_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(e.check, "site", lambda *a: (None, None))
    monkeypatch.setattr(j, "idle", lambda *a: e.require(False, "queued"))
    with denied("queued"):
        v.capture(SimpleNamespace(home=tmp_path.resolve(), root=tmp_path), "dummy")
    assert not (tmp_path / "pending").exists()


@pytest.mark.parametrize("key", ["Id", "FragmentPath", "TimersCalendar", "UnitFileState", "ActiveState",
                                 "NeedDaemonReload", "DropInPaths", "changed-file", "normal"])
def test_validates_live_schedule(tmp_path, monkeypatch, key):
    unit = tmp_path / "autograde-vault@.timer"
    unit.write_text(v.units.render("timer", "18:01" if key == "changed-file" else "18:00"))
    props = dict(Id="autograde-vault@ubuntu.timer", FragmentPath=str(unit), TimersCalendar="OnCalendar=*-*-* 18:00:00 UTC",
                 UnitFileState="enabled", ActiveState="active", NeedDaemonReload="no")
    if key not in ("normal", "changed-file"):
        props[key] = "invalid"
    monkeypatch.setattr(v.units, "UNITS", tmp_path)
    monkeypatch.setattr(v.units, "_trusted", lambda p: p.stat())
    monkeypatch.setattr(v.units, "_system", lambda *a: "\n".join(k+"="+x for k,x in props.items()))
    if key == "normal":
        v.scheduled("18:00", "autograde-portal@ubuntu.service")
    else:
        with denied("schedule"):
            v.scheduled("18:00", "autograde-portal@ubuntu.service")


@pytest.mark.parametrize("field,change", [("age_seconds", 36 * 3600), ("coverage", "closure_changed"),
    ("coverage","publication_changed"), ("coverage","ide_unknown"), ("delta", {}), ("age_seconds", 0)])
def test_never_equate_verified_copy_to_up_to_date(tmp_path, monkeypatch, field, change):
    result = dict(coverage="current", age_seconds=100, snapshot_id="trial",
                  delta=dict(status="same", receipts=0, published=0, results=0))
    result[field] = change
    monkeypatch.setattr(e, "command", lambda *a: result)
    cfg = SimpleNamespace(root=tmp_path)
    assert v.coverage(cfg, dict(snapshot_id="trial"))["changes_detected"] is (change != 0)
    with denied("stale"):
        v.coverage(cfg, dict(snapshot_id="older"))


@pytest.mark.parametrize("bad", ["file", "symlink", "link", "changed", "unexpected", "normal"])
def test_only_retire_verified_local_stage(tmp_path, bad):
    folder = tmp_path.resolve()/"pending"
    folder.mkdir(mode=0o700)
    row = dict(snapshot_id="trial")
    archive = folder/"autograde-backup-trial.tar.gz"
    files = (archive, folder/"source.json", folder/"closure.json", folder/"reserve.json")
    for p, key in zip(files, j.KEYS):
        p.write_bytes(p.name.encode()); p.chmod(0o600)
        row[key] = sha256(p.read_bytes()).hexdigest()
    protected = tmp_path/"keep"
    protected.write_bytes(b"unrelated")
    if bad == "normal":
        j.retire(folder, archive, row, folder.stat())
        assert not folder.exists()
        return
    if bad in ("link", "symlink"):
        archive.unlink()
        if bad == "link":
            os.link(protected, archive)
        else:
            archive.symlink_to(protected)
    elif bad == "unexpected":
        (folder/"extra").touch()
    elif bad == "changed":
        files[-1].write_bytes(b"wrong")
    else:
        files[1].unlink()
    before = sorted(folder.iterdir())
    with pytest.raises(e.base.Stop):
        j.retire(folder, archive, row, folder.stat())
    assert before == sorted(folder.iterdir()) and protected.read_bytes() == b"unrelated"


def test_only_scheduled_tool_requires_enabled_portal():
    raw = kit.kit.build()
    assert sha256(raw).hexdigest() == kit.BASE
    with ZipFile(BytesIO(raw)) as src, ZipFile(BytesIO(kit.build())) as dest:
        for k in src.namelist():
            expected = src.read(k)
            if k == "transfer_check.py":
                assert b'("loaded", "disabled")' in expected
                expected = expected.replace(b'{("loaded", "disabled"), ("not-found", "")}', b'{("loaded", "enabled")}')
            assert dest.read("emergency.py" if k == "__main__.py" else k) == expected
        assert dest.read("__main__.py") == (kit.kit.FOLDER / "vault.py").read_bytes()
