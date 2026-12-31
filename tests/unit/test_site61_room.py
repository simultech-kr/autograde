"""The numbered-seat workflow uses synthetic observations only. Never contact a classroom."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.site55 import probe
from scripts.site55.catalog import LABELS, GUIDANCE
from scripts.site61 import cli, receipt

PORTAL = "https://portal.acme.test"
API = "https://api.acme.test:20000"
VISIT = "bad0" * 8
NOW = 1800000000
OK = dict.fromkeys(LABELS, "ok")
TARGET = sha256(f"{VISIT}\n{PORTAL}\n{API}".encode()).hexdigest()
BASE = ["--portal-url", PORTAL, "--api-url", API, "--visit", VISIT, "--room-size", "3"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    fake = Mock(return_value=OK)
    monkeypatch.setattr(probe, "observe", fake)
    monkeypatch.setattr(cli, "time", SimpleNamespace(time=lambda: NOW))
    return fake


def row(seat=1, size=3, now=NOW, **checks):
    return receipt.create(VISIT, size, seat, PORTAL, API, {**OK, **checks}, now)


def compare(*entries, size=3):
    return receipt.compare(map(receipt.encode, entries), room_size=size, visit=VISIT,
                           portal=PORTAL, api=API, now=NOW)


def test_room_wire_format():
    item = row()
    assert list(item) == ["schema", "release", "visit", "room_size", "seat", "target", "run",
                          "checked_at", "checks", "passed", "production_approved"]
    assert item["schema"] == "autograde.room-seat.v1" and item["release"] == "R10.49.61"
    assert item["target"] == TARGET == receipt.fingerprint(VISIT, PORTAL.upper() + ":443/", API + "/")
    assert list(item["checks"]) == list(LABELS) and len(LABELS) == 10
    assert item["passed"] is True and item["production_approved"] is False
    raw = receipt.encode(item)
    assert raw.isascii() and raw.endswith(b"\n") and b"acme.test" not in raw and b" " not in raw
    assert receipt.validate(raw, visit=VISIT, room_size=3, target=TARGET, now=NOW) == item


@pytest.mark.parametrize("size", [2, 20, 40, 60])
def test_all_seats_in_numeric_order_without_identifiers(size, offline):
    entries = [row(n, size) for n in reversed(range(1, size + 1))]
    result = compare(*entries, size=size)
    assert result["checked"] == list(range(1, size + 1))
    assert result["affected"] == result["missing"] == []
    assert result["passed"] is True and result["production_approved"] is False
    assert list(result["checks"]["ide_api"]) == [str(n) for n in range(1, size + 1)]
    rendered = json.dumps(result) + cli.describe(result)
    assert all(value not in rendered for value in (PORTAL, API, TARGET, VISIT, entries[0]["run"]))
    offline.assert_not_called()


@pytest.mark.parametrize("code", [c for c in GUIDANCE if c != "ok"])
def test_issue_groups_and_missing_seat(code):
    report = compare(row(3, public_next=code), row(1, public_next=code))
    assert report["missing"] == [2] and report["affected"] == [1, 3] and not report["passed"]
    assert report["checks"]["public_next"] == {"1": code, "3": code}
    text = cli.describe(report)
    assert "결과 없음 · 2" in text and "좌석 1, 3" in text and text.count(GUIDANCE[code]) == 1


@pytest.mark.parametrize("edit", [
    dict(schema="autograde.seat.v1"), dict(release="R10.49.60"), dict(room_size=True),
    dict(room_size=3.0), dict(room_size=4), dict(seat=True), dict(seat="1"), dict(seat=0),
    dict(seat=4), dict(seat=2.0), dict(target="0" * 64), dict(visit="0" * 32),
    dict(run=VISIT.upper()), dict(run=12), dict(checked_at=True), dict(checked_at=NOW + 121),
    dict(checked_at=NOW - 7201), dict(checked_at=float(NOW)), dict(production_approved=0),
    dict(production_approved=True), dict(checks=list(OK)), dict(checks=dict(OK, javascript="hello")),
    dict(checks=dict(OK, javascript=True)), dict(checks=dict(OK, extra="ok")), dict(checks={}),
    dict(checks=dict(reversed(list(OK.items())))), dict(passed=1), dict(passed=False), dict(extra="leak"),
])
def test_wrong_room_or_unexpected_fields_fail_closed(edit):
    with pytest.raises(receipt.Invalid):
        compare(dict(row(), **edit))


def test_refuses_duplicate_fields_noncanonical_or_large_inputs():
    raw = receipt.encode(row())
    for invalid in (raw[:-1], raw + b" ", raw.replace(b'"seat":1', b'"seat":1,"seat":1'),
                    raw.replace(b'"public_api":"ok"', b'"public_api":"ok","public_api":"ok"'),
                    b"\xef\xbb\xbf" + raw, b"\xff", b"[" * 4000, b"x" * 4097, b"", b"[]", None):
        with pytest.raises(receipt.Invalid):
            receipt.validate(invalid, visit=VISIT, room_size=3, target=TARGET, now=NOW)


def test_seat_run_and_timestamp_conflicts_are_not_merged():
    a = row()
    for conflict in (row(), dict(row(2), run=a["run"])):
        with pytest.raises(receipt.Invalid, match="duplicate"):
            compare(a, conflict)
    assert compare(row(now=NOW - 7200), row(2), row(3))["passed"]
    assert compare(row(now=NOW + 120), row(2), row(3))["passed"]
    with pytest.raises(receipt.Invalid, match="time"):
        compare(row(now=NOW - 7200), row(2, now=NOW + 1))
    assert compare(row(2))["missing"] == [1, 3] and not compare(row(2))["passed"]


@pytest.mark.parametrize("opts", [
    [], ["--seat", "0"], ["--seat", "4"], ["--seat", "1.0"], ["--seat", "A"], ["--seat", "１"],
    ["--seat", "1", "--seat=2"], ["--ask-seat", "--seat", "1"], ["--ask-seat", "--report", "x.json"],
    ["--ask-seat", "--ask-seat"], ["--seat", "1", "--room-size=3"], ["--compare"], ["--compare", "a", "--seat", "1"],
    ["--compare", "a", "--report", "b.json"], ["--seat", "1", "--report", "x.txt"],
    ["--seat", "2", "--report", "../outside.json"], ["--seat", "1", "--debug", "secret"],
    ["--seat", "2", "--json", "--json"], ["--seat", "2", "--port", "bad"],
])
def test_invalid_invocation_never_probes(opts, offline):
    with pytest.raises(receipt.Invalid):
        cli.execute(BASE + opts)
    offline.assert_not_called()


@pytest.mark.parametrize("index,value", [
    (1, "http://portal.acme.test"), (1, "https://private@portal.acme.test"), (3, PORTAL + ":443/"),
    (3, API + "/wrong"), (3, "https://private:18080"), (5, VISIT.upper()), (5, "secret"),
    (7, "1"), (7, "61"), (7, "2e1"), (7, "00"), (7, "-2"), (7, " 2"),
])
def test_invalid_context_never_prompts(index, value, monkeypatch, offline):
    args = BASE.copy()
    args[index] = value
    monkeypatch.setattr(cli, "ask_seat", lambda *_: pytest.fail("unexpected prompt"))
    with pytest.raises(receipt.Invalid):
        cli.execute(args + ["--ask-seat"])
    offline.assert_not_called()


def test_prompt_writes_one_exclusive_file_per_run_and_handles_repeat(tmp_path, monkeypatch, offline, capsys):
    home = tmp_path.resolve()
    monkeypatch.chdir(home)
    monkeypatch.setattr(sys, "stdin", io.StringIO("02\n2\n"))
    a, b = [cli.execute(BASE + ["--ask-seat"]) for _ in range(2)]
    assert a["seat"] == b["seat"] == 2 and a["run"] != b["run"]
    assert len(list(home.glob("*.json"))) == 2
    for item in (a, b):
        path = home / f'seat-02-{item["run"]}.json'
        assert receipt.read(path) == receipt.encode(item)
        if os.name != "nt":
            assert not path.stat().st_mode & 0o077
    assert offline.call_count == 2 and offline.call_args.args == (PORTAL, API)
    captured = capsys.readouterr()
    assert not captured.out and captured.err.count("좌석 번호") == 2


def test_human_prompt_retries_without_leaking_input(tmp_path, monkeypatch, offline, capsys):
    monkeypatch.chdir(tmp_path.resolve())
    stream = io.StringIO("PRIVATE\n9\n3\n")
    stream.isatty = lambda: True
    monkeypatch.setattr(sys, "stdin", stream)
    assert cli.execute(BASE + ["--ask-seat"])["seat"] == 3
    offline.assert_called_once()
    assert "PRIVATE" not in capsys.readouterr().err


@pytest.mark.parametrize("value", ["", "0\n", "4\n", "secret\n", " " * 200 + "1\n"])
def test_redirected_bad_input_does_not_probe(monkeypatch, value, offline):
    monkeypatch.setattr(sys, "stdin", io.StringIO(value))
    with pytest.raises(receipt.Invalid, match="seat"):
        cli.execute(BASE + ["--ask-seat"])
    offline.assert_not_called()


def test_file_order_exclusion_and_comparison_do_not_depend_on_filename(tmp_path, offline):
    home = tmp_path.resolve()
    files = [str(home / f"confidential-{i}.json") for i in (3, 2, 1)]
    for n, path in enumerate(files, 1):
        cli.execute(BASE + ["--seat", str(n), "--report", path])
    with pytest.raises(receipt.Invalid, match="exists"):
        cli.execute(BASE + ["--seat", "1", "--report", files[0]])
    result = cli.execute(BASE + ["--compare", *reversed(files)])
    assert result["passed"] and result["checked"] == [1, 2, 3]
    assert "confidential" not in cli.describe(result)
    with pytest.raises(receipt.Invalid, match="duplicate"):
        cli.execute(BASE + ["--compare", *files[:2], files[0]])
    assert offline.call_count == 3


def test_reject_linked_input_and_existing_output(tmp_path, offline):
    folder = tmp_path.resolve()
    existing = folder / "a.json"
    existing.write_bytes(receipt.encode(row()))
    alias = folder / "b.json"
    os.link(existing, alias)
    with pytest.raises(receipt.Invalid, match="path"):
        cli.execute(BASE + ["--compare", str(alias)])
    if os.name != "nt":
        link = folder / "c.json"
        link.symlink_to(existing)
        with pytest.raises(receipt.Invalid):
            cli.execute(BASE + ["--seat", "2", "--report", str(link)])
    offline.assert_not_called()


def test_old_arguments_delegate_even_if_not_a_room(monkeypatch):
    mocked = Mock(return_value=2)
    monkeypatch.setattr(cli.pair, "main", mocked)
    for args in (["--new-visit"], BASE[:-2] + ["--seat", "A", "--report", "a.json"],
                 BASE[:-2] + ["--compare", "a", "b"]):
        assert cli.main(args) == 2
        mocked.assert_called_with(args)


@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or getattr(os, "getuid", lambda: 1)() == 0,
                    reason="A non-admin Python 3.12 host is required")
def test_real_isolated_main_exit_codes_and_redaction(tmp_path):
    folder = tmp_path.resolve()
    root = Path(__file__).resolve().parents[2]
    program = """
import sys
sys.path[:0] = [sys.argv.pop(1), sys.argv.pop(1)]
from scripts.site55 import probe
from scripts.site55.catalog import LABELS
from scripts.site61 import cli
def mock(web, api):
    if 'private' in web:
        raise RuntimeError('SECRET')
    return dict.fromkeys(LABELS, 'ok')
probe.observe = mock
raise SystemExit(cli.main(sys.argv[1:]))
"""

    def run(*options, stdin=""):
        proc = subprocess.run([sys.executable, "-ISB", "-c", program, str(root), str(root / "src"),
                               *options, "--json"], capture_output=True, input=stdin.encode(), cwd=folder, timeout=10)
        assert all(value not in proc.stdout + proc.stderr for value in (b"SECRET", b"acme.test", str(folder).encode()))
        return proc.returncode, json.loads(proc.stdout)

    rc, result = run(*BASE, "--ask-seat", stdin="1\n")
    assert rc == 0 and result["seat"] == 1
    rc, result = run(*BASE, "--compare", next(folder.glob("*.json")))
    assert rc == 2 and result["missing"] == [2, 3]
    rc, result = run(*BASE, "--seat", "2", "--typo", "SECRET")
    assert rc == 1 and result["error"] == "arguments"
    args = BASE.copy()
    args[1] = "https://private.acme.test"
    rc, result = run(*args, "--seat", "3")
    assert rc == 1 and result["error"] == "internal"
