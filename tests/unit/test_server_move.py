"""Exercise the transfer gates and durable replay without provisioning Ubuntu."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest

pytest.importorskip("pwd")
from scripts.portal_installer import transfer_check as check

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "isolated/classroom_vm"))
import check_server_move as move
sys.path.pop(0)


@pytest.mark.parametrize("stamp", ["", 1, None, "2025-02-31", "2025-01-01T00:00:00", "invalid"])
def test_invalid_backup_clock_blocks_transfer(stamp):
    with pytest.raises(check.base.Stop, match="^stage$"):
        check.check_clock({"last_success_at": stamp})


def test_machine_behind_the_backup_gets_a_specific_action():
    now = datetime.now(timezone.utc)
    with pytest.raises(check.base.Stop, match="^clock$"):
        check.check_clock({"last_success_at": (now + timedelta(days=1)).isoformat()})
    check.check_clock({"last_success_at": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z")})


def pair():
    common = dict(transfer="3"*64, systemd=255, docker="29.1.3")
    return [
        dict(common, score=60, length=12, machine="a"*64, boot="b"*64, cert="c"*64,
             archive="d"*64, proof="f"*64),
        dict(common, score=100, checked_receipts=2, machine="6"*64, boot="7"*64, cert="8"*64)
    ]


def encode(rows):
    result = []
    for events, row in zip(move.EVENTS, rows):
        raw = json.dumps(row, separators=(",", ":"), sort_keys=True)
        proof = "proof-" + sha256(raw.encode()).hexdigest()
        serial = "".join("[boot] " + s + "\n" for s in events + [proof]) + "VZ OK\nSTOP\n"
        result.append(dict(serial=serial, raw=raw))
    return result


@pytest.fixture
def common():
    return {"boot_candidate.py": (move.HERE / "boot_candidate.py").read_bytes(), "Autograde-Transfer.pyz": b"test"}


@pytest.mark.parametrize("field", ["machine", "cert", "boot", "transfer", "score", "checked_receipts", "docker", "secret"])
def test_even_a_consistent_log_must_match_the_required_transfer(common, field):
    a, b = pair()
    b[field] = a.get(field, 1) if field != "transfer" else "0"*64
    if field == "docker":
        b[field] = "29.1.2"
    with pytest.raises(ValueError):
        move.verify(common, encode([a, b]))


@pytest.mark.parametrize("change", ["missing", "not_stopped", "extra", "stale", "order"])
def test_incomplete_runs_do_not_authorize_cleanup(common, change):
    data = encode(pair())
    if change == "missing":
        data.pop()
    elif change == "order":
        data.reverse()
    elif change == "not_stopped":
        data[0]["serial"] = data[0]["serial"].replace("STOP", "HALT")
    elif change == "extra":
        data[1]["serial"] = "[boot] failure\n" + data[1]["serial"]
    else:
        data[1]["raw"] = data[1]["raw"].replace("100", "60")
    with pytest.raises(ValueError):
        move.verify(common, data)


def test_replay_requires_cleanup_and_same_installer_inputs(tmp_path, monkeypatch, common):
    monkeypatch.setattr(move, "materials", lambda _: common)
    data = encode(pair())
    verified = dict(move.verify(common, data), temporary_file_bytes=30 << 30)
    assert verified["distinct_machines"] and not verified["production_approved"]
    assert verified["source"]["boot_candidate.py"] != verified["target"]["boot_candidate.py"]
    assert b"init-admin" not in move.provision(common["boot_candidate.py"])
    (tmp_path / "evidence.json").write_bytes(move.encode(data))
    (tmp_path / "verified.json").write_bytes(move.encode(verified))
    summary = tmp_path / "summary.json"
    summary.write_bytes(move.encode(dict(verified, scratch_removed=False)))
    with pytest.raises(ValueError):
        move.replay(tmp_path, None)
    summary.write_bytes(move.encode(dict(verified, scratch_removed=True)))
    assert move.replay(tmp_path, None) == verified
    common["Autograde-Transfer.pyz"] += b"updated"
    with pytest.raises(ValueError):
        move.replay(tmp_path, None)
