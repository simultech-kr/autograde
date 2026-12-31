import importlib.util
import json
import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX QA workspaces")
SOURCE = Path(__file__).resolve().parents[2] / "scripts/maintenance/qa_storage.py"
SPEC = importlib.util.spec_from_file_location("qa_storage", SOURCE)
storage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(storage)

PASS = {"passed": True, "production_approved": False, "note": "private sample"}
KEY = "a" * 16
WORK = "work-" + KEY
CURRENT = dict(schema="busy-success-v1", fingerprint="a" * 64, scratch=WORK)
OLD = dict(schema="busy-retry-v1", fingerprint="b" * 64)
FAIL = dict(schema="web-retry-v1", fingerprint="c" * 64, scratch=WORK, retry_key="d" * 64)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def test_passing_receipt_and_removed_current_scratch_do_not_hide_a_pending_previous_disk(tmp_path):
    path = tmp_path / "build/seat1/hosts/standard"
    write(path / "verified.json", PASS)
    write(path / "summary.json", dict(PASS, scratch_removed=True))
    write(path / f"pending-{KEY}.json", OLD)
    write(path / f"failed-{KEY}.json", FAIL)
    disk = write(path / WORK / "source/root.img", "old")
    stats = storage.inventory(tmp_path)
    assert stats["passed"] == stats["removed"] == stats["pending_tickets"] == stats["pending"] == 1
    assert stats["pending_logical"] == disk.stat().st_size
    assert stats["pending_allocated"] == disk.stat().st_blocks * 512
    assert not stats["waiting"] and not stats["incomplete"]
    disk.unlink()
    stats = storage.inventory(tmp_path)
    assert stats["pending_tickets"] == 1 and stats["pending_logical"] == stats["pending"] == 0


def test_waiting_current_receipt_is_distinct_from_past_busy_and_empty_directory_records(tmp_path):
    path = tmp_path / "build/seat2-wsl"
    write(path / "verified.json", PASS)
    write(path / "waiting.json", CURRENT)
    write(path / WORK / "root.img", "current")
    write(path / WORK / "source/verified.json", PASS)
    for name, status in (("first", {"busy_scratch": True}), ("second", {"retained_empty_directories": 2})):
        write(path / name / "verified.json", PASS)
        write(path / name / "summary.json", dict(PASS, scratch_removed=False, **status))
    stats = storage.inventory(tmp_path)
    assert stats["passed"] == 3 and not stats["removed"]
    assert stats["waiting_tickets"] == stats["waiting"] == stats["busy"] == stats["empty"] == 1
    assert not stats["incomplete"]


def test_only_matching_legacy_stamps_count_and_missing_receipts_do_not_imply_reclaimability(tmp_path):
    path = tmp_path / "build/seat3"
    guest = write(path / "guest1/root.img", "inside")
    write(path / "guest2/root.img", "second")
    write(path / "waiting.json", {"guest1": {"guest1/root.img": storage._stamp(guest.stat())},
                                 "guest2": {"guest2/root.img": "passed"}})
    write(path / "servers/standard/trial" / WORK / "source/root.img", "unmarked")
    stats = storage.inventory(tmp_path)
    assert stats["legacy"] == 1 and stats["other"] == 2 and not stats["passed"]
    guest.write_bytes(b"changed image")
    stats = storage.inventory(tmp_path)
    assert stats["legacy"] == 0 and stats["other"] == 3


def test_partial_or_untrusted_receipts_cannot_authorize_a_status(tmp_path):
    path = tmp_path / "build/seat4"
    write(path / "verified.json", PASS)
    write(path / "summary.json", dict(PASS, scratch_removed=True, note="changed"))
    write(path / f"pending-{KEY}.json", OLD)
    write(path / f"failed-{KEY}.json", FAIL)
    write(path / WORK / "root.img", "original")
    stats = storage.inventory(tmp_path)
    assert not stats["removed"] and not stats["pending_tickets"] and stats["other"] == 1
    assert stats["incomplete"]
    write(path / "summary.json", dict(PASS, scratch_removed=True))
    write(path / f"failed-{KEY}.json", dict(FAIL, scratch="work-" + "b" * 16))
    stats = storage.inventory(tmp_path)
    assert not stats["pending"] and stats["other"] == 1
    assert stats["incomplete"]


@pytest.mark.parametrize("payload", [b"{", b'{"passed":false,"passed":true,"production_approved":false}',
                                     b"[" * 2000, b"x" * (storage.LIMIT + 1)])
def test_invalid_or_oversized_records_leave_other_files_visible(tmp_path, payload):
    path = tmp_path / "build/seat5"
    write(path / WORK / "root.img", "real")
    (path / "verified.json").write_bytes(payload)
    stats = storage.inventory(tmp_path)
    assert stats["incomplete"] and stats["other"] == 1 and not stats["passed"]


def test_skips_links_fifos_and_outside_files_without_reading_disk_images(tmp_path, monkeypatch):
    path = tmp_path / "build/seat6"
    outside = write(tmp_path / "external/guest1/root.img", "external")
    actual = write(path / "guest1/root.img", "actual")
    (path / "verified.json").symlink_to(outside)
    (path / "guest2").symlink_to(outside.parent, target_is_directory=True)
    (path / "guest3").mkdir()
    os.link(outside, path / "guest3/root.img")
    (path / "guest4").mkdir()
    os.mkfifo(path / "guest4/root.img")
    (tmp_path / "build/seat7").symlink_to(outside.parent.parent, target_is_directory=True)
    write(tmp_path / "build/private/guest1/root.img", "outside")
    original = os.open

    def guarded(name, flags, *args, **kwargs):
        assert Path(name).name not in {"root.img", "verified.json"}
        return original(name, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", guarded)
    stats = storage.inventory(tmp_path)
    assert stats["other"] == 1 and stats["other_logical"] == actual.stat().st_size
    assert stats["incomplete"] and not stats["passed"]


def test_read_only_report_never_prints_paths_or_receipt_contents(tmp_path, monkeypatch, capsys):
    path = tmp_path / "build/seat8/protected"
    write(path / "verified.json", PASS)
    write(path / WORK / "source/root.img", "private")
    before = {p: storage._stamp(p.lstat()) for p in tmp_path.rglob("*")}
    inventory = storage.inventory
    monkeypatch.setattr(storage, "inventory", lambda: inventory(tmp_path))
    storage.main([])
    output = capsys.readouterr().out
    assert "시험 통과 기록 1건" in output and "정리 완료 기록 0건" in output and "합계 1개" in output
    assert all(value not in output for value in (str(tmp_path), "protected", "seat8", WORK, "private"))
    with pytest.raises(SystemExit) as error:
        storage.main(["--apply"])
    assert error.value.code == 2
    assert before == {p: storage._stamp(p.lstat()) for p in tmp_path.rglob("*")}
