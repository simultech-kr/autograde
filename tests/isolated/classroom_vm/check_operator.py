"""Check both operator ZIPs in a fresh Ubuntu ARM64 guest, or verify existing receipts offline.

Use python3.12 -ISB check_operator.py --media ZIP_FOLDER --kit CHECKER.pyz
with --output NEW --node LINUX_ARM64_TGZ on Apple Silicon. Only base preparation
needs the network. Use --verify EXISTING for a full run or its portable reports/.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import ide_rehearsal as plan
import operator_arm64 as guest
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require


def _encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _receipt(listing, hashes):
    return dict(target="ubuntu-arm64", virtual_machine=True, synthetic=True, production_approved=False,
                kit_sha256=listing[:64].decode("ascii"), archive_sha256=dict(guest.PINS),
                staged_sha256=sha256(listing).hexdigest(), files=hashes)


def verify(media: Path, kit: Path, destination: Path) -> dict:
    """Verify the portable reports without launching the supplied checker or writing any file."""
    listing = guest.manifest(media, kit)
    hashes = {}
    for edition in guest.EDITIONS:
        folder = destination / edition
        raw = _read(folder / "summary.json", 128 << 10)
        result = json.loads(raw.decode(), object_pairs_hook=_unique)
        _require(type(result) is dict and type(result.get("trial")) is dict, f"Invalid {edition} report")
        guest.validate(result, edition, listing[:64].decode("ascii"))
        hashes[edition] = {}
        for name, expected in guest.files(result).items():
            _require(_read(folder / name, 256 << 10) == expected, f"Changed {edition}/{name}")
            hashes[edition][name] = sha256(expected).hexdigest()
    receipt = _receipt(listing, hashes)
    _require(_read(destination / "host.json", 4096) == _encode(receipt), "Check the host receipt and inputs")
    return receipt


def _check_guest(home, listing, receipt):
    _require(_read(home / "staged.sha256", 4096) == listing
             and _receipt(listing, guest.hashes(home)) == receipt, "Guest and original files differ")


def save(home: Path, media: Path, kit: Path, destination: Path) -> dict:
    """Publish seven new files only. Even a successful export leaves its source guest untouched."""
    _require(destination.is_absolute() and destination.parent.resolve(strict=True) == destination.parent
             and not destination.is_relative_to(home.resolve(strict=True))
             and not destination.is_relative_to(media.resolve(strict=True)) and not os.path.lexists(destination),
             "Use a new physical destination outside the guest and original ZIP folder")
    listing = guest.manifest(media, kit)
    results = guest.recover(home)
    receipt = _receipt(listing, guest.hashes(home))
    _check_guest(home, listing, receipt)
    destination.mkdir(mode=0o700)
    for edition in guest.EDITIONS:
        folder = destination / edition
        folder.mkdir(mode=0o700)
        for name, data in guest.files(results[edition]).items():
            _write(folder / name, data)
    _write(destination / "host.json", _encode(receipt))
    _require(verify(media, kit, destination) == receipt, "Recheck the exported reports")
    return receipt


def _evidence(home, receipt):
    return dict(host_sha256=sha256(_encode(receipt)).hexdigest(),
                guest_log_sha256=sha256(_read(home / "guest.log", 256 << 10)).hexdigest(),
                report_raw_sha256=sha256(_read(home / "report.raw", guest.arm.run.DISK_SIZE)).hexdigest(),
                stamps_sha256=sha256(_read(home / "staged.json", 4096)).hexdigest())


def _verify_run(media, kit, output):
    guest.arm.run.x86_host.private(output)
    home = output / "guest"
    guest.arm.run.x86_host.private(home)
    _require(not any(output.glob("work-*"))
             and not any(os.path.lexists(home / p) for p in (*guest.arm.run.ASSETS, "input.tar")),
             "Guest or base cleanup incomplete")
    receipt = verify(media, kit, output / "reports")
    guest.recover(home)
    _check_guest(home, guest.manifest(media, kit), receipt)
    raw = _read(output / "verified.json", 4096)
    record = json.loads(raw, object_pairs_hook=_unique)
    base, clone = record["base_bytes"], record["clone_and_input_bytes"]
    _require(type(base) is type(clone) is int and base > 0 and clone > 0, "Invalid VM byte counts")
    expected = dict(_evidence(home, receipt), passed=True, production_approved=False, base_bytes=base,
                    clone_and_input_bytes=clone, temporary_file_bytes=base + clone)
    _require(raw == _encode(expected) and _read(output / "summary.json", 4096) ==
             _encode(dict(expected, scratch_removed=True)), "Incomplete or changed host record")
    return receipt


def rehearse(media, kit, output, node):
    """Only the foreground process that created this new trial may release its VM files."""
    _require(sys.platform == "darwin" and os.uname().machine == "arm64" and node.is_file()
             and node.resolve(strict=True) == node, "Use Apple Silicon and the Linux ARM64 Node archive")
    listing = guest.manifest(media, kit)
    with qa_run.attempt(output, media) as (scratch, record):
        base, home = scratch / "base", output / "guest"
        plan._command("practice/prepare.py", "arm64", base, "--node", node)
        before, size = plan.inventory(scratch)
        guest.boot(base, home, media, kit)
        receipt = save(home, media, kit, output / "reports")
        _check_guest(home, listing, receipt)
        evidence = _evidence(home, receipt)
        _require(guest.manifest(media, kit) == listing and plan.inventory(scratch) == (before, size),
                 "Original inputs or VM base changed. Preserving the trial.")
        # A clean shutdown does not prove a file has been released by a host service.
        # Retain a busy disk and the verified reports instead of interrupting its reader.
        verified_builds.idle(home)
        for path in before:
            if path.name in guest.arm.run.ASSETS:
                verified_builds.idle(path)
        _require(plan.inventory(scratch) == (before, size), "VM base changed while checking file use")
        clone = guest.cleanup(home)
        record.update(evidence, passed=True, production_approved=False, base_bytes=size,
                      clone_and_input_bytes=clone, temporary_file_bytes=size + clone)
        free = shutil.disk_usage(output).free
    guest.arm.report_cleanup("시험용 기본 디스크와 준비 파일", size, free, shutil.disk_usage(output).free)
    return _verify_run(media, kit, output)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True, help="Folder containing both operator ZIPs")
    parser.add_argument("--kit", type=_cli_path, required=True, help="Offline checker .pyz")
    parser.add_argument("--node", type=_cli_path, help="Node 26.15.1 Linux ARM64 tar.gz for a new VM")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, help="New trial directory")
    mode.add_argument("--verify", type=_cli_path, help="Existing full trial or portable reports directory")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as a regular user")
    if bool(args.node) != bool(args.output):
        parser.error("Use --node only together with --output")
    if args.verify:
        check = verify if os.path.lexists(args.verify / "host.json") else _verify_run
        result = check(args.media, args.kit, args.verify)
    else:
        os.umask(0o077)
        result = rehearse(args.media, args.kit, args.output, args.node)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
