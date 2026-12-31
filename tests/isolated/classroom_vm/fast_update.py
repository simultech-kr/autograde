"""Boot disposable offline Ubuntu ARM64 and use the real guided Python upgrade ZIP.

python3.12 -ISB tests/isolated/classroom_vm/fast_update.py prepare NEW_FOLDER
vm=$(bash NEW_FOLDER/classroom_vm/prepare.sh NODE_TGZ "$PWD/NEW_FOLDER")
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py run "$vm" OUT UPDATE_ZIP
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal "$vm" OUT SERVER_DIR STANDARD_SHA256 GOOGLE_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal48-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_47
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal49-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_48
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal50-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_49
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal51-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_50
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal52-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_51
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal53-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_52
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal54-upgrade "$vm" OUT UPDATE_ZIP ZIP_SHA256 SERVER_53
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal51-setup "$vm" OUT KITS TOOL TOOL_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal51-replace "$vm" OUT KITS SETUP SETUP_SHA256 OPERATIONS OPERATIONS_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal52-replace "$vm" OUT KITS SETUP SETUP_SHA256 OPERATIONS OPERATIONS_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal53-replace "$vm" OUT KITS SETUP SETUP_SHA256 OPERATIONS OPERATIONS_SHA256
python3.12 -ISB tests/isolated/classroom_vm/fast_update.py portal54-replace "$vm" OUT KITS SETUP SETUP_SHA256 OPERATIONS OPERATIONS_SHA256

Use the local Python 3.12 test environment on Apple Silicon. OUT contains the
.46 field kit and, for 'run' only, the .45 server. The path printed on startup receives the
two JSON receipts and vm.txt. Discard the private base VM after testing.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import mkdtemp
import time
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ROOM = "Autograde-Ubuntu-Field-R10.49.46"
FIELD_SHA = "63de301b78e5e848bcb7f7572302a3e9486339fed56b929073eba26cb1c2ceb4"
UPDATE_SHA = "fff68ba17f12cb91e7cd06648c288f364db5ed63d628f57bd33bbaa9311f2157"
ROUND_TRIP = "portal-r10.49.50-r10.49.51"
MENU_ROUND_TRIP = "portal-r10.49.51-r10.49.52"
ACCESS_ROUND_TRIP = "portal-r10.49.52-r10.49.53"
FIT_ROUND_TRIP = "portal-r10.49.53-r10.49.54"
REVERSE = {ROUND_TRIP: "portal-r10.49.51-r10.49.50", MENU_ROUND_TRIP: "portal-r10.49.52-r10.49.51",
           ACCESS_ROUND_TRIP: "portal-r10.49.53-r10.49.52", FIT_ROUND_TRIP: "portal-r10.49.54-r10.49.53"}
COMPACT_SUMS = "24ae6ac9a880dfd654c075d8d49da0d75d95f6a3e6fd3f5fd2eb7e9c66fe400e"
GUEST = """#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME"
tar -xf /dev/vdc --no-same-owner
sha256sum -c SHA256SUMS
bash fast_update_trial
"""
TESTS = (
    "check_fast_classroom_upgrade", "test_python_dashboard_upgrade", "test_python_institution_install",
    "test_python_https_classroom", "test_python_lesson_export", "test_institution_outage",
    "classroom_https", "institution_capacity", "institution_capacity_export", "institution_guard",
    "institution_web_capacity", "python_class_load", "recovered_python_class",
)
SCRIPTS = (
    "python_trial_history", "build_workbook_institution", "build_score_catalog_institution",
    "quiz_source_history", "verify_quiz_vendor", "build_quiz_recovery_institution", "build_fast_classroom",
    "faculty_live", "demo_python_class", "deploy/deployment_config", "deploy/supervisor", "deploy/deploy",
)


def prepare(folder):
    folder.mkdir()
    (folder / "classroom_vm").mkdir()
    (folder / "bicycle_vm").mkdir()
    for name in ("prepare.sh", "ag-init", "assemble", "boot.swift", "../bicycle_vm/boot.entitlements"):
        shutil.copyfile(HERE / name, folder / "classroom_vm" / name)
    (folder / "classroom_vm/ag-trial").write_text(GUEST)


def portal_upgrade(update, pin, *, portal48=False, portal49=False, portal50=False, portal51=False, portal52=False,
                   portal53=False, portal54=False):
    """Bind both guest receipts to one reviewed transition and the supplied ZIP."""
    sys.path.insert(0, str(ROOT))
    try:
        flags = (portal48, portal49, portal50, portal51, portal52, portal53, portal54)
        choices = [n for n, flag in enumerate(flags, 48) if flag]
        if len(choices) > 1:
            raise ValueError("Choose one portal transition")
        if portal53 or portal54:
            if portal54:
                from scripts.portal_update import access_release as previous, fit_release as current
                transition, kind = FIT_ROUND_TRIP, "wheel and web"
            else:
                from scripts.portal_update import menu_release as previous, access_release as current
                transition, kind = ACCESS_ROUND_TRIP, "web-only"
            number = choices[0]
            start = number - 1
            # The two guest entry points run before the application archives
            # are installed. Pin the outer ZIP independently of the caller.
            if pin != current.DELIVERIES[current.UPDATE]:
                raise ValueError(f"Use the issued .{number} update ZIP and its SHA-256")
            if (current.TRANSITION != transition or current.REVERSE != REVERSE[transition]
                    or previous.VERSION != f"R10.49.{start}" or (current.WHEEL != previous.WHEEL) != portal54
                    or any(previous.MANIFESTS[ed] == current.MANIFESTS[ed]
                           or (previous.PAYLOADS[ed, start] != current.PAYLOADS[ed, number]) != portal54
                           or previous.EXAMPLES[ed, start] != current.EXAMPLES[ed, number]
                           for ed in ("standard", "google"))):
                raise ValueError(f"Unexpected .{start} to .{number} {kind} transition")
        elif portal52:
            from scripts.portal_update import ops_release as previous, menu_release as current
            if (current.TRANSITION != MENU_ROUND_TRIP or current.REVERSE != REVERSE[MENU_ROUND_TRIP]
                    or previous.VERSION != "R10.49.51"):
                raise ValueError("Unexpected .51 to .52 portal transition")
        elif portal51:
            from scripts.portal_update import ux_release as previous, ops_release as current
            if current.TRANSITION != ROUND_TRIP or previous.VERSION != "R10.49.50":
                raise ValueError("Unexpected .50 to .51 portal transition")
        elif portal50:
            from scripts.portal_update import lab_release as previous, ux_release as current
        elif portal49:
            from scripts.portal_update import next_release as previous, lab_release as current
        elif portal48:
            from scripts.portal_update import release as previous, next_release as current
        else:
            from scripts import build_fast_classroom as previous
            from scripts.portal_update import release as current
    finally:
        sys.path.pop(0)
    number = choices[0] if choices else 47
    version = f"R10.49.{number}"
    if (current.VERSION != version or not re.fullmatch("[0-9a-f]{64}", pin)
            or not update.is_file() or update.is_symlink() or update.stat().st_size > 48 << 20):
        raise ValueError("Expected a regular " + version + " update ZIP and its SHA-256")
    data = update.read_bytes()
    if sha256(data).hexdigest() != pin:
        raise ValueError("Portal update ZIP hash mismatch")
    with ZipFile(BytesIO(data)) as kit:
        def digest(name):
            return sha256(kit.read(name)).hexdigest()

        tools = dict(classroom_sha256=digest("classroom.py"), maintenance_sha256=digest("maintain.py"))
        expected = {}
        for edition in ("standard", "google"):
            if digest(f"server/{edition}.tar.gz") != current.ARCHIVES[edition]:
                raise ValueError("Portal update archive mismatch for " + edition)
            expected[edition] = dict(before=previous.ARCHIVES[edition], after=current.ARCHIVES[edition],
                                     transition=current.TRANSITION, **tools)
    return data, expected


def setup_inputs(kits, tool, tool_pin, put, *, operations=None, release=51, target="ubuntu-arm64"):
    """Pin the two platform archives independently of the supplied kit directory."""
    if target != "ubuntu-arm64" and (release, target) != (54, "ubuntu-amd64"):
        raise ValueError("Unsupported compact guest platform")
    sys.path.insert(0, str(ROOT))
    try:
        if release in (53, 54):
            if release == 54:
                from scripts.portal_update import fit_release as source
            else:
                from scripts.portal_update import access_release as source
            if operations is None or (tool_pin, operations[1]) != (source.SETUP_PIN, source.OPERATIONS_PIN):
                raise ValueError(f"Use the two pinned .{release} setup and operations tools")
            sums_pin = source.SUMS_PIN
        elif release == 52:
            if operations is None:
                raise ValueError("Use portal52-replace with both tools")
            from scripts.portal_update import menu_release as source
            sums_pin = source.SUMS_PIN
        elif release == 51:
            from scripts.portal_update import ops_release as source
            sums_pin = COMPACT_SUMS
        else:
            raise ValueError("Unknown compact trial release")
        from scripts.delivery_signature.verify import _regular
    finally:
        sys.path.pop(0)
    if source.VERSION != f"R10.49.{release}":
        raise ValueError("Unexpected compact trial release")

    def read(path, pin, limit):
        with _regular(path.absolute()) as (stream, size):
            if not 0 < size <= limit:
                raise ValueError("Unexpected compact setup input size")
            raw = stream.read(size + 1)
            if len(raw) != size or sha256(raw).hexdigest() != pin:
                raise ValueError("Compact setup input mismatch for " + path.name)
            return raw

    if not re.fullmatch("[a-f0-9]{64}", tool_pin):
        raise ValueError("Supply the setup tool's SHA-256")
    setup_data = read(tool, tool_pin, 16 << 20)
    if operations is not None:
        operations_path, operations_pin = operations
        if not re.fullmatch("[a-f0-9]{64}", operations_pin) or operations_pin == tool_pin:
            raise ValueError("Supply the separate operations tool's SHA-256")
        operations_data = read(operations_path, operations_pin, 16 << 20)
    index = f"docs/testing/assets/compact{release}/SHA256SUMS"
    manifest = read(ROOT / index, sums_pin, 4096)
    pins = {name: pin for pin, name in (row.split("  ") for row in manifest.decode("ascii").splitlines())}
    put(index, manifest)
    put("kits/SHA256SUMS", read(kits / "SHA256SUMS", sums_pin, 4096))
    put("kits/START.html", read(kits / "START.html", pins["START.html"], 128 << 10))
    put("Autograde-Setup.pyz", setup_data)
    put("setup.sha256", (tool_pin + "\n").encode("ascii"))
    if operations is not None:
        put("Autograde-Operate.pyz", operations_data)
        put("operations.sha256", (operations_pin + "\n").encode("ascii"))
    expected = {}
    for edition in ("standard", "google"):
        name = f"Autograde-Compact-{edition}-{target}.zip"
        blob = read(kits / name, pins[name], 160 << 20)
        with ZipFile(BytesIO(blob)) as archive:
            profile = json.loads(archive.read("manifest.json"))
            if (profile["release"] != source.VERSION or profile["target"] != target
                    or profile["edition"] != edition or profile["production_approved"] is not False
                    or (release >= 52 and profile["wheel_sha256"] != source.WHEEL)
                    or sha256(archive.read("server.tar.gz")).hexdigest() != source.ARCHIVES[edition]):
                raise ValueError("Unexpected compact server for " + edition)
        put("kits/" + name, blob)
        expected[edition] = dict(release=source.VERSION, target=target, tool_sha256=tool_pin,
                                 kit_sha256=pins[name], server_sha256=source.ARCHIVES[edition],
                                 wheel_sha256=profile["wheel_sha256"])
        if operations is not None:
            expected[edition]["operations_sha256"] = operations_pin
    return expected


def inputs(target, out, update, portal=None, *, upgrade_sha=None, before47=None, before48=None, before49=None,
           before50=None, before51=None, before52=None, before53=None, setup=None, operations=None, release=51):
    """Transport only the test tools and reviewed dependency archives that the guest needs."""
    if sum(option is not None for option in (portal, upgrade_sha, setup)) > 1:
        raise ValueError("Select either a fresh portal or a portal upgrade")
    if operations is not None and setup is None:
        raise ValueError("Replacement requires both setup and operations tools")
    if release != 51 and (release not in (52, 53, 54) or operations is None):
        raise ValueError("Use portal52-replace, portal53-replace or portal54-replace with both tools")
    previous = None
    start = 46
    for number, folder in enumerate((before47, before48, before49, before50, before51, before52, before53), start=47):
        if folder is None:
            continue
        if previous is not None or upgrade_sha is None or not folder.is_dir() or folder.is_symlink():
            raise ValueError(f"Supply the .{number} archive directory for portal{number + 1}-upgrade")
        previous, start = folder, number
    checks = []
    expected = None
    if upgrade_sha is not None:
        upgrade_data, expected = portal_upgrade(update, upgrade_sha, portal48=start == 47,
                                                 portal49=start == 48, portal50=start == 49, portal51=start == 50,
                                                 portal52=start == 51, portal53=start == 52, portal54=start == 53)
    with tarfile.open(target, "x", format=tarfile.USTAR_FORMAT) as tar:
        def put(name, data):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o600
            tar.addfile(info, BytesIO(data))
            checks.append(sha256(data).hexdigest() + "  " + name + "\n")

        field = out / ROOM / (ROOM + ".zip")
        with field.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != FIELD_SHA:
                raise ValueError("Use the measured .46 field kit")
            with ZipFile(stream) as bundle:
                put("arm64.zip", bundle.read(f"{ROOM}/arm64/{ROOM}-arm64.zip"))
                put("deps.zip", bundle.read(f"{ROOM}/offline/google/ubuntu-arm64.zip"))
        if setup is not None:
            expected = setup_inputs(update, *setup, put, operations=operations, release=release)
        elif upgrade_sha is not None:
            put("update.zip", upgrade_data)
            put("portal-update.sha256", (upgrade_sha + "  update.zip\n").encode())
            if previous is not None:
                # The field ZIP supplies only the dependencies and grader.
                version = f".{start}"
                for edition, pins in expected.items():
                    archive = previous / (edition + ".tar.gz")
                    if not archive.is_file() or archive.is_symlink() or archive.stat().st_size > 32 << 20:
                        raise ValueError(f"Expected a regular {version} portal archive")
                    data = archive.read_bytes()
                    if sha256(data).hexdigest() != pins["before"]:
                        raise ValueError(f"Unexpected {version} portal archive for " + edition)
                    put("before/" + archive.name, data)
                if start >= 51:
                    # Recheck the actual extracted upgrade files before either edition can start.
                    pair = []
                    for edition, pins in expected.items():
                        pair += [f"{pins['before']}  before/{edition}.tar.gz\n",
                                 f"{pins['after']}  maintenance/server/{edition}.tar.gz\n"]
                    for key, tool in (("classroom_sha256", "classroom.py"), ("maintenance_sha256", "maintain.py")):
                        pair.append(f"{expected['standard'][key]}  maintenance/{tool}\n")
                    put("portal-pair.sha256", "".join(pair).encode("ascii"))
        elif portal is None:
            data = update.read_bytes()
            if sha256(data).hexdigest() != UPDATE_SHA:
                raise ValueError("Unexpected .46 maintenance software")
            put("update.zip", data)
            for edition in ("standard", "google"):
                archive = edition + ".tar.gz"
                put("before/" + archive, (out / "Autograde-Python-Institution-R10.49.45/server" / archive).read_bytes())
        else:
            for edition in ("standard", "google"):
                archive = update / (edition + ".tar.gz")
                if not archive.is_file() or archive.is_symlink() or archive.stat().st_size > 32 << 20:
                    raise ValueError("Expected a regular portal trial archive")
                data = archive.read_bytes()
                if sha256(data).hexdigest() != portal[edition]:
                    raise ValueError("Portal archive hash mismatch for " + edition)
                put("portal/" + archive.name, data)
                put(edition + ".sha256", (portal[edition] + "\n").encode())
        tests = TESTS if portal is None else (*TESTS, "check_quiz_installation_restore")
        scripts = SCRIPTS if upgrade_sha is None else (*SCRIPTS, "portal_update/release")
        trial = (HERE / "fast_update_trial").read_bytes()
        pair_check = b"    sha256sum -c portal-pair.sha256\n"
        if trial.count(pair_check) != 1:
            raise ValueError("Review the guest portal pair check before running")
        if start < 51:
            trial = trial.replace(pair_check, b"")
        if setup is not None:
            tests += ("check_setup_first_class", "operations_round_trip")
            scripts += tuple("portal_update/" + name for name in
                             ("release", "next_release", "lab_release", "ux_release", "ops_release"))
        else:
            # Preserve the exact guest script used for the previous rehearsal receipts.
            begin, end = b"# BEGIN COMPACT SETUP\n", b"# END COMPACT SETUP\n"
            if trial.count(begin) != 1 or trial.count(end) != 1 or trial.index(begin) > trial.index(end):
                raise ValueError("Review the guest setup branch before running")
            trial = trial.split(begin)[0] + trial.split(end)[1]
        if previous is not None:
            scripts += ("portal_update/next_release",)
            if start >= 48:
                scripts += ("portal_update/lab_release",)
            if start >= 49:
                scripts += ("portal_update/ux_release",)
            if start >= 50:
                scripts += ("portal_update/ops_release",)
                tests += ("operations_round_trip",)
            # Keep the shared guest and every previous rehearsal byte-identical.
            for old, new in ((b'--before "$HOME/field/server"', b'--before "$HOME/before"'),
                             (b'--guided --portal)', f'--guided --portal{start + 1})'.encode())):
                if trial.count(old) != 1:
                    raise ValueError("Review the guest update command before running")
                trial = trial.replace(old, new)
        target_release = release if setup is not None else start + 1
        for number, name in enumerate(("menu_release", "access_release", "fit_release"), start=52):
            if target_release >= number:
                scripts += ("portal_update/" + name,)
        if target_release >= 54:
            tests += ("check_menu_fit_assets",)
        for prefix, files in (("tests/isolated/", tests), ("scripts/", scripts)):
            for unit in files:
                path = prefix + unit + ".py"
                put(path, (ROOT / path).read_bytes())
        put("fast_update_trial", trial)
        put("SHA256SUMS", "".join(checks).encode())
    return expected


def run(vm, out, update, portal=None, *, upgrade_sha=None, before47=None, before48=None, before49=None, before50=None,
        before51=None, before52=None, before53=None, setup=None, operations=None, release=51):
    if (not vm.name.startswith("autograde-classroom.") or vm.stat().st_uid != os.getuid()
            or vm.stat().st_mode & 0o077 or os.geteuid() == 0):
        raise ValueError("Use your own private classroom VM")
    if (vm.parent / "classroom_vm/ag-trial").read_text() != GUEST:
        raise ValueError("Prepare a separate classroom upgrade VM")
    assets = [vm / name for name in ("boot", "Image", "initrd", "root.img")]
    if not all(path.is_file() and not path.is_symlink() for path in assets):
        raise ValueError("Check VM inputs")
    trial = Path(mkdtemp(dir=vm, prefix="attempt-"))
    print(trial, flush=True)
    subprocess.run(["cp", "-c", *assets, trial], check=True)
    expected = inputs(trial / "input.tar", out, update, portal, upgrade_sha=upgrade_sha,
                      before47=before47, before48=before48, before49=before49, before50=before50, setup=setup,
                      before51=before51, before52=before52, before53=before53, operations=operations, release=release)
    if any(item is not None for item in (setup, before51, before52, before53)):
        with tarfile.open(trial / "input.tar") as archive:
            (trial / "staged.sha256").write_bytes(archive.extractfile("SHA256SUMS").read())
    with (trial / "report.raw").open("xb") as stream:
        stream.write(str(int(time.time())).encode("ascii"))
        stream.truncate(4 << 20)
    with (trial / "guest.log").open("xb") as logfile:
        subprocess.run(["./boot"], cwd=trial, stdin=subprocess.DEVNULL, stdout=logfile,
                       stderr=subprocess.STDOUT, check=True)
    collect(trial, portal, upgrade_sha=upgrade_sha, expected=expected, setup=setup is not None,
            replacement=operations is not None)
    # Keep the small verified receipts. Only this run's copies are disposable.
    for path in (*assets, trial / "input.tar", trial / "report.raw"):
        (trial / path.name).unlink()


def check_menu_fit(report):
    sys.path.insert(0, str(HERE.parent))
    try:
        from check_menu_fit_assets import require_fit_assets
    finally:
        sys.path.pop(0)
    navigation = report.get("navigation")
    require_fit_assets(navigation.get("fit_assets") if isinstance(navigation, dict) else None)


def check_round_trip(report, edition, *, transition=ROUND_TRIP):
    """An upgrade-only receipt never proves that the restored program served all three sources."""
    if transition not in REVERSE:
        raise ValueError("Unknown portal round trip")
    evidence = (("lock_named_material_preserved",) if transition in (MENU_ROUND_TRIP, ACCESS_ROUND_TRIP, FIT_ROUND_TRIP) else
                ("partial_backup_refused_at_prepare", "rollback_rejected_legacy_backup_exclusions"))
    rollback = report.get("rollback", {})
    routes = report.get("routes", [])
    history = report.get("preservation", {})
    if (not isinstance(rollback, dict) or rollback.get("transition") != REVERSE[transition]
            or not all(rollback.get(k) is True for k in (
                "program_only", "stale_backup_blocked", "configured_files_and_databases_equal",
                "new_backup_verified", "resubmission_preserved", "latest_and_best_exports_verified",
                "draft_materials_and_mfa_verified"))
            or not isinstance(history, dict) or history.get("submission_receipts") != 2
            or history.get("material_objects") != 1 or not all(history.get(k) is True for k in (
                "external_digest_checked", "assignment_history_compared", "closure_history_compared",
                "identity_history_compared", "seat_history_compared", "submission_history_compared"))
            or not all(report.get(k) is True for k in (
                "admin_readiness_checked", *evidence,
                "wrong_sha_rejected", "stale_account_backup_rejected", "idempotent_update", "synthetic", "loopback", "docker"))
            or report.get("external_google_account_tested") is not False
            or report.get("local_google_config_checked") is not (edition == "google")
            or report.get("short_lived_certificate_warnings") != 2 or report.get("backup_checks") != 2
            or rollback.get("backup_checks") != 2 or rollback.get("submission_sources_verified") != 3
            or rollback.get("latest_score") != 60 or rollback.get("previous_best") != 100
            or report.get("schema") != dict(verified=True, from_schema=28, to_schema=28, data_changed=False)
            or not isinstance(routes, list) or len(routes) != 4):
        raise ValueError(f"Incomplete .{transition[-2:]} program rollback for {edition}")
    check_routes(routes, edition)
    if transition == FIT_ROUND_TRIP:
        check_menu_fit(report)


def check_routes(routes, edition):
    endpoints = {"api", "api_route", "instructor_login", "instructor_portal", "next",
                 "student_bootstrap", "student_portal", "web"}
    for visit in routes:
        for kind in ("internal", "https"):
            checks = visit.get(kind) if isinstance(visit, dict) else None
            if not isinstance(checks, dict) or checks.keys() != endpoints or not all(v is True for v in checks.values()):
                raise ValueError("Incomplete portal route checks for " + edition)


def check_setup(report, edition, expected, *, replacement=False):
    """A successful dry run alone is not a first-class receipt."""
    routes = report.get("routes", [])
    navigation = report.get("navigation", {})
    if (not expected or not expected.get(edition)
            or any(report.get(k) != v for k, v in expected[edition].items())
            or not all(report.get(k) is False for k in ("production_approved", "external_google_account_tested"))
            or report.get("restored") is not replacement
            or ("operations_sha256" in report) != replacement
            or report.get("google_local_check") is not (edition == "google")
            or not all(report.get(k) is True for k in ("backup_rehearsed", "mfa_login", "csv_zip_verified",
                        "synthetic", "loopback", "docker", "check_root_absent", "installed", "inspected",
                        "web_build_verified", "build_change_refused", "reinstall_refused", "admin_readiness_checked"))
            or not isinstance(navigation, dict) or navigation.get("next_pages_verified") != 2
            or not all(navigation.get(k) is True for k in ("same_course_menu", "catalog_served", "readiness_restricted",
                        "grade_filters_retained", "source_parent_verified", "student_return_served"))
            or report.get("portal_and_api_history") != [60, 100, 60] or report.get("previous_best") != 100
            or report.get("clean_stops") != 2 or not isinstance(routes, list) or len(routes) != 2):
        raise ValueError("Incomplete compact setup for " + edition)
    check_routes(routes, edition)
    if expected[edition].get("release") == "R10.49.54":
        check_menu_fit(report)
    if replacement:
        pin = expected[edition].get("operations_sha256")
        if (not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin) or pin == report.get("tool_sha256")
                or report.get("status_sequence") != ["stopped", "https", "ready"] * 2
                or type(report.get("restored_course_count")) is not int or report["restored_course_count"] != 1
                or not all(report.get(key) is True for key in (
                    "same_path_fresh_install", "bad_digest_rejected", "wrong_confirmation_rejected",
                    "second_restore_rejected", "replacement_backup_verified", "previous_ide_session_revoked",
                    "restore_history_verified"))):
            raise ValueError("Incomplete compact replacement for " + edition)


def collect(trial, portal=None, *, upgrade_sha=None, expected=None, setup=False, replacement=False):
    if replacement and not setup:
        raise ValueError("Replacement receipts require the compact setup checks")
    log = (trial / "guest.log").read_bytes().decode("utf-8", "replace")
    if not all(s in log for s in ("FINISHED", "[VM] trial result 0", "STOP", "Ubuntu 24.04")):
        raise ValueError("Incomplete guest run. Inspect guest.log")
    raw = (trial / "report.raw").read_bytes()
    receipts = {}
    for offset, edition in enumerate(("standard", "google"), start=1):
        data = raw[offset << 20:(offset << 20) + 64000].rstrip(b"\0")
        if not re.search(rf"(?m)^{sha256(data).hexdigest()}  {edition}\.json\r?$", log):
            raise ValueError("Report checksum mismatch")
        report = json.loads(data)
        if report["ok"] is not True or report["edition"] != edition or report["platform"] != "linux":
            raise ValueError("Incomplete guest rehearsal")
        if setup:
            check_setup(report, edition, expected, replacement=replacement)
        elif portal is None:
            if not report["guided"] or report["post_submission_backup_receipts"] != 3:
                raise ValueError("Incomplete guided rehearsal")
            round_trip = upgrade_sha is not None and expected and expected[edition]["transition"] in REVERSE
            if upgrade_sha is not None and (
                    not expected or any(report[key] != value for key, value in expected[edition].items())
                    or report["production_approved"] is not False or report["clean_stops"] != (4 if round_trip else 3)
                    or report["prior_grades"] != [60, 100] or report["resubmission"] != 60
                    or report["previous_best"] != 100 or report["submission_sources_verified"] != 3
                    or not report["instructor_semester_csv_preserved"] or not report["student_private_source_restored"]):
                raise ValueError("Incomplete portal upgrade for " + edition)
            if upgrade_sha is not None and expected[edition]["transition"] in (
                    "portal-r10.49.47-r10.49.48", "portal-r10.49.48-r10.49.49", "portal-r10.49.49-r10.49.50", *REVERSE):
                navigation = report.get("navigation", {})
                if (navigation.get("catalog_served") is not True or navigation.get("readiness_restricted") is not True
                        or navigation.get("same_course_menu") is not True or navigation.get("next_pages_verified") != 2
                        or not report["private_material_and_history_verified"] or not report["content_commit_preserved"]):
                    raise ValueError("Incomplete portal navigation checks for " + edition)
                if (round_trip or expected[edition]["transition"] == "portal-r10.49.49-r10.49.50") and not all(
                        navigation.get(key) is True for key in ("grade_filters_retained", "source_parent_verified",
                                                               "student_return_served", "existing_proxy_preserved")):
                    raise ValueError("Incomplete .50 return and proxy checks for " + edition)
                if round_trip:
                    check_round_trip(report, edition, transition=expected[edition]["transition"])
        elif (report["sha256"] != portal[edition] or report["production_approved"] is not False
              or not report["mfa_login_after_restore"] or report["clean_stops"] != 2
              or report["portal_and_api_history"] != [60, 100, 60]
              or report["previous_best_after_recovery"] != 100):
            raise ValueError("Incomplete portal restore")
        receipts[edition] = data, report["elapsed_seconds"]
    for edition, (data, elapsed) in receipts.items():
        (trial / (edition + ".json")).write_bytes(data)
        print(edition, elapsed)
    lines = [line for line in log.splitlines() if line.startswith(
        ("PRETTY_NAME=", "Linux ", "Python ", "Docker version ", "v26.", "START ", "Fresh installation · ",
         "HTTPS · student private draft", "Preserved grants,", "Recovered installation · ", "FINISHED",
         "Incomplete .50 backup stopped", "Rollback verified on HTTPS:", "Administrator readiness:",
         "[VM] trial result ", "STOP")) or re.fullmatch(r"[0-9a-f]{64}  (standard|google)\.json", line)]
    scope = (f"Update SHA-256 {upgrade_sha or UPDATE_SHA}" if portal is None else
             "\n".join(f"{key} SHA-256 {portal[key]}" for key in ("standard", "google")))
    if setup:
        scope = "Setup tool SHA-256 " + expected["standard"]["tool_sha256"] + "\n" + "\n".join(
            f"{edition} compact ZIP SHA-256 {expected[edition]['kit_sha256']}" for edition in ("standard", "google"))
        if replacement:
            scope += "\nOperations tool SHA-256 " + expected["standard"]["operations_sha256"]
    (trial / "vm.txt").write_text(f"{scope}\nField kit SHA-256 {FIELD_SHA}\n"
                                  + "\n".join(lines) + "\n")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("prepare").add_argument("folder", type=Path)
    runner = commands.add_parser("run")
    portal = commands.add_parser("portal")
    upgrade = commands.add_parser("portal-upgrade")
    upgrades = {n: commands.add_parser(f"portal{n}-upgrade") for n in range(48, 55)}
    setup51 = commands.add_parser("portal51-setup")
    replacements = {n: commands.add_parser(f"portal{n}-replace") for n in range(51, 55)}
    for command in (setup51, *replacements.values()):
        for item in ("vm", "out", "kits", "tool"):
            command.add_argument(item, type=Path)
        command.add_argument("sha256")
    for release, command in replacements.items():
        command.add_argument("operations", type=Path)
        command.add_argument("operations_sha256")
        command.set_defaults(release=release)
    for command in (runner, portal, upgrade, *upgrades.values()):
        for item in ("vm", "out", "update"):
            command.add_argument(item, type=Path)
    portal.add_argument("standard")
    portal.add_argument("google")
    upgrade.add_argument("sha256")
    for release, command in upgrades.items():
        command.add_argument("sha256")
        command.add_argument("before", type=Path, metavar=f"before{release - 1}")
        command.set_defaults(previous=f"before{release - 1}")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.folder)
    elif args.action == "portal":
        run(args.vm.resolve(strict=True), args.out, args.update, {"standard": args.standard, "google": args.google})
    elif args.action == "portal-upgrade":
        run(args.vm.resolve(strict=True), args.out, args.update, upgrade_sha=args.sha256)
    elif hasattr(args, "previous"):
        run(args.vm.resolve(strict=True), args.out, args.update, upgrade_sha=args.sha256, **{args.previous: args.before})
    elif args.action == "portal51-setup":
        run(args.vm.resolve(strict=True), args.out, args.kits, setup=(args.tool, args.sha256))
    elif hasattr(args, "operations"):
        run(args.vm.resolve(strict=True), args.out, args.kits, setup=(args.tool, args.sha256),
            operations=(args.operations, args.operations_sha256), release=args.release)
    else:
        run(args.vm.resolve(strict=True), args.out, args.update)
