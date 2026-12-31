"""Offline Ubuntu ARM64: use the Classroom ZIPs for both grader and server.

The old Field archive contributes only the pinned QA Python wheels. No
external server, grader, student data or account is staged. --verify checks
all recorded evidence again without booting a VM.
"""
from argparse import ArgumentParser
import fcntl
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import sys
import tarfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
original = sys.path[:]
sys.path[:0] = [str(HERE.parent), str(ROOT)]
try:
    import accounts
    import accounts_verify as receipts
    from practice import deploy55 as grader
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original

vm, base, release = grader.vm, grader.base, grader.release
CATALOG = "docs/testing/assets/compact55/SHA256SUMS"


def trial_bytes():
    initial = grader.trial_bytes()
    _require(initial.endswith(b"echo FINISHED\n"), "Review grader trial end")
    return initial.removesuffix(b"echo FINISHED\n") + _read(HERE / "classroom55_full.sh", 16384)


def wheels(media):
    """Load no image, preparation tool, npm file or application from the Field kit."""
    name = vm.station.FIELD
    with _regular(media / name / (name + ".zip")) as (source, size):
        _require(size < 600 << 20 and file_digest(source, "sha256").hexdigest() == vm.station.FIELD_PIN,
                 "Review QA dependency source")
        with ZipFile(source) as field:
            cache = field.read(name + "/offline/google/ubuntu-arm64.zip")
    _require(sha256(cache).hexdigest() == vm.station.QA_DEPS["arm64"], "Review QA dependency pin")
    with ZipFile(BytesIO(cache)) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(r"wheels/[A-Za-z0-9_.+-]+\.whl", n)]
        _require(len(names) == len(set(names)) == 25, "Review offline wheels")
        for n in sorted(names):
            yield n, archive.read(n)


def qa_files():
    """Authenticate the original account QA sources against the previous install trial's manifest.

    The unused outer delivery and platform ZIPs are represented only by
    catalog digests during this comparison. They are never opened or staged.
    """
    data = {CATALOG: accounts.checked(ROOT / CATALOG, release.SUMS_PIN, 4096)}
    pins = {"arm64.zip": vm.station.FIELD_KITS["arm64"], "deps.zip": vm.station.QA_DEPS["arm64"],
            CATALOG: release.SUMS_PIN}
    for edition in vm.EDITION:
        name = f"Autograde-Server-{grader.VERSION}-{edition}-{grader.TARGET}.zip"
        pins[f"media/Autograde-Server-{grader.VERSION}/{name}"] = release.DELIVERIES[name]
    for path, blob in accounts.qa_sources(55):
        data[path] = blob
        pins[path] = sha256(blob).hexdigest()
    old = _read(HERE.parent / "accounts_trial", 16384).replace(b"@MODE@", b"install")
    pins["fast_update_trial"] = sha256(old).hexdigest()
    _require(sha256(vm.sums(pins)).hexdigest() == receipts.INPUTS["install"], "Unreviewed account trial")
    return data


def manifest(args, tar=None):
    pins = grader.input_pins(args.kits, args.sha256)
    staged = {}

    def add(name, blob):
        _require(name not in staged, "Duplicate guest input")
        if tar is not None:
            info = tarfile.TarInfo(name)
            info.mode, info.size = 0o600, len(blob)
            tar.addfile(info, BytesIO(blob))
        staged[name] = sha256(blob).hexdigest()

    for ed in vm.EDITION:
        name = grader.kit(ed)
        key = "media55/" + name
        add(key, accounts.checked(args.kits / name, pins[key], 200 << 20))
    for path, data in qa_files().items():
        add(path, data)
    for path, data in wheels(args.media):
        add(path, data)
    add("fast_update_trial", trial_bytes())
    listing = vm.sums(staged)
    add("SHA256SUMS", listing)
    return listing


def collect(home, listing, pin):
    vm.x86_host.private(home)
    _require(_read(home / "staged.sha256", 16384) == listing, "Staged files changed")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(re.fullmatch(r"Python 3\.12\.\d+", s) for s in lines)
             and lines.count("VZ OK") == lines.count("STOP") == 1 and lines[-1] == "STOP"
             and not any(s.startswith("HALT") for s in lines)
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Guest platform, remaining containers or shutdown")
    disk = _read(home / "report.raw", vm.DISK_SIZE)
    _require(len(disk) == vm.DISK_SIZE and re.fullmatch(rb"[0-9]{10}", disk[:10]), "Result disk")
    pins = base._sums(listing)
    events = [name + ": OK" for name in pins] + ["CLASSROOM55 OFFLINE linux/arm64 EMPTY"]
    events.extend("CLASSROOM55 " + " ".join(row) for row in grader.PLAN)
    previous, result = 10, {}

    def part(name, position, expected):
        nonlocal previous
        raw = disk[position:position + vm.PAYLOAD_LIMIT].rstrip(b"\0")
        _require(not any(disk[previous:position]) and 0 < len(raw) < vm.PAYLOAD_LIMIT, "Receipt slot")
        previous = position + len(raw)
        base._exact(json.loads(raw, object_pairs_hook=_unique), expected, name)
        events.append(sha256(raw).hexdigest() + "  " + name)
        result[name] = raw

    part("grader.json", vm.SLOT, dict(steps=grader.PLAN, initial_images=0, runner_image=grader.RUNNER,
                                     image_set_unchanged=True, final_containers=0, staging_removed=True,
                                     image_id=lambda v: type(v) is str and re.fullmatch("sha256:[0-9a-f]{64}", v)))
    events.append("v26.15.1")
    for offset, ed in enumerate(vm.EDITION, 1):
        events.append("START " + ed)
        part(ed + ".json", offset << 20, receipts.expected(ed, "install"))
        events.append("CLEAN " + ed)
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require(not any(disk[previous:]) and events == [
        s for s in lines if s in events or s.startswith(("CLASSROOM55 ", "START ", "CLEAN ", "[VM] trial result "))
        or s.endswith((": OK", "  grader.json", "  standard.json", "  google.json"))
    ], "Guest staging, grader, server or final cleanup")
    summary = dict(ok=True, mode="classroom-install", release=grader.VERSION, target=grader.TARGET, synthetic=True,
                   virtual_machine=True, browser_tested=False, production_approved=False, clean_vm_stop=True,
                   external_google_account_tested=False, checksums_sha256=pin, inputs_sha256=sha256(listing).hexdigest(),
                   kits={ed: pins["media55/" + grader.kit(ed)] for ed in vm.EDITION},
                   guest_log_sha256=sha256(log).hexdigest(), grader_sha256=vm.station.GRADERS["arm64"],
                   receipts={name: sha256(raw).hexdigest() for name, raw in result.items()})
    result["verified.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    return result


def execute(args):
    home = args.output
    if args.verify:
        listing = manifest(args)
    else:
        vm.x86_host.private(args.work)
        _require(home.parent.resolve(strict=True) == home.parent
                 and not any(home.is_relative_to(p) for p in (args.work, args.kits, args.media)),
                 "Use a fresh report directory outside inputs")
        with _regular(args.work / "path") as (lock, _):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            home.mkdir(mode=0o700)
            with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as tar:
                listing = manifest(args, tar)
            with (home / "staged.sha256").open("xb") as stream:
                stream.write(listing)
            print("Booting offline Classroom pair", flush=True)
            vm.boot_arm(args.work, home)
    for name, raw in collect(home, listing, args.sha256).items():
        if args.verify:
            _require(_read(home / name, vm.PAYLOAD_LIMIT) == raw, "Changed " + name)
        else:
            with (home / name).open("xb") as stream:
                stream.write(raw)
    if not args.verify:
        for name in ("input.tar", *vm.ASSETS):
            (home / name).unlink()
    print("Verified both ARM64 Classroom installs, restore, resubmission and shutdown")


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--kits", type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True, help="Independent SHA-256 of the Classroom SHA256SUMS")
    parser.add_argument("--media", type=_cli_path, required=True, help="Parent directory of the .46 QA Field archive")
    parser.add_argument("--work", type=_cli_path, help="Prepared ARM64 VM base")
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as an unprivileged user")
    if not args.verify and (not args.work or sys.platform != "darwin" or platform.machine() != "arm64"):
        parser.error("Provide --work on Apple Silicon")
    execute(args)


if __name__ == "__main__":
    os.umask(0o077)
    main()
