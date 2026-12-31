"""Cross-boot Ubuntu ARM64 relocation trial. Offline --verify never launches a guest."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from uuid import UUID

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ide_rehearsal as plan
import relocation_vm as vm
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run, verified_builds
from scripts.portal_update.progress_release import COMMITS, INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
WHEEL = "c963854ad859be688e73636d62399fbc4bf99946c6c524089b8c5a5555a31878"
RELEASE = dict(standard="classroom-b12a251d2ec58051", google="classroom-e7354edbdf4fe40f")
ROUTES = dict.fromkeys(("api", "api_route", "instructor_login", "instructor_portal",
                        "next", "student_bootstrap", "student_portal", "web"), True)


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n").encode()


def check(value, expected):
    _require(encode(value) == encode(expected), "Incomplete or changed relocation record")


def pin(value):
    _require(type(value) is str and re.fullmatch("[a-f0-9]{64}", value), "Invalid file digest")
    return value


def measurement(value):
    _require(type(value) in (int, float) and 0 <= value <= 86400, "Invalid measurement")
    return value


def times(stats):
    low, high = measurement(stats["p95"]), measurement(stats["max"])
    _require(low <= high, "Invalid p95")
    return dict(p95=low, max=high)


def common(edition, count):
    return dict(platform="ubuntu", worker_count=2, operator_zip=edition, rubric_enabled=edition == "google",
                archive_sha256=INSTALLERS[edition, 2], release_id=RELEASE[edition],
                source_commit=COMMITS[2], modified=False, google_available=edition == "google",
                image=IMAGE, wheel_sha256=WHEEL, source_files=459,
                routes=[dict(internal=ROUTES, https=ROUTES)] * count)


def validate(source, target, edition):
    """Explicit schemas keep synthetic login, backup, and source contents out of retained reports."""
    for report, phase in ((source, "source"), (target, "target")):
        _require(type(report["transfer_bytes"]) is int and
                 0 < report["transfer_bytes"] <= vm.DISK_SIZE - vm.TRANSFER, "Transfer size")
        check(report, dict(phase=phase, edition=edition, passed=True, synthetic=True, production_approved=False,
                           boot_id=str(UUID(report["boot_id"])), issuer_sha256=pin(report["issuer_sha256"]),
                           transfer_bytes=source["transfer_bytes"], transfer_sha256=pin(source["transfer_sha256"]),
                           source_check=pin(source["source_check"]), trial=report["trial"]))
    _require(source["boot_id"] != target["boot_id"] and source["issuer_sha256"] != target["issuer_sha256"],
             "Use independent boots and new TLS issuers")
    a, b = source["trial"], target["trial"]
    before = a["original"]
    _require(type(before["source_bytes"]) is int and before["source_bytes"] > 0, "Original answers")
    check(before, dict(students=40, receipts=80, archives=80, published=80,
                       source_bytes=before["source_bytes"], sha256=pin(before["sha256"])))
    restart, stop = a["unpublished_on_restart"], a["unpublished_on_stop"]
    _require(type(restart) is type(stop) is int and 0 < restart <= stop <= 40, "Interrupted queue")
    timing = dict(submissions=40)
    for key in ("receipt_to_running", "running_to_graded", "graded_to_publication", "receipt_to_publication"):
        metric = key + "_seconds"
        timing[metric] = times(a["timing"][metric])
    waves = {}
    for phase, limit in (("first", 86400), ("second", 25.1)):
        values = a[phase]
        low, high = measurement(values["min_remaining_seconds"]), measurement(values["max_remaining_seconds"])
        _require(low <= high <= limit, "Deadline window")
        waves[phase] = dict(min_remaining_seconds=low, max_remaining_seconds=high,
                            receipt_seconds=times(values["receipt_seconds"]))
    check(a, dict(**common(edition, 2), **waves, original=before, timing=timing,
                  students=40, web=20, ide=20, unpublished_on_restart=restart, unpublished_on_stop=stop,
                  setup_seconds=times(a["setup_seconds"]), drain_seconds=measurement(a["drain_seconds"]),
                  submissions=80, published=80, receipt_lookups=80, replays=8, rejected_upload_persisted=False,
                  admission_check_passed=True, verified_backup_receipts=80, lookup_after_deadline=True,
                  exports=["latest", "best"]))
    check(b, dict(**common(edition, 1), replacement=dict(
        original_and_restored_match=True, original=before, source_downloads=80,
        foreign_source_denials=40, student_sessions_denied=40, ide_tokens_denied=20, instructor_session_denied=True,
        sessions_revoked_before_start=True, restored_owner_mfa_login=True,
        restored_stopped=True, after_deadline=True, exports=["latest", "best"],
        resubmission_score=60, previous_best=100, replacement_backup_receipts=81,
        protected_setup=True, direct_launch_denied=True, report_checked=True, blocked_bad_digest=True,
        blocked_altered_copy=True, separate_database=True, separate_physical_host=False,
        scoped_results_preserved=True, target_endpoints_preserved=True)))


def receipt(first, second, edition, listing):
    validate(first, second, edition)
    second_listing = vm.arm.run.sums(vm._pins("target", edition, first["transfer_sha256"]))
    return dict(edition=edition, source=first, target=second, production_approved=False,
                operator_sha256=sha256(_read(vm.CODES[-1], 1 << 20)).hexdigest(),
                source_inputs_sha256=sha256(listing).hexdigest(),
                target_inputs_sha256=sha256(second_listing).hexdigest())


def verify(media, kit, edition, path):
    raw = _read(path, 64 << 10)
    item = json.loads(raw, object_pairs_hook=_unique)
    expected = receipt(item["source"], item["target"], edition, vm.manifest(media, kit, edition))
    _require(raw == encode(expected), "Changed relocation receipt or input")
    return expected


def save(media, kit, edition, source, target, output):
    first = vm.recover(source)
    second = vm.recover(target)
    listing = vm.manifest(media, kit, edition)
    _require(listing == _read(source / "staged.sha256", 4096) and
             vm.manifest(media, kit, edition, source) == _read(target / "staged.sha256", 4096),
             "Recheck operator files")
    result = receipt(first, second, edition, listing)
    with output.open("xb") as f:
        f.write(encode(result))
        f.flush()
        os.fsync(f.fileno())
    check(verify(media, kit, edition, output), result)
    return result


def release_disks(base, before):
    """A container runtime may still hold preparation scripts, even with the VM powered off."""
    directory = Path(_read(base / "path", 4096).decode().strip())
    _require(directory.parent == base and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", directory.name)
             and directory.resolve(strict=True) == directory and directory.lstat().st_ino == before[directory][0],
             "VM assembly path changed")
    descriptor = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        def unchanged(name):
            _require(os.path.samestat(directory.lstat(), os.fstat(descriptor))
                     and os.fstat(descriptor).st_ino == before[directory][0], "Replaced image folder")
            vm.arm._image_identity(descriptor, name)
            info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
            _require(before[directory / name] == (info.st_ino, info.st_size, info.st_mtime_ns),
                     "Replaced image file")

        for name in vm.arm.run.ASSETS:
            verified_builds.idle(directory / name)
            unchanged(name)
        for name in vm.arm.run.ASSETS:
            verified_builds.idle(directory / name)
            unchanged(name)
            os.unlink(name, dir_fd=descriptor)
        return sum(before[directory / name][1] for name in vm.arm.run.ASSETS)
    finally:
        os.close(descriptor)


def run(args):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() != 0 and __debug__,
             "Use an ordinary Apple Silicon test account")
    media, kit, edition = args.media, args.kit, args.edition
    vm.manifest(media, kit, edition)
    with qa_run.attempt(args.output, media, preserve_busy=True) as (scratch, summary):
        base = scratch / "base"
        plan._command("practice/prepare.py", "arm64", base, "--node", args.node)
        before, size = plan.inventory(scratch)
        source, target = args.output / "source", args.output / "target"
        first = vm.boot(base, source, media, kit, edition)
        second = vm.boot(base, target, media, kit, edition, source)
        record = args.output / "relocation.json"
        check(save(media, kit, edition, source, target, record),
              receipt(first, second, edition, vm.manifest(media, kit, edition)))
        for path in (source, target):
            verified_builds.wait_idle(path)
        _require(plan.inventory(scratch) == (before, size), "Base VM changed")
        clones = vm.cleanup(target) + vm.cleanup(source)
        verify(media, kit, edition, record)
        _require(plan.inventory(scratch) == (before, size), "Base VM changed")
        disks = release_disks(base, before)
        summary.update(passed=True, synthetic=True, production_approved=False, disks_removed=True,
                       temporary_file_bytes=clones + disks, preparation_bytes=size - disks,
                       receipt_sha256=sha256(_read(record, 64 << 10)).hexdigest())


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "kit"):
        parser.add_argument("--" + name, required=True, type=_cli_path)
    parser.add_argument("--edition", required=True, choices=tuple(RELEASE))
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if bool(args.output) != bool(args.node) or not __debug__:
        parser.error("새 시험에만 --node를 지정하고 최적화를 끄세요.")
    os.umask(0o077)
    if args.verify:
        verify(args.media, args.kit, args.edition, args.verify)
    else:
        run(args)
    print("Verified", args.edition, "Ubuntu guest relocation · not approved for production")


if __name__ == "__main__":
    main()
