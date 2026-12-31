"""Install the .62 all-in-one ZIP twice on a disposable Apple Silicon Mac.

Use the preloaded ARM64 grader and synthetic HTTPS seats only. Both empty
installations use the unpacked .62 compact ZIP directly. No upgrade here.
"""
from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys
from traceback import walk_tb
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

import check_classroom61_install as prior
import check_setup_first_class as install
import check_site61_install as room
from check_mac_receipt_continuity import proxy_ports
from check_mac_receipt_recovery import _compact
from institution_guard import exclusive_rehearsal
from receipt_installed_files import inspect_receipt_files
from scripts.maintenance import qa_run
from scripts.portal_update import receipt_install as release
from scripts.qa_files import _cli_path, _read, _require

TARGET = "macos-arm64"
mac, field = room.mac, room.mac.field


def compare_visits(seats, visits):
    room.pair._check_shutdown(seats.origins)
    seats.compare()
    summaries = []
    for visit, paths in visits:
        with patch.object(seats, "visit", visit):
            summaries.append(room.compare(seats, paths))
    with patch.object(seats, "visit", visits[1][0]):
        wrong = seats.command("--room-size", "20", "--compare", *visits[0][1])
        assert wrong.returncode == 1 and json.loads(wrong.stdout)["error"] == "visit"
    fresh, replacement = summaries
    assert fresh["passed"] == 20 and replacement["passed"] == 40
    return dict(seat_release=seats.version, tool_sha256=seats.pin, pair_checked=True,
                new_visit_required=True, physical_seats=False, fresh=fresh, replacement=replacement)


def install_twice(dest, work, edition, pins):
    # Only the seat diagnostic is .61. Check the byte identity of each actual installer input.
    seat_name = "seats/" + room.kit.identify(61)[1]
    seat_pin = sha256(room.kit.program(release=61)).hexdigest()
    assert pins[seat_name] == seat_pin
    seats = room.pair.Seats(work, dest / seat_name, seat_pin, release=61)
    compact, digest = _compact(edition, TARGET)
    assert pins["server/" + compact] == digest
    assert pins["server/Autograde-Setup.pyz"] == release.SETUP_PIN
    assert pins["server/Autograde-Operate.pyz"] == release.OPERATIONS_PIN
    server = dest / "server"
    args = SimpleNamespace(kits=server, release=62, edition=edition, page=server / "START.html",
                           tool=server / "Autograde-Setup.pyz", sha256=release.SETUP_PIN,
                           operations=server / "Autograde-Operate.pyz", operations_sha256=release.OPERATIONS_PIN)
    stage = work / "app/trial"
    stage.mkdir(mode=0o700, parents=True)
    root = stage / "s"
    visits, starts, classes, payloads, history, scores = [], [], [], [], [], []
    proxy, course, navigate = install._proxy, install._course, install._portal_navigation
    auth, upgrade = field.first.institution, field.account.upgrade
    login = auth._login

    @contextmanager
    def observed(path, config, env, web):
        # Normal certificate for seats, then the short-lived readiness fixture.
        assert path == root
        normal = seats.proxy_config(path, config, web)
        site = SimpleNamespace(public_base_url=web.public_base_url, demo_tls_context=seats.context)
        with proxy(path, normal, env, site):
            seats.observe()
            visit = secrets.token_hex(16)
            with patch.object(seats, "visit", visit):
                visits.append((visit, room.capture(seats, (20, 40)[len(visits)])))
        with proxy(path, config, env, web), field.seat.activity_route(web):
            check = mac._probe(path, web, 62, {62: release})
            check.update(inspect_receipt_files(path, 62))
            assert check["release"] == release.VERSION and check["receipt_recovery_enabled"]
            starts.append(check)
            yield

    def first_class(source, path, env, web, api, owner, image):
        logins = []

        def teacher(demo, server, user, password):
            client, location = login(demo, server, user, password)
            assert user == "owner" and server is web
            logins.append((demo, client))
            return client, location

        with patch.object(auth, "_login", teacher):
            state = course(source, path, env, web, api, owner, image)
        (demo, client), = logins
        material = upgrade._publish_material(demo["field"], client, web, state.course)
        student, csrf = install._login(demo, web, "990001", state.pin)
        upgrade._check_material(student, state.course, material[0], received=False)
        student.request("/student/api/logout", form={"csrf": csrf})
        classes.append((state.course, state.assignment, material))
        return state

    class Operations(install.OperationsTrial):
        def request(self, action, *params, **kwargs):
            reply = super().request(action, *params, **kwargs)
            if action in ("restore", "rehearse") and reply["ok"]:
                assert reply["ide_history"] == mac.IDE_HISTORY
                assert reply["official"] == {"receipts": 2, "results": 2, "published": 2}
                assert reply["roster_compared"] and reply["roster_counts"]["platform_enrollments"] == 1
                assert not reply["started"] and reply["checks"]["external_digest_checked"]
                history.append(action)
            return reply

        def snapshot(self, vault, reference):
            assert reference == root / "data"
            self.request("status", ok=False, expected_code="stopped")
            (key, task, _), = classes
            data = mac.inspect_files(root, key, task, seed=not payloads)
            if payloads:
                assert payloads[0] == data
            payloads.append(data)
            return super().snapshot(vault, reference)

    def navigation(path, teacher, student, key, **options):
        info = navigate(path, teacher, student, key, **options)
        (course_key, assignment, (material, collection, commit)), = classes
        assert key == course_key
        field.board(teacher.server, teacher.cookie, expected=403)
        assert b"<code>" + commit + b"</code>" in teacher.request(collection)
        upgrade._check_material(student, key, material, received=True)
        field.check_student_score(student, key, assignment, [60, 100])
        scores.append([60, 100])
        return info

    with (patch.object(field.seat.assets, "_route", field.seat.seat_route),
          patch.multiple(install, compact_release={62: release}.__getitem__, _ports=proxy_ports,
                         browser_profile=partial(prior.original._browser, expected=release.VERSION),
                         OperationsTrial=Operations, _proxy=observed, _course=first_class,
                         _portal_navigation=navigation)):
        report = install.run_trial(stage, args)
    assert len(visits) == len(starts) == len(payloads) == report["clean_stops"] == 2
    assert starts[0] == starts[1] and report["release"] == release.VERSION
    assert report["page_sha256"] == pins["server/START.html"] and report["kit_sha256"] == digest
    assert report["wheel_sha256"] == release.WHEEL and report["server_sha256"] == release.ARCHIVES[edition]
    assert report["operations_sha256"] == release.OPERATIONS_PIN and report["tool_sha256"] == release.SETUP_PIN
    assert report["portal_and_api_history"] == [60, 100, 60] and scores == [[60, 100]]
    assert report["previous_best"] == 100 and report["google_local_check"] is (edition == "google")
    assert history == ["rehearse", "restore", "rehearse"]
    for key in ("ok", "check_root_absent", "installed", "inspected", "web_build_verified", "build_change_refused",
                "reinstall_refused", "backup_rehearsed", "restored", "second_restore_rejected",
                "replacement_backup_verified", "previous_ide_session_revoked", "mfa_login", "csv_zip_verified"):
        assert report[key] is True
    assert mac.inspect_files(root, *classes[0][:2]) == payloads[0]
    return dict(report, **compare_visits(seats, visits), installed_starts=starts, latest=60,
                upgrade_applied=False, ide_history=mac.IDE_HISTORY, operations_history=history,
                content_and_download_history_preserved=True, operations_denied_for_faculty=403)


def trial(media, work, edition):
    from scripts import build_classroom62 as kit

    product, dest = work / "product", work / "unpacked"
    record = kit.build(media, product, TARGET, edition)
    assert record["release"] == release.VERSION and record["verified"] and not record["production_approved"]
    assert kit.build(media, product, TARGET, edition, check=True) == dict(record, checked=True)
    row = json.loads(_read(product / "manifest.json", 64 << 10))["archive"]
    assert row["sha256"] == record["sha256"] and row["name"] == record["archive"]
    assert row["edition"] == edition and row["target"] == TARGET
    pins = row["members"]
    prior.unpack(product, dest, record, pins)
    preflight = prior.original._kit_commands(dest, work, edition, pins, release.VERSION)
    assert preflight == {"verify-only": "verified", "check": "ready", "install-grader": "ready"}
    classroom = install_twice(dest, work, edition, pins)
    for name, pin in pins.items():
        prior.original._integrity(dest / name, pin)
    return dict(archive=record["archive"], sha256=record["sha256"], checked_members=len(pins),
                preflight=preflight, classroom=classroom, locked_setup_verified=True,
                compact_sha256=classroom["kit_sha256"], ide_history_restored=True)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
             and os.getuid() == os.geteuid() != 0 and sys.platform == "darwin" and install.host() == TARGET,
             "Use Python 3.12 -IB on Apple Silicon")
    _require(args.media.resolve(strict=True) == args.media and args.media.is_dir()
             and not args.output.is_relative_to(args.media), "Use original media and a separate new output")
    _require(len(os.fsencode(args.output / "work-00000000/app/trial/s/run/control.sock")) <= 100,
             "Use a short new output path under /private/tmp.")
    with exclusive_rehearsal(), qa_run.attempt(args.output, args.media) as (work, summary):
        # Contain child logs and errors. Only fixed QA locations are safe to print.
        with open(os.devnull, "w") as log, redirect_stderr(log), redirect_stdout(log):
            try:
                result = trial(args.media, work, args.edition)
            except Exception as error:
                trace = ((Path(frame.f_code.co_filename), line) for frame, line in walk_tb(error.__traceback__))
                locations = " / ".join(f"{p.name}:{line}" for p, line in trace if p.parent == HERE)
                raise RuntimeError(f".62 classroom failed ({type(error).__name__}) at {locations}") from None
        size = sum(p.stat().st_size for p in work.rglob("*") if not p.is_symlink() and p.is_file())
        summary.update(passed=True, production_approved=False, release=release.VERSION, result=result,
                       temporary_file_bytes=size)
    print(args.output / "summary.json")


if __name__ == "__main__":
    os.umask(0o077)
    main()
