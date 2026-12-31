"""Run the 81c570880dc0 lab and two independent loopback seat processes on a fresh Mac.

Only synthetic accounts are created. The result keeps checks and fixed UI fixtures,
not addresses, private room requests, live identifiers, original diagnostics or code.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import traceback
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_attachment_update as release
import check_installed_operations as operations
from check_fast_classroom_upgrade import local_docker, grader_for, verify_grader
from test_classroom_readiness_live import _trial_tls
from scripts import build_service_lab_tools as lab
from scripts.classroom_accept.seat import LABELS
from scripts.qa_files import _cli_path, _read

lesson, kit = operations.lesson, operations.kit
TARGET = "macos-arm64"
VERSION = "81c570880dc0"
SAMPLE = "2026-01-01T00:00:00Z"
CARDS = ("next", "external", "portal", "workers", "backup", "validation", "exports")


def digest(data):
    return sha256(data).hexdigest()


def inspect(app, commands, edition):
    folder = app.stage / "lab"
    folder.mkdir(mode=0o700)
    program = folder / "Lab.pyz"
    program.write_bytes(commands[0])
    assert _read(program, 1 << 20) == commands[0]
    ticket = secrets.token_hex(16)
    dest = app.stage / "inspection"
    proc = subprocess.run([sys.executable, "-ISB", program, "--expect", edition, "--target", TARGET,
                           "--ticket", ticket, "--save"], input=f"{app.root}\n{dest}\n".encode(),
                          capture_output=True, cwd=folder, env=app.env, timeout=470)
    assert proc.stdout == _read(dest / "report.json", 4096)
    report = json.loads(proc.stdout)
    if proc.returncode or not report["ok"]:
        print("inspection", *(report[k] for k in ("installation", "packages", "routes", "portal")), flush=True)
        raise AssertionError
    assert report["ticket"] == ticket and report["edition"] == edition
    assert report["schema"] == "autograde.inspection.v1" and report["target"] == TARGET
    assert report["scope"] == "live" and report["production_approved"] is False and report["release"] == VERSION
    assert report["installation"] == report["packages"] == "verified" and report["routes"] == "passed"
    assert report["portal"] == "ok" and report["internal"] == report["https"] == []
    rounds = dict.fromkeys(("before", "https", "after"), dict.fromkeys(("health", "student", "instructor"), "ok"))
    assert report["rounds"] == rounds
    cdx = _read(dest / "installed.cdx.json", 2 << 20)
    props = {r["name"]: r["value"] for r in json.loads(cdx)["metadata"]["properties"]}
    assert props["autograde:input-bom-sha256"] == lab.BOM_PINS[edition + "-" + TARGET]
    assert props["autograde:license-review-complete"] == "false"
    request = _read(dest / "room.json", 4096)
    room = json.loads(request)
    assert digest(request) == report["room"]
    assert all(room[k] == report[k] for k in ("ticket", "edition", "target", "release", "checked_at"))
    for role in ("web", "api"):
        url = room[role + "_url"]
        assert url == getattr(app, role).public_base_url and re.fullmatch(r"https://127\.0\.0\.1:[1-9]\d{0,4}", url)
        assert url.encode() not in proc.stdout
    counts = {k: report[k] for k in ("present", "tools", "optional", "notices")}
    assert all(type(value) is int and value >= 0 for value in counts.values())
    sample = dict(schema="autograde.inspection.v1", edition=edition, target=TARGET, release=VERSION, scope="live",
                  installation="verified", packages="verified", routes="passed", portal="ok", internal=[], https=[],
                  rounds=rounds, ticket="a"*32, checked_at=SAMPLE, room="f"*64, ok=True, production_approved=False,
                  **counts)
    assert dict(report, ticket=sample["ticket"], room=sample["room"], checked_at=SAMPLE) == sample
    return request, sample, digest(cdx)


def station(app, command, request, seat, *, trusted):
    with TemporaryDirectory(dir=app.stage, prefix="seat-") as temp:
        folder = Path(temp)
        (folder / "room.json").write_bytes(request)
        (folder / "Seat.pyz").write_bytes(command)
        assert _read(folder / "Seat.pyz", 1 << 20) == command
        env = {"PATH": "/usr/bin:/bin", "HOME": str(folder)}
        if trusted:
            env["SSL_CERT_FILE"] = str(app.stage / "ca.pem")
        argv = [sys.executable, "-ISB", "Seat.pyz", seat, "--match"]
        options = dict(cwd=folder, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=130)
        mismatch = subprocess.run([*argv, "0"*64], **options)
        assert mismatch.returncode == 2 and not mismatch.stdout and not list(folder.glob("seat-*.json"))
        proc = subprocess.run([*argv, digest(request)], **options)
        assert proc.returncode == int(not trusted)
        row = json.loads(proc.stdout)
        assert row["room"] == digest(request) and re.fullmatch(r"[a-f0-9]{32}", row["run"])
        result = folder / ("seat-" + seat + "-" + row["run"] + ".json")
        assert set(os.listdir(folder)) == {"Seat.pyz", "room.json", result.name}
        assert _read(result, 4096) == proc.stdout and not result.stat().st_mode & 0o077
        sample = dict(schema="autograde.seat-result.v1", seat=seat, room="f"*64, os="macos",
                      checked_at=SAMPLE, run=("1" if seat == "A" else "2" if trusted else "3")*32,
                      checks=dict.fromkeys(LABELS, "ok" if trusted else "tls"), ok=trusted, production_approved=False)
        assert len(LABELS) == 8 and dict(row, room=sample["room"], checked_at=SAMPLE, run=sample["run"]) == sample
    assert not folder.exists()
    return row["run"], sample


def readiness(app, demo, admin, teacher, base):
    board, status = operations.BOARD, lesson.STATUS
    teacher.request(status + "/status", expected=(403,))
    teacher.request(board + "/diagnostics.json", expected=(403,))
    assert "점검 전" in lesson._notice(teacher, base)
    token = demo["field"](admin.request(board), "csrf")
    admin.request(status, form=dict(csrf=token, python_check="yes"), expected=(303,))
    deadline = time.monotonic() + 100
    while True:
        current = admin.request(status + "/status")
        if not current["checking"] and current["checked_at"]:
            break
        assert time.monotonic() < deadline
        time.sleep(.3)
    diagnostic = admin.request(board + "/diagnostics.json")
    check = diagnostic["readiness"]
    assert diagnostic["schema"] == "autograde-operations-v1"
    assert diagnostic["installation"]["state"] == "matched"
    pin = diagnostic["installation"]["fingerprint"]
    assert pin == app.release.rsplit("-", 1)[1]
    assert check["checked_at"] == current["checked_at"] and check["state"] == current["state"] == "ready"
    assert check["schema"] == "autograde-classroom-readiness-v1" and check["python_available"] is True
    assert check["stale"] is check["checking"] is False and 0 < check["fresh_for_seconds"] <= 300
    assert "점검 통과" in lesson._notice(teacher, base)
    items = {c["id"]: c for c in check["checks"]}
    assert set(items) == set(CARDS) and len(items) == len(check["checks"]) == 7
    assert all(c["state"] == "ok" and c["checked_at"] for c in items.values())
    assert "정답 100점, 오답 0점" in items["validation"]["summary"]
    cards = []
    for key in CARDS:
        reasons = ["python_passed"] if key == "validation" else []
        assert items[key].get("reasons", []) == reasons
        cards.append(dict(id=key, state="ok", title=key, summary="", actions=[], reasons=reasons,
                          checked_at=SAMPLE, details=[]))
    return dict(schema="autograde-operations-v1", installation=dict(state="matched", fingerprint=pin),
                readiness=dict(schema="autograde-classroom-readiness-v1", state="ready", python_available=True,
                               checked_at=SAMPLE, checking=False, stale=False, fresh_for_seconds=300,
                               retry_after_seconds=0, checks=cards))


def run(args):
    dest, edition = args.output, args.operator
    assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/test", str(dest))
    assert dest.parent.resolve(strict=True) == dest.parent and not os.path.lexists(dest)
    assert dest.parent.stat().st_uid == os.getuid() and not dest.parent.stat().st_mode & 0o077
    assert not any(dest.is_relative_to(p.resolve()) for p in (args.offline, args.media, ROOT))
    assert not any(os.getenv(k) for k in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG"))
    endpoint = local_docker()
    args.image = grader_for(TARGET)
    assert args.image == operations.progress.IMAGE
    lesson.RunnerImageAvailabilityChecker().check(lesson.normalize_runner_image(args.image))
    _, archives, proof = release.material(args.media)
    args.archive, args.sha256 = archives[edition, 2], release.release.INSTALLERS[edition, 2]
    assert proof["target_commit"].startswith(VERSION)
    commands = lab.tools(args.media)
    assert [digest(data) for data in commands] == [
        "ad1dc8429ff53a4abc21ac06e8ae1533dd44f70c857de411a5178baacc024acb",
        "5e6b8d15e8832b30674b167d5692fd7cfa790d96776177e38181084fb9fa622e",
    ]
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    with kit.exclusive_rehearsal(), kit.qa_run.attempt(dest, args.media, mac_grading=True) as (stage, log):
        with patch.object(kit, "_certificate", _trial_tls):
            app = kit.Installation(stage, args, log)
        assert log["source_commit"] == proof["target_commit"] and log["modified"] is False
        assert log["google_available"] is (edition == "google")
        assert digest(json.dumps(app.manifest, sort_keys=True).encode()) == lab.MANIFESTS[edition]
        app.env["DOCKER_HOST"] = endpoint
        verify_grader(TARGET, app.env, stage)
        app.install()
        owner, faculty = secrets.token_urlsafe(26), secrets.token_urlsafe(26)
        app.accounts(owner, faculty)
        with app.serving():
            assert app.invoke("setup-status")["first_admin"] == "service-active"
        app.backup(0, receipts=0)
        with app.serving():
            admin, teacher, base, course = lesson._section(app, demo, owner, faculty)
            request, report, bom = inspect(app, commands, edition)
            a, first = station(app, commands[1], request, "A", trusted=True)
            bad, tls = station(app, commands[1], request, "B", trusted=False)
            b, second = station(app, commands[1], request, "B", trusted=True)
            assert len({a, b, bad}) == 3
            print("Lab + both loopback seats matched, TLS and wrong digest refused", flush=True)
            result = readiness(app, demo, admin, teacher, base)
            print("7/7 with Python 100 and 0", flush=True)
            progress = operations.progress.check(app, demo, admin, teacher, base, course)
            assert progress["latest"] == 60 and progress["previous_best"] == 100
            assert progress["report_progress"]["versions"] == 3 and progress["report_progress"]["peer_isolated"]
        app.backup(0, receipts=2)
        assert app.invoke("status")["running"] is False
        assert commands == lab.tools(args.media)
        assert digest(_read(args.archive, 34 << 20)) == args.sha256
        assert len(log["routes"]) == 2 and all(r == dict.fromkeys(LABELS, True)
                                                for pair in log["routes"] for r in pair.values())
        log.clear()
        log.update(edition=edition, target=TARGET, release=VERSION, archive_sha256=args.sha256,
                   lab_sha256=digest(commands[0]), seat_sha256=digest(commands[1]), installed_bom_sha256=bom,
                   trial_sha256=digest(_read(Path(__file__), 64 << 10)), synthetic=True, local_https=True,
                   physical_seats=False, external_provider=False, distinct_seat_runs=True, wrong_digest_refused=True,
                   tls_failure_and_recovery=True, seat_folders_removed=True, verified_backups=2, stopped=True,
                   privileged_diagnostics_denied=True, mfa=True, readiness_passed=7, python_validation=[100, 0],
                   previous_best=100, latest=60, report_versions=3, peer_isolated=True, local_docker=True,
                   fixtures=dict(report=report, A=first, B=second, tls=tls, operations=result),
                   fixtures_normalized=True, bytes=lesson._size(stage), passed=True, production_approved=False)
    saved = json.loads(_read(dest / "summary.json", 64 << 10))
    if saved["scratch_removed"]:
        assert saved == dict(log, scratch_removed=True) and not os.path.lexists(stage)
    else:
        assert saved == dict(log, scratch_removed=False, retained_empty_directories=4)
        assert lesson._size(stage) == 0 and all(p.is_dir() and not p.is_symlink() for p in stage.rglob("*"))
    print("Verified", edition, VERSION, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--operator", choices=("standard", "google"), required=True)
    cli.add_argument("--offline", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use isolated Python 3.12 -IB on an Apple Silicon test host")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
