"""Run both student-deadline School-Lab editions on a temporary Ubuntu AMD64 loopback network.

Use Python 3.12 -ISB --media MEDIA --kit ZIP and --verify RECORD to compare
a saved observation, or --node NODE_TGZ to run the real offline builds.
No host folders, Docker socket, student accounts or school services in guests.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import signal
import sys
from tempfile import TemporaryFile
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_classroom_network207 as previous
from scripts import build_deadlines_order as order
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.delivery_signature.verify import _require, _unique
from scripts.qa_files import _cli_path, _read


RELEASE = order.intake.RELEASE
CHECKS = previous.reference.CHECKS
TARGET = "ubuntu-amd64"
EDITIONS = ("standard", "google")
ERROR = "학생별 마감판 Ubuntu AMD64의 설치 ZIP, 실습실 도구와 시험 결과를 대조하세요."
packages = _private(previous.reference.packages, "75830a1b6a4fef7a63a8010850baca0a5c7e8506915c6b72782f41b0ac6473e9")
# Preserve the reviewed tar transport, offline build and disposable installation fixture.
# The only supplied command the guest opens for diagnosis is now Lab.pyz itself.
packages.order = order
packages.pack = SimpleNamespace(COMMAND="Lab.pyz")
packages.TRIAL = replace_once(packages.TRIAL, "Installed-Pack.pyz", packages.pack.COMMAND)


def digest(raw):
    return sha256(raw).hexdigest()


def fixture(name, expected):
    raw = _read(HERE / name, 64 << 10)
    _require(digest(raw) == expected, ERROR)
    return raw


def observer(seat):
    """Retain service setup, process cleanup, API checks and seat validation unchanged."""
    service = fixture("portal_components_guest206.py", "62eee84a0d9ef798978b25b86bfa95445e6f4921b3deaba4cb128ff62cdcb7d9")
    helpers = fixture("classroom_network_guest207.py", "0bba6bc9bc831124cdc08b5bccc160c653d50d5f1391ddca7bd1718689529a87")
    fixture("publication_amd64_http.py", "e6ff1a11142376a5591746d9f85cf6d9e4a05d713380e99daa531b0cf12be5f2")
    service = service[:service.index(b"def diagnostic(")]
    helpers = helpers[:helpers.index(b"def lab_trial(")]
    # Bound the idle ASGI lifetime while allowing four package scans under emulation.
    components = replace_once(previous.reference.COMPONENTS, "stop.wait(timeout=150)", "stop.wait(timeout=600)")
    compile(components, "asgi-components", "exec")
    params = f"\nCOMPONENTS = {components!r}\nRELEASE = {RELEASE!r}\nSEAT = {b64encode(seat)!r}\n"
    guest = service + helpers + params.encode() + _read(HERE / "deadlines_network_guest.py", 32 << 10)
    compile(guest, "observe_packages.py", "exec")
    return guest


def inputs(media, kit):
    from scripts import build_deadlines_lab
    fixture("prepare_installed_ubuntu50.py", "d7735554bb7297f3bfe9796771502fc1730555c09fb9becac00343e7a05e3d53")
    fixture("check_classroom_network207.py", "d9c8ad37bcb1146c29b9ec70daebfc82cc96f054379c45c2512a8a06c7eff29c")
    fixture("check_portal_components206.py", previous.PREVIOUS)
    proof = build_deadlines_lab.build(media, kit, check=True)
    raw = _read(kit, 2 << 20)
    _require(RELEASE == proof["release"] == "3d1ca87cd4ba" and proof["zip_sha256"] == digest(raw)
             and proof["production_approved"] is False and TARGET == packages.TARGET, ERROR)
    with ZipFile(BytesIO(raw)) as archive:
        lab = archive.read("tool/lab/Lab.pyz")
        seat = archive.read("tool/lab/Seat.pyz")
    _require(digest(lab) == proof["lab_sha256"] and digest(seat) == proof["seat_sha256"], ERROR)
    profiles = order.profiles()
    selected = {}
    for edition in EDITIONS:
        p = profiles[edition + "-" + TARGET]
        source = media / order.intake.PORTAL / order.intake.server(edition)
        _require(p["installer_sha256"] == digest(_read(source, 16 << 20)), ERROR)
        selected[edition] = p
    driver = observer(seat)
    pins = dict(tested_zip_sha256=proof["zip_sha256"], lab_sha256=digest(lab), seat_sha256=digest(seat),
                driver_sha256=digest(driver), fixture_sha256=digest(packages.TRIAL.encode()))
    return selected, driver, lab, pins


def validate(row, edition):
    data = dict(row)
    extra = data.pop("deadlines", None)
    previous.validate(data, edition)
    down = dict(dict.fromkeys(CHECKS, "ok"), next="response", instructor_portal="response", student_portal="response")
    expected = dict(schema=29, room_blocked=["untrusted", "stopped"], seat_during_outage=down,
                    recovered_seats=["A", "B"], distinct_results=7, fresh_request=True, stable_installed_inventory=True)
    _require(json.dumps(extra, sort_keys=True) == json.dumps(expected, sort_keys=True), ERROR)


def report(pins, editions):
    return dict(**pins, passed=True, release=RELEASE, target=TARGET, ubuntu="24.04", ubuntu_image=packages.BASE,
                node_sha256=packages.NODE[packages.ARCH], editions=editions, os_setup_network=True, build_network=False,
                host_mounts=False, docker_socket=False, nonroot=True, loopback_only=True, containers_removed=True,
                temporary_image_removed=True, synthetic_installation=True, full_service_started=False, physical_server=False,
                physical_seats=False, distinct_networks=False, simulated_seats=2, student_login_tested=False,
                real_packages=True, web_builds=2, grading_tested=False, real_google_checked=False, production_approved=False)


def run(media, kit, node):
    profiles, driver, lab, pins = inputs(media, kit)
    _require(digest(_read(node, 80 << 20)) == packages.NODE[packages.ARCH], ERROR)
    engine = packages.Engine(secrets.token_hex(16), packages.ARCH)
    _require(engine.docker("image", "inspect", "--platform", engine.platform, "--format",
                           "{{.Os}}/{{.Architecture}}", packages.BASE) == engine.platform, ERROR)
    apt = replace_once(packages.APT, "ports.ubuntu.com/ubuntu-ports/", "archive.ubuntu.com/ubuntu/")
    apt = replace_once(apt, "git libatomic1", "git libatomic1 nginx openssl")
    images, editions = [], {}
    try:
        with engine.container(packages.BASE, "bash", "-ec", apt, online=True) as job:
            engine.docker("start", "-a", job)
            images.append(engine.commit(job))
        for edition, profile in profiles.items():
            print(edition, "Ubuntu AMD64 classroom check", file=sys.stderr, flush=True)
            with TemporaryFile() as stream:
                packages._stream(stream, media, node, edition, profile, lab, driver)
                with engine.container(images[0], "bash", "-ec", packages.SETUP, "trial", edition) as job:
                    row = json.loads(engine.docker("start", "-ai", job, stdin=stream), object_pairs_hook=_unique)
                    validate(row, edition)
                    editions[edition] = dict(row, installer_sha256=profile["installer_sha256"],
                                             offline_sha256=profile["sha256"])
    finally:
        engine.clean(images)
    return report(pins, editions)


def verify(media, kit, record):
    profiles, _, _, pins = inputs(media, kit)
    saved = json.loads(_read(record, 32 << 10), object_pairs_hook=_unique)
    _require(isinstance(saved, dict) and isinstance(saved.get("editions"), dict)
             and set(saved["editions"]) == set(EDITIONS), ERROR)
    for edition, entry in saved["editions"].items():
        _require(isinstance(entry, dict), ERROR)
        data = dict(entry)
        _require(data.pop("installer_sha256", None) == profiles[edition]["installer_sha256"]
                 and data.pop("offline_sha256", None) == profiles[edition]["sha256"], ERROR)
        validate(data, edition)
    current = pins["tested_zip_sha256"]
    tested = saved.get("tested_zip_sha256")
    _require(isinstance(tested, str) and len(tested) == 64 and all(c in "0123456789abcdef" for c in tested), ERROR)
    # If only the guide changed, retain the tested ZIP identity in the result.
    expected = report(dict(pins, tested_zip_sha256=tested), saved["editions"])
    _require(json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True), ERROR)
    return dict(records_verified=True, executables_match=True, tested_zip_sha256=tested, release=RELEASE,
                current_zip_sha256=current, same_archive=tested == current, target=TARGET, editions=list(EDITIONS),
                live_test=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--kit", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    order.intake.environment()
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    result = verify(args.media, args.kit, args.verify) if args.verify else run(args.media, args.kit, args.node)
    print(json.dumps(result, sort_keys=True, indent=2))
