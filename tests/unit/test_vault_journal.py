"""Second-night behavior and loss of one volume. No production credentials or mounts."""
from hashlib import sha256
import json
from types import SimpleNamespace
import pytest

pytest.importorskip("fcntl")
from scripts.portal_installer import vault as v

j, e, s = v.journal, v.e, v.store


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    folder = tmp_path.resolve()

    def private(name):
        out = folder / name
        out.mkdir(mode=0o700)
        return out

    config = SimpleNamespace(home=private("account"), root=private("server"), storage=private("storage"),
                             ledger=private("ledger"), store_id="a"*32, ledger_id="b"*32)
    monkeypatch.setattr(s, "_separate", lambda *_: True)
    monkeypatch.setattr(j, "safe_devices", lambda *_: None)
    s.initialize(config.storage, config.root, config.store_id)
    s.initialize(config.ledger, config.root, config.ledger_id)
    return config


def generation(cfg, day):
    """Exercise both real directories and SHA-256 receipts, skip only mounted device checks."""
    snapshot = f"202410{day:02}T001500Z-aabbccddeeff"
    folder = cfg.home / "pending"
    folder.mkdir(mode=0o700)
    archive = folder / f"autograde-backup-{snapshot}.tar.gz"
    archive.write_bytes(snapshot.encode())
    archive.chmod(0o600)
    installation = dict(release=e.RELEASE, edition="standard", cpu="amd64", rubrics=True, configuration="2"*64)
    content = dict(schema=1, phase="source", installation=installation,
                   archive=sha256(archive.read_bytes()).hexdigest(), source_check="c"*64, content="e"*64,
                   machine="1"*64, origin="1"*64, counts=dict(receipts=day, results=day, published=1),
                   production_approved=False)
    doc = dict(version=2, publications=dict.fromkeys(e.review.GROUPS, "b"*64), transfer=content)
    j.write(folder/"source.json", doc)
    j.write(folder/"closure.json", dict(schema="autograde-closure-history-v1", tag="a"*64, events={}))
    source = e.base.read_file(folder/"source.json")
    closure = e.base.read_file(folder/"closure.json")
    record = e.record("reserve", doc, dict(snapshot_id=snapshot, created_at=f"2024-10-{day:02}T00:15:00Z"),
                      source, closure, "1"*64, source)
    j.write(folder/"reserve.json", record)
    reserve = dict(record, ok=True, report_sha256=e.base.read_file(folder/"reserve.json"))
    row = j.commit(cfg, archive, folder, reserve)
    j.retire(folder, archive, row, folder.lstat())
    return row


def test_two_nights_remain_independently_verifiable(cfg):
    assert j.latest(cfg) is None
    older = generation(cfg, 1)
    newer = generation(cfg, 2)
    assert not (cfg.home/"pending").exists()
    assert j.inspect(cfg, j.latest(cfg)) == newer
    assert newer["report_sha256"] != older["report_sha256"]
    first = s.verify(cfg.storage, cfg.root, cfg.store_id, older["snapshot_id"], older["report_sha256"])
    assert first["snapshot_id"] == older["snapshot_id"]
    with pytest.raises(e.base.Stop):
        j.inspect(cfg, older)
    with pytest.raises(e.base.Stop, match="clock"):
        generation(cfg, 1)
    assert (cfg.home/"pending"/"source.json").is_file()
    assert j.latest(cfg) == newer


@pytest.mark.parametrize("case", ["archive", "partial", "broken-marker", "different-volume", "absent",
                                   "invalid-ledger", "older-registration", "unpublished", "timestamp"])
def test_do_not_present_older_snapshot_as_latest(cfg, case):
    older, row = generation(cfg, 1), generation(cfg, 2)
    folder = cfg.storage / row["snapshot_id"]
    ledger = cfg.ledger / (row["snapshot_id"] + ".json")
    if case == "archive":
        (folder / s.ARCHIVE).write_bytes(b"corrupted")
    if case == "partial":
        (cfg.storage / ".pending-deadbeef").mkdir(mode=0o700)
    if case == "broken-marker":
        (cfg.ledger / s.MARKER).write_text("changed")
    if case == "different-volume":
        cfg.ledger_id = cfg.store_id
    if case == "absent":
        ledger.unlink()
    if case == "invalid-ledger":
        ledger.write_bytes(e.reports.encode(dict(row, extra=True)))
    if case == "older-registration":
        ledger.write_bytes(e.reports.encode(older))
    if case == "unpublished":
        (folder/"source.json").unlink()
    if case == "timestamp":
        collision = row["snapshot_id"][:-1] + "0"
        (cfg.storage/collision).mkdir(mode=0o700)
        j.write(cfg.ledger/(collision+".json"), row)
    with pytest.raises(e.base.Stop):
        j.inspect(cfg, j.latest(cfg))
    assert (cfg.storage/older["snapshot_id"]/s.ARCHIVE).read_bytes() == older["snapshot_id"].encode()


def test_lost_ledger_write_is_not_success(cfg, monkeypatch):
    first = generation(cfg, 1)
    original = e.reports.write_new

    def interrupted(target, raw):
        if target[1].startswith("202410"):
            raise OSError("offline")
        return original(target, raw)

    monkeypatch.setattr(e.reports, "write_new", interrupted)
    with pytest.raises(OSError):
        generation(cfg, 2)
    assert (cfg.home/"pending"/"reserve.json").is_file()
    assert (cfg.storage / first["snapshot_id"]).exists()
    with pytest.raises(e.base.Stop, match="ledger"):
        j.latest(cfg)


def test_attempt_pointer_cannot_replace_unrelated_receipt(cfg):
    item = cfg.home / "attempt.json"
    j.write(item, dict(ok=False), replace=True)
    j.write(item, dict(ok=True), replace=True)
    assert json.loads(item.read_bytes()) == dict(ok=True)
    with pytest.raises(e.base.Stop):
        j.write(cfg.home / "reserve.json", dict(ok=True), replace=True)
    external = cfg.home / "other.json"
    item.rename(external)
    item.symlink_to(external)
    with pytest.raises(OSError):
        j.write(item, dict(ok=False), replace=True)
    assert json.loads(external.read_bytes()) == dict(ok=True)
