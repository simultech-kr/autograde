"""Verify numbered seats against a disposable .61 Mac HTTPS classroom on both sides of a restore.

The fresh installation and the replacement have independent room visits. Never use a live
server or a real student. All seat processes run serially from this one test machine.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_mac_ide_recovery as mac
import check_site55_install as pair
from scripts import build_site55 as kit
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require
from scripts.site61 import receipt


def capture(seats, size):
    """Every command has a new HTTPS client and writes its own private report."""
    prefix = ("--room-size", str(size))
    target = receipt.fingerprint(seats.visit, *seats.origins)
    records = []
    for n in range(1, size + 1):
        before = int(time.time())
        reply = f"{n}\n".encode("ascii")
        if n == 1:
            # A pipe is deliberately non-interactive. A bad number must fail
            # before either HTTPS access or writing a report, then retry afresh.
            invalid = seats.command(*prefix, "--ask-seat", reply=b"0\n1\n")
            _require(invalid.returncode == 1 and json.loads(invalid.stdout)["error"] == "seat",
                     "Unexpected seat number accepted")
        response = seats.command(*prefix, "--ask-seat", reply=reply)
        _require(response.returncode in (0, 2), "Seat command failed")
        row = receipt.validate(response.stdout, visit=seats.visit, room_size=size, target=target, now=int(time.time()))
        _require(row["seat"] == n and row["checked_at"] >= before, "Seat number or time differs")
        for key, code in row["checks"].items():
            if code != "ok":
                raise pair.SeatError(str(n), key, code)
        _require(response.returncode == 0 and row["passed"], "Unsuccessful observation")
        path = seats.home / f"seat-{n:02d}-{row['run']}.json"
        _require(receipt.read(path) == response.stdout, "Different seat receipt")
        records.append(path)
    return records


def compare(seats, records):
    size = len(records)
    flags = ("--room-size", str(size), "--compare")
    inputs = [receipt.read(path) for path in records]
    expected = receipt.compare(inputs, visit=seats.visit, room_size=size, portal=seats.origins[0],
                               api=seats.origins[1], now=int(time.time()))
    complete = seats.command(*flags, *reversed(records))
    _require(expected["passed"] is True and complete.returncode == 0
             and complete.stdout == receipt.encode(expected), "Room comparison failed")
    partial = seats.command(*flags, *records[1:])
    missing = json.loads(partial.stdout)
    _require(partial.returncode == 2 and missing["missing"] == [1] and not missing["passed"], "Unreported seat")
    repeated = seats.command(*flags, records[0], records[0])
    _require(repeated.returncode == 1 and json.loads(repeated.stdout)["error"] == "duplicate", "Duplicate seat")
    _require([receipt.read(p) for p in records] == inputs, "Comparison altered records")
    return dict(seats=size, passed=len(expected["checked"]), checks_per_seat=len(expected["checks"]),
                missing_detected=True, duplicate_refused=True, offline_comparison=True, number_retry=True)


def rehearse(media, work, tool, edition, *, installed=None):
    app = work / "app"
    app.mkdir(mode=0o700)
    pin = sha256(kit.program(release=61)).hexdigest()
    seats = pair.Seats(work, tool, pin, release=61)
    install = mac.field.account.install
    real_proxy = install._proxy
    runs = []

    @contextmanager
    def observe(root, config, env, web):
        # No change to the installed profile. The separate 30-day test certificate lets
        # us check renewal warnings in the normal proxy and healthy seats on the same ports.
        normal = seats.proxy_config(root, config, web)
        test = SimpleNamespace(public_base_url=web.public_base_url, demo_tls_context=seats.context)
        with real_proxy(root, normal, env, test):
            seats.observe()
            visit = secrets.token_hex(16)
            with patch.object(seats, "visit", visit):
                runs.append((visit, capture(seats, [20, 40][len(runs)])))
        with real_proxy(root, config, env, web):
            yield

    with patch.object(install, "_proxy", observe):
        report = mac.trial(media, app, edition)
    _require(len(runs) == 2 and report["restored"] and report["clean_stops"] == 2
             and report["student_latest_and_previous_best"] == [60, 100], "Check replacement")
    if installed is not None:
        installed(report)
    pair._check_shutdown(seats.origins)
    seats.compare()
    observed = []
    for visit, records in runs:
        with patch.object(seats, "visit", visit):
            observed.append(compare(seats, records))
    with patch.object(seats, "visit", runs[1][0]):
        wrong = seats.command("--room-size", "20", "--compare", *runs[0][1])
        _require(wrong.returncode == 1 and json.loads(wrong.stdout)["error"] == "visit", "Reused visit")
    return dict(release=receipt.VERSION, edition=edition, tool_sha256=pin, platform="macos-arm64",
                server_sha256=mac.current.DELIVERIES[f"Autograde-Server-{receipt.VERSION}-{edition}-macos-arm64.zip"],
                loopback=True, synthetic=True, physical_seats=False, external_google_account_tested=False,
                restored=True, clean_stops=2, latest=60, previous_best=100, new_visit_required=True,
                pair_checked=True, fresh=observed[0], replacement=observed[1])


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--tool", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    opts = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.getuid() == os.geteuid() != 0 and sys.platform == "darwin", "Use Python 3.12 -IB on Mac")
    _require(opts.tool.name == kit.identify(61)[1] and _read(opts.tool, 256 << 10) == kit.program(release=61),
             "Check the release tool")
    with qa_run.attempt(opts.output, opts.media) as (scratch, summary):
        result = rehearse(opts.media, scratch, opts.tool, opts.edition)
        size = sum(p.stat().st_size for p in scratch.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(passed=True, production_approved=False, result=result, temporary_file_bytes=size)
    print("Fresh and restored HTTPS room probes verified · " + opts.edition)


if __name__ == "__main__":
    os.umask(0o077)
    main()
