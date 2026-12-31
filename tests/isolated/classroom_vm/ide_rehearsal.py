"""Run a .61, .62 or .63 ARM64 test plan on a disposable Ubuntu base."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]

import first_class as arm
import first_class_negative as negative
import first_class_verify as gate
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require


MODES = ("install", "update", "capacity40")
BASE_FILES = ("classroom_vm/ag-init", "classroom_vm/ag-trial", "classroom_vm/assemble",
              "classroom_vm/boot.swift", "classroom_vm/prepare.sh", "bicycle_vm/boot.entitlements", "path")


def inventory(scratch):
    """Refuse any unexpected file, mount, link or replaced object in the fresh private tree."""
    base = scratch / "base"
    vm = Path(_read(base / "path", 4096).decode().strip())
    _require(vm.parent == base and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", vm.name),
             "Unexpected VM path")
    directories = {scratch, base, base / "bicycle_vm", base / "classroom_vm", vm}
    files = {base / name for name in BASE_FILES} | {vm / name for name in arm.run.ASSETS}
    info = scratch.lstat()
    observed = {}
    for path in (scratch, *scratch.rglob("*")):
        meta = path.lstat()
        _require(meta.st_uid == os.getuid() and meta.st_dev == info.st_dev
                 and ((path in directories and stat.S_ISDIR(meta.st_mode))
                      or (path in files and stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)),
                 "Unexpected VM artifact. The trial will be preserved.")
        observed[path] = (meta.st_ino, meta.st_size, meta.st_mtime_ns)
    _require(set(observed) == directories | files, "Incomplete VM inventory")
    return observed, sum(observed[p][1] for p in files)


def _command(script, *args):
    subprocess.run([sys.executable, "-ISB", HERE / script, *args], check=True, stdin=subprocess.DEVNULL)


def scenarios(release, final_only):
    if release == 63 and not final_only:
        return ("update",)
    if release == 62 and not final_only:
        return ("update", "capacity40")
    _require(release == 61, "Only .61 supplies the detached backup trial")
    return ("final",) if final_only else MODES


def verify(media, output, *, final_only=False, release=61):
    """Rebuild every input digest and negative result. Never boot, regenerate a report or remove files."""
    arm.run.x86_host.private(output)
    records = {}
    for mode in scenarios(release, final_only):
        home = output / mode
        arm.run.x86_host.private(home)
        listing = arm.manifest(media, mode, release=release)
        gate.verify(home, mode, listing, True, release=release)
        expected = negative.check(home, mode, release)
        raw = _read(output / f"{mode}-negative.json", 64 << 10)
        gate.base._exact(json.loads(raw, object_pairs_hook=gate._unique), expected, "negative")
        _require(all(not os.path.lexists(home / p) for p in (*arm.run.ASSETS, "input.tar")),
                 "Guest cleanup incomplete")
        records[mode] = dict(inputs=sha256(listing).hexdigest(), rejected=expected["count"],
                             verified=sha256(_read(home / "verified.json", 65536)).hexdigest(),
                             negative=sha256(raw).hexdigest())
    return records


def rehearse(media, output, node, *, final_only=False, release=61):
    # No option accepts a pre-existing image or adopts a failed run for cleanup.
    _require(media.is_dir() and media.resolve(strict=True) == media and node.is_file()
             and node.resolve(strict=True) == node, "Use physical media and the pinned ARM64 Node archive")
    modes = scenarios(release, final_only)
    for mode in modes:
        arm.manifest(media, mode, release=release)
    with qa_run.attempt(output, media) as (scratch, report):
        base = scratch / "base"
        _command("practice/prepare.py", "arm64", base, "--node", node)
        before, size = inventory(scratch)
        # Run serially. At most one writable VM clone is needed, including during the load test.
        for mode in modes:
            home = output / mode
            _command("first_class.py", mode, base, home, "--release", str(release), "--media", media)
            _command("first_class_negative.py", mode, home, "--release", str(release),
                     "--output", output / f"{mode}-negative.json")
        records = verify(media, output, final_only=final_only, release=release)
        _require(inventory(scratch) == (before, size), "VM base changed during trial")
        report.update(passed=True, production_approved=False, release=gate.pair(release)[1].VERSION,
                      temporary_file_bytes=size, modes=records)
        free_before = shutil.disk_usage(output).free
    arm.report_cleanup("시험용 기본 디스크와 준비 파일", size, free_before, shutil.disk_usage(output).free)


def print_verification(media, output, *, final_only, release=61):
    # Keep per-directory progress out of the machine-readable report.
    with redirect_stdout(sys.stderr):
        result = verify(media, output, final_only=final_only, release=release)
    print(json.dumps(result, sort_keys=True))


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=_cli_path)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--release", type=int, choices=(61, 62, 63), default=61)
    parser.add_argument("--final-only", action="store_true",
                        help="Use the final backup pair instead of installation, update and capacity")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--node", type=_cli_path, help="Start a new trial on Apple Silicon")
    action.add_argument("--verify", action="store_true", help="Read-only verification of existing guest pairs")
    args = parser.parse_args()
    if args.release != 61 and args.final_only:
        parser.error("The detached backup pair requires --release 61.")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB without sudo.")
    os.umask(0o077)
    if args.verify:
        print_verification(args.media, args.output, final_only=args.final_only, release=args.release)
    elif sys.platform != "darwin" or os.uname().machine != "arm64":
        parser.error("Start a fresh run on Apple Silicon")
    else:
        rehearse(args.media, args.output, args.node, final_only=args.final_only, release=args.release)


if __name__ == "__main__":
    main()
