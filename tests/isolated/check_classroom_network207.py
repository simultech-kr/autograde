"""Run Lab.pyz and Seat.pyz inside the offline Ubuntu AMD64 component trial.

Use --media MEDIA --kit SCHOOL_ZIP and either --node NODE_26_15_1_LINUX_X64_TAR_GZ
or --verify RECORD. Verification requires no Docker engine and starts no servers.
Two isolated seat folders share one container and one loopback network.
"""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from importlib.util import module_from_spec
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_portal_components206 as reference
from scripts.delivery_signature.verify import _require, _unique
from scripts.qa_files import _cli_path, _read

PREVIOUS = "7be40531e6134ee63d6451991b07881689373c28ed7159e24e45b1f57aa5fd14"


def observer(media, lab, seat):
    # Add a live test between the first successful HTTPS diagnosis and
    # shutdown. Leave component, credentials policy and exit checks intact.
    driver = reference.observer(media)
    original = b'            rounds = diagnostic(root, profile, edition, "initial")'
    record = b'    return dict(edition=edition, http=http, https=https,'
    _require(driver.count(original) == driver.count(record) == 1, "Review the previous guest.")
    driver = driver.replace(original, original + b"\n            lab = lab_trial(root, profile, edition, target, http)")
    driver = driver.replace(record, record + b" lab=lab,")
    driver += _read(HERE / "classroom_network_guest207.py", 24 << 10)
    driver += f"\nLAB = {b64encode(lab)!r}\nSEAT = {b64encode(seat)!r}\n".encode()
    compile(driver, "observe_packages.py", "exec")
    return driver


def validate(row, edition):
    details = dict(row)
    lab = details.pop("lab", None)
    reference.validate(details, edition)
    good = dict.fromkeys(reference.CHECKS, "ok")
    expected = dict(installation="verified", packages="verified", routes="passed",
                    room_matches_report=True, seats=dict(A=good, B=good), distinct_results=4,
                    untrusted_tls_rejected=True, wrong_request_rejected=True,
                    student_assets_mismatch_detected=True, temporary_removed=True)
    _require(json.dumps(lab, sort_keys=True) == json.dumps(expected, sort_keys=True), "Incomplete seat checks.")


def inputs(media, kit):
    from scripts.classroom_accept import package
    _require(sha256(_read(Path(reference.__file__), 64 << 10)).hexdigest() == PREVIOUS, "Review fixture.")
    reference.verify(media, ROOT / "docs/testing/assets/grade206/components.json")
    proof = package.build(media, kit, check=True)
    archive = _read(kit, 2 << 20)
    _require(sha256(archive).hexdigest() == proof["zip_sha256"], "Unexpected school kit.")
    with ZipFile(BytesIO(archive)) as z:
        lab = z.read("tool/lab/Lab.pyz")
        seat = z.read("tool/lab/Seat.pyz")
    _require(sha256(lab).hexdigest() == proof["lab_sha256"]
             and sha256(seat).hexdigest() == proof["seat_sha256"], "Unexpected test commands.")
    return observer(media, lab, seat), dict(lab_sha256=proof["lab_sha256"], seat_sha256=proof["seat_sha256"],
        tested_zip_sha256=proof["zip_sha256"], physical_seats=False, distinct_networks=False,
        simulated_seats=2, student_login_tested=False)


def run(media, kit, node):
    driver, flags = inputs(media, kit)
    # Reuse the exact OS/stream/cleanup logic without mutating a shared module.
    isolated = module_from_spec(reference.__spec__)
    reference.__spec__.loader.exec_module(isolated)
    isolated.observer = lambda _: driver
    isolated.validate = validate
    return dict(isolated.check(media, node), **flags)


def verify(media, kit, record):
    driver, flags = inputs(media, kit)
    saved = json.loads(_read(record, 32 << 10), object_pairs_hook=_unique)
    _require(set(saved["editions"]) == {"standard", "google"}, "Both editions are required.")
    profiles = reference.packages.order.profiles()
    for edition, entry in saved["editions"].items():
        row = dict(entry)
        profile = profiles[edition + "-" + reference.packages.TARGET]
        _require(row.pop("installer_sha256") == profile["installer_sha256"]
                 and row.pop("offline_sha256") == profile["sha256"], "Different source edition.")
        validate(row, edition)
    # An HTML-only update can have the same two tested executables but a
    # different ZIP. Never label the new archive itself as tested.
    current_zip = flags["tested_zip_sha256"]
    tested = saved["tested_zip_sha256"]
    _require(re.fullmatch("[0-9a-f]{64}", tested), "Missing ZIP identifier.")
    flags["tested_zip_sha256"] = tested
    expected = dict(reference.report(driver, saved["editions"]), **flags)
    _require(json.dumps(saved, sort_keys=True) == json.dumps(expected, sort_keys=True), "Different network record.")
    return dict(records_verified=True, executables_match=True, tested_zip_sha256=tested,
                current_zip_sha256=current_zip, same_archive=current_zip == tested,
                editions=sorted(saved["editions"]), live_test=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--kit", type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -ISB as a regular user.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    result = verify(args.media, args.kit, args.verify) if args.verify else run(args.media, args.kit, args.node)
    print(json.dumps(result, sort_keys=True, indent=2))
