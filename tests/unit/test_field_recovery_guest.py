"""Offline checks only. No systemd, Docker, process launch, or OS signal calls."""
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest


FILE = Path(__file__).resolve().parents[1] / "isolated/classroom_vm/practice/field_recovery_guest.py"


@pytest.fixture()
def guest():
    return runpy.run_path(str(FILE))


def test_recovery_is_never_armed_on_a_regular_host(guest):
    assert guest["PAYLOAD"] is None
    with pytest.raises(ValueError):
        guest["load_engine"]()
    with pytest.raises(ValueError):
        guest["crash"](None, -1)


def outcome():
    return dict(schema="autograde.queue.v1", release="d833beb51633", scope="site", production_approved=False,
                ok=True, engine="ready", code="resolved", samples=3, elapsed_seconds=11,
                checked_at="2026-12-29T03:00:00+00:00",
                counts=dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0),
                follow=dict(tracked=1, completed=1, published=1, held=0, unresolved=0))


@pytest.mark.parametrize("field, invalid", [
    ("schema", "autograde.queue.v0"), ("release", "R10.49.62"), ("scope", "course"),
    ("production_approved", True), ("engine", "offline"), ("ok", False), ("code", "quiet"),
    ("samples", 4), ("elapsed_seconds", True), ("elapsed_seconds", 3), ("elapsed_seconds", 151),
    ("checked_at", "missing"), ("extra", 1), ("follow.completed", True), ("follow.tracked", 2),
    ("follow.published", 0), ("follow.held", 1), ("follow.unresolved", 1), ("counts.waiting", 1),
    ("counts.running", 1), ("counts.latest", 1), ("counts.older", 1), ("counts.blocked", 1),
    ("counts.other_failures", 1),
])
def test_observation_matches_one_tracked_completion(guest, field, invalid):
    row = outcome()
    guest["check_result"](json.dumps(row), 3)
    if "." in field:
        group, key = field.split(".")
        row[group][key] = invalid
    else:
        row[field] = invalid
    with pytest.raises(ValueError):
        guest["check_result"](json.dumps(row), 3)


@pytest.mark.parametrize("bad", [b"secret-submission-body\n", b"failure leaked secret\n",
                                 b"unexpected private-code\n", b"unexpected HTTP401 secret\n",
                                 b"failure AssertionError 17,81\n", b"unexpected HTTP409\n"])
def test_traces_keep_only_approved_frames(guest, monkeypatch, capsys, bad):
    notice = guest["notice"]
    monkeypatch.setitem(notice.__globals__, "line", lambda stream, timeout: bad)
    with pytest.raises(ValueError):
        notice(SimpleNamespace(stdout=None), "baseline")
    output = capsys.readouterr()
    assert not output.err
    if b"secret" in bad or b"private" in bad:
        assert not output.out
    else:
        assert output.out == "[FIELD] " + bad.decode()


@pytest.mark.parametrize("second,success", [
    (b"[queue:2] interrupted ready\n", True),
    (b"[queue:2] resolved ready\n", False),
    (b"[queue:2] waiting ready\n", False),
    (b"[queue:3] interrupted ready\n", False),
    (b"[queue:2] interrupted ready extra\n", False),
])
def test_explicit_recovery_keeps_the_failed_receipt_until_retry(guest, monkeypatch, second, success):
    watch = guest["Watch"](SimpleNamespace(stderr=None, returncode=0, communicate=lambda timeout: (
        json.dumps(outcome()).encode(), b"")))
    lines = iter((b"[queue:1] engine offline\n", second, b"[queue:3] resolved ready\n"))
    monkeypatch.setitem(watch.until.__globals__, "line", lambda stream, timeout: next(lines))
    watch.until("engine offline")
    if not success:
        with pytest.raises(ValueError):
            watch.until("interrupted ready")
        return
    watch.until("interrupted ready")
    watch.until("resolved ready")
    assert watch.samples == 3
