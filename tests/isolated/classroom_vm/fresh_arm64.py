"""Test both .62 classroom ZIPs on an isolated Ubuntu ARM64 guest with detached restoration.

Use python3.12 -ISB fresh_arm64.py OUTPUT --media ORIGINALS --node LINUX_ARM64_TGZ.
Recheck a completed OUTPUT with --verify in place of --node. The verifier never
starts a machine, creates a missing report, or removes an earlier trial.
"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import file_digest, sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]

import first_class as arm
import first_class_verify as gate
import ide_rehearsal as plan
from scripts import build_classroom62 as build
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require
from tests.isolated.final_vm_install import derive, _replace

CPU = "ubuntu-arm64"
CONTINUITY = "Autograde-Continuity-R10.49.62"
ZIP_PIN = "5aff34b1ea5181988ad0de22770a956bde4b23604434e532f26913633e0fc8f5"
TOOL_PIN = "16ba9357d8772f6f8c4da5cafab05aec7ac6d3389e04856fc83e9b7ac3040849"
INPUT_PIN = "88d9ecac387c6722f7e67ccd78c5c740c3bf37e8cf4917b4eec2e3156fdd7a0b"
MODE = "fresh-final"


def package(edition):
    raw = arm.checked(build.DELIVERY, build.DELIVERY_PIN, 16 << 10)
    return build.base.delivery._select(raw, build.filename(CPU, edition), "institution")


def _driver():
    # Stage only the complete new classroom ZIPs. The QA interpreter reads the offline
    # wheels from the Google edition. Each server installs using only its own kit.
    source = arm.checked(HERE / "accounts_trial",
                         "5472db1d30c433621bdaa6ac656678d6d201475a0f000590d355d2bf1b3c9e1c", 16384).decode()
    begin = source.index("# The field bundle")
    end = source.index('checks/bin/python -IB "$exercise" --help')
    source = source[:begin] + '''for edition in standard google; do
    unzip -q "media/Autograde-Classroom-R10.49.62-$edition-ubuntu-arm64.zip" -d "media/$edition"
done
source_kit=media/google/server/Autograde-Compact-google-ubuntu-arm64.zip
unzip -p "$source_kit" packages.zip > qa.zip
unzip -q qa.zip 'wheels/*.whl' -d qa-cache
python3.12 -IB -m venv checks
checks/bin/python -IB -m pip install -q --no-index --no-deps --disable-pip-version-check qa-cache/wheels/*.whl
unzip -p media/standard/server/Autograde-Compact-standard-ubuntu-arm64.zip server.tar.gz |
    tar -xzf - --strip-components=2 Autograde-Institution-Python/source/src
exercise=tests/isolated/fresh_arm64_guest.py
''' + source[end:]
    cleanup = "-name 'ag-setup-*'"
    source = _replace(source, cleanup, cleanup + " -o -name 'ag-final-*' -o -name 'ag62-*'")
    return _replace(source, "@MODE@", "install").encode()


def _fixtures():
    for name, data in arm.qa_sources(61, arm64=True, mode="install"):
        if name == "tests/isolated/check_ubuntu_ide_release.py":
            continue
        if name == "tests/isolated/ide_vm_install.py":
            trial, final = derive(data, _read(HERE.parent / "check_mac_final_backup.py", 64 << 10))
            body = _replace(trial.decode(), "from ide_vm_update import IDE_CHECKS, VERSIONS, _probe, current",
                            "from ide_vm_update import IDE_CHECKS\nfrom receipt_vm_update import _probe\n"
                            "from scripts.portal_update import receipt_install as current\nVERSIONS = {62: current}")
            body = _replace(body, "_probe(path, web, 61)", "_probe(path, web, 62)")
            data = _replace(body, "args.media, work, 61,", "args.media, work, 62,").encode()
            yield "tests/isolated/final_guest.py", _replace(
                final.decode(), 'reply["release"] == "R10.49.61"', 'reply["release"] == "R10.49.62"').encode()
        yield name, data
    for entry in ("scripts/portal_update/receipt_release.py", "scripts/portal_update/receipt_install.py",
                  "tests/isolated/receipt_installed_files.py", "tests/isolated/receipt_vm_update.py"):
        yield entry, _read(ROOT / entry, 64 << 10)
    yield "tests/isolated/fresh_arm64_guest.py", _read(HERE / "fresh_arm64_guest.py", 64 << 10)
    yield "fast_update_trial", _driver()


def inventory(media, packages=None):
    # pytest is a dependency of the isolated HTTPS test driver, never of a classroom.
    # Take just its five wheels from the already pinned field archive.
    room = arm.vm.ROOM
    with arm._regular(media / room / (room + ".zip")) as (stream, size):
        _require(0 < size < 700 << 20 and file_digest(stream, "sha256").hexdigest() == arm.vm.FIELD_SHA,
                 "Use the reviewed offline QA dependency source")
        with ZipFile(stream) as outer, ZipFile(BytesIO(outer.read(f"{room}/offline/google/ubuntu-arm64.zip"))) as wheels:
            for prefix in ("pytest", "iniconfig", "packaging", "pluggy", "pygments"):
                name, = (n for n in wheels.namelist() if n.startswith("wheels/" + prefix + "-") and n.endswith(".whl"))
                yield "qa-cache/" + name, wheels.read(name)
    for edition in arm.run.EDITION:
        row = package(edition)
        if packages is not None:
            data = arm.checked(packages / edition / row["name"], row["sha256"], 200 << 20)
        else:
            archive = BytesIO()
            build.common.serialize(build.assemble(media, CPU, edition), archive)
            data = archive.getvalue()
        _require(len(data) == row["size"] and sha256(data).hexdigest() == row["sha256"], "Wrong classroom ZIP")
        yield "media/" + row["name"], data
    raw = arm.checked(media / CONTINUITY / (CONTINUITY + ".zip"), ZIP_PIN, 1 << 20)
    with ZipFile(BytesIO(raw)) as archive:
        tool = archive.read("Autograde-Continuity.pyz")
    _require(sha256(tool).hexdigest() == TOOL_PIN, "Wrong final backup tool")
    yield "media/Autograde-Continuity.pyz", tool
    sums = "docs/testing/assets/compact62/SHA256SUMS"
    yield sums, arm.checked(ROOT / sums, build.release.SUMS_PIN, 4096)
    yield from _fixtures()


def manifest(media, tar=None, packages=None):
    def add(name, raw):
        info = tarfile.TarInfo(name)
        info.mode, info.size = 0o600, len(raw)
        tar.addfile(info, BytesIO(raw))

    checks = {}
    for path, data in inventory(media, packages):
        _require(path not in checks, "Repeated guest file")
        checks[path] = sha256(data).hexdigest()
        if path.endswith(".py"):
            compile(data, path, "exec")
        if tar:
            add(path, data)
    listing = "".join(f"{pin}  {name}\n" for name, pin in checks.items()).encode("ascii")
    _require(sha256(listing).hexdigest() == INPUT_PIN, "Review fresh ARM64 guest inputs")
    if tar:
        add("SHA256SUMS", listing)
    return listing


def boot(base, home, media, packages=None):
    arm.run.x86_host.private(base)
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
        listing = manifest(media, tar, packages)
    with (home / "staged.sha256").open("xb") as stream:
        stream.write(listing)
    fd = os.open(home, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        staged = {"input.tar": arm._image_identity(fd, "input.tar")}

        def remember():
            for name in arm.run.ASSETS:
                staged[name] = arm._image_identity(fd, name)

        print(f"Starting the isolated classroom. See {home}/guest.log", flush=True)
        arm.run.boot_arm(base, home, on_staged=remember)
        verify(home, listing, create=True)
        # Keep the guest disk if the delivery changed during the run or any
        # negative check fails. Only this foreground process owns the clone.
        _require(manifest(media, packages=packages) == listing, "Classroom inputs changed during boot")
        confirmed(home, listing)
        size = sum(identity[2] for identity in staged.values())
        arm._release_clone(home, fd, staged)
        return size
    finally:
        os.close(fd)


def expected(edition, mode=MODE, release=62):
    _require(release == 62 and mode == MODE and edition in arm.run.EDITION, "Unknown classroom")
    result = gate.expected(edition, "final", 61)
    spec = build.release
    checked = result["checked_files"]
    result.update(gate.base._fresh(edition, False, gate.base._compact(spec), {}, spec))
    result.update(checked_files=checked, restore_history_verified=False)
    result["detached"]["tool_sha256"] = TOOL_PIN
    for start in result["account_checks"]["starts"]:
        start.update(release=spec.VERSION, wheel_sha256=spec.WHEEL, receipt_recovery_enabled=True,
                     server_modules_checked=5, student_modules_checked=2)
    result["classroom"] = dict(sha256=package(edition)["sha256"], grader_sha256=build.GRADERS["arm64"],
                               grader_checks=["verified", "installed" if edition == "standard" else "ready", "ready"])
    return result


def verify(home, listing, *, create=False):
    arm.run.x86_host.private(home)
    _require(sha256(listing).hexdigest() == INPUT_PIN, "Wrong guest listing")
    # An independent instance keeps archived update and install pins untouched.
    spec = spec_from_file_location("fresh_gate", HERE / "first_class_verify.py")
    validator = module_from_spec(spec)
    spec.loader.exec_module(validator)
    validator.expected = expected
    validator.input_pin = lambda release, mode: INPUT_PIN if (release, mode) == (62, MODE) else None
    validator.verify(home, MODE, listing, not create, release=62)


ALTERATIONS = {
    "classroom.sha256": "0" * 64, "classroom.grader_sha256": "0" * 64,
    "classroom.grader_checks.1": "skipped", "tool_sha256": build.release.previous.SETUP_PIN,
    "operations_sha256": build.release.previous.OPERATIONS_PIN,
    "account_checks.starts.0.receipt_recovery_enabled": False,
    "account_checks.starts.1.student_modules_checked": 1,
    "account_checks.starts.1.wheel_sha256": build.release.previous.WHEEL,
    "account_checks.faculty_history_denied": 200, "account_checks.admin.grant_from_backup": False,
    "routes.1.https.student_portal": False, "routes.1.https.api": False,
    "portal_and_api_history.2": 100, "student_latest_and_previous_best.1": 60,
    "course_start.after_restore_or_upgrade": True, "previous_ide_session_revoked": False,
    "student_pdf_and_download_history": False, "content_commit_preserved": False,
    "detached.original_unreadable_during_recovery": False, "detached.latest_data_compared": True,
    "detached.tool_sha256": gate.FINAL_TOOL, "detached.access_review_required": False,
    "detached.proof_and_closure_hashes_checked": False, "detached.synthetic_confirmation": False,
    "detached.seal_counts.official.receipts": 3, "detached.seal_counts.official.published": 1,
    "detached.seal_counts.roster_counts.platform_enrollments": 0,
    "detached.seal_counts.ide_history.learning_checkpoints": 1,
    "ide_files_verified_after_reopening": False, "ide_history.1.extension_history_compared": False,
    "replacement_backup_verified": False, "external_google_account_tested": True, "production_approved": True,
    **{f"detached.rejected.{n}": "unchecked" for n in range(len(gate.FINAL_DENIALS))},
}


def refusals(edition, actual):
    """Challenge the schema on private copies. A raw VM result is never modified."""
    required = expected(edition)
    gate.base._exact(actual, required, edition)
    for key, wrong in ALTERATIONS.items():
        sample = deepcopy(actual)
        field = sample
        parts = [int(part) if part.isdecimal() else part for part in key.split(".")]
        for part in parts[:-1]:
            field = field[part]
        field[parts[-1]] = wrong
        try:
            gate.base._exact(sample, required, edition)
        except ValueError:
            continue
        raise ValueError(f"Malformed {edition} receipt accepted at {key}")
    return len(ALTERATIONS)


def confirmed(home, listing):
    """Match the raw report and challenge the verifier before removing any boot files."""
    verify(home, listing)
    result = json.loads(_read(home / "verified.json", 64 << 10))
    result["malformed_reports_rejected"] = {
        ed: refusals(ed, json.loads(_read(home / (ed + ".json"), arm.run.PAYLOAD_LIMIT)))
        for ed in arm.run.EDITION
    }
    return result


def recheck(media, output):
    """Read a completed trial without adopting its files for cleanup."""
    arm.run.x86_host.private(output)
    home = output / MODE
    arm.run.x86_host.private(home)
    _require(not any(os.path.lexists(home / name) for name in (*arm.run.ASSETS, "input.tar")),
             "VM disk cleanup incomplete")
    return confirmed(home, manifest(media))


def rehearse(media, output, node):
    _require(node.is_file() and node.resolve(strict=True) == node, "Use the pinned ARM64 Linux Node archive")
    manifest(media)
    with qa_run.attempt(output, media) as (work, report):
        base = work / "base"
        plan._command("practice/prepare.py", "arm64", base, "--node", node)
        before, size = plan.inventory(work)
        clone_size = boot(base, output / MODE, media)
        result = recheck(media, output)
        _require(plan.inventory(work) == (before, size), "VM base changed. Preserving the trial.")
        report.update(result, passed=True, temporary_file_bytes=size + clone_size,
                      base_bytes=size, clone_and_input_bytes=clone_size)
        free = shutil.disk_usage(output).free
    arm.report_cleanup("시험용 기본 디스크와 준비 파일", size, free, shutil.disk_usage(output).free)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=_cli_path)
    parser.add_argument("--media", type=_cli_path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--node", type=_cli_path)
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    if (not args.media.is_dir() or args.media.resolve(strict=True) != args.media
            or args.output.is_relative_to(args.media) or args.output.resolve() != args.output):
        parser.error("Use physical directories and keep reports outside the original media")
    if args.verify:
        with redirect_stdout(sys.stderr):
            result = recheck(args.media, args.output)
        print(json.dumps(result, sort_keys=True))
    elif sys.platform != "darwin" or os.uname().machine != "arm64":
        parser.error("Starting a new guest requires Apple Silicon")
    else:
        rehearse(args.media, args.output, args.node)


if __name__ == "__main__":
    os.umask(0o077)
    main()
