"""Exercise the issued .62 station tool on a clean, offline Ubuntu ARM64 VM.

The only guest inputs are one station pyz, both .62 classroom ZIPs, a bash
driver and their checksums. The host rebuilds the inputs on --verify.
"""
from argparse import ArgumentParser
from base64 import b64decode
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT), str(HERE.parent)]

import first_class as arm
import fresh_arm64 as fresh
import ide_rehearsal as plan
from practice import run
from scripts import station62 as field
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

TARGET = "ubuntu-arm64"
TOOL = "Autograde-Station-R10.49.62-ubuntu-arm64.pyz"
TOOL_PIN = "820656c07a72f8ccf15beee07c43fa3c6361298a81d1a20867899439f73efea2"
DRIVER = "9dda2bcb12261e9e553d08b917c28dba4a91c3961753d8fa26ca42dfa1246810"
LOAD = {"standard": 20, "google": 40}
REPORT_LIMIT = 1 << 20


def inputs(media, spec, program):
    _require(spec["release"] == "R10.49.62" and spec["cpu"] == "arm64" and spec["file"] == TOOL,
             "Use the .62 ARM64 station")
    yield TOOL, program
    for edition in LOAD:
        row = fresh.package(edition)
        server = spec["servers"][row["name"]]
        archive = BytesIO()
        fresh.build.common.serialize(fresh.build.assemble(media, TARGET, edition), archive)
        data = archive.getvalue()
        _require(server["edition"] == edition and len(data) == row["size"] == server["size"]
                 and sha256(data).hexdigest() == row["sha256"] == server["sha256"], "Wrong classroom ZIP")
        yield row["name"], data
    yield "fast_update_trial", arm.checked(HERE / "station62.sh", DRIVER, 8192)


def stage(media, checker, home=None):
    from scripts import build_station62 as build

    spec, raw, _ = build.kit(media, "arm64")
    _require(sha256(raw).hexdigest() == TOOL_PIN and raw == _read(checker / TOOL, 24 << 20),
             "Use the reviewed station tool")

    def feed(package=None):
        def add(name, blob):
            if package:
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(blob), 0o600
                package.addfile(entry, BytesIO(blob))

        pins = {}
        for name, blob in inputs(media, spec, raw):
            pins[name] = sha256(blob).hexdigest()
            add(name, blob)
        sums = run.sums(pins)
        add("SHA256SUMS", sums)
        return sums

    if home:
        home.mkdir(mode=0o700)
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as package:
            listing = feed(package)
        receive._write(home / "staged.sha256", listing)
    else:
        listing = feed()
    return spec, TOOL_PIN, listing


def collect(home, spec, pin, sums):
    run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == sums, "VM inputs changed")
    raw = _read(home / "report.raw", run.DISK_SIZE)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    _require(len(raw) == run.DISK_SIZE and raw[:10].isdigit() and lines[-2:] == ["VZ OK", "STOP"]
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith("Python 3.12.") for s in lines)
             and "v26.15.1" in lines and "linux/arm64" in lines and "HALT" not in lines,
             "Check offline Ubuntu runtime and clean shutdown")
    events = [line[66:] + ": OK" for line in sums.decode().splitlines()] + ["OFFLINE arm64"]
    responses = []
    offset, end = 1, 10

    def take(name):
        nonlocal offset, end
        pos = offset * run.SLOT
        blob = raw[pos:pos + run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:pos]) and 0 < len(blob) < run.SLOT, "Report slot " + name)
        offset += 1
        end = pos + len(blob)
        events.append(f"{sha256(blob).hexdigest()}  {name}")
        return blob

    def outcome(edition, test, code, passed=True):
        status = take(f"{edition}-{test}.json")
        data = json.loads(status, object_pairs_hook=_unique)
        marker = events[-1]
        _require(lines.count(marker) == 1 and lines.index(marker) > 0
                 and lines[lines.index(marker) - 1].encode() + b"\n" == status, "Inconsistent terminal result")
        responses.append(lines[lines.index(marker) - 1])
        expected = dict(ok=passed, code=code, edition=edition if passed else None,
                        cpu="arm64", release=spec["release"], message=field.HINTS[code],
                        physical_hardware_verified=False, signed=False, production_approved=False,
                        external_google_account_tested=False)
        fresh.gate.base._exact(data, expected, test)

    reports = {}
    for edition in LOAD:
        events.append(f"START {edition}")
        outcome(edition, "verified", "verified")
        outcome(edition, "check", "needs_grader" if edition == "standard" else "ready", edition == "google")
        events.append(f"PREFLIGHT {edition}")
        outcome(edition, "passed", "passed")
        row = take(f"{edition}/receipt.json")
        data = field.receipt(row, spec, edition)
        expected = fresh.expected(edition)
        del expected["classroom"]["grader_checks"]  # Proven separately via the station preflight statuses.
        fresh.gate.base._exact(data, expected, edition)
        outputs = field.outputs(data, spec, pin)
        _require(outputs["receipt.json"] == row, "Canonical receipt")
        for name in ("verified.json", "RESULT.html", "summary.json"):
            _require(take(f"{edition}/{name}") == outputs[name], "Mismatched " + edition + " report " + name)
        reports[edition] = outputs
        outcome(edition, "recheck", "rechecked")
        outcome(edition, "reuse", "output", False)
        outcome(edition, "altered", "receipt", False)
        events.append(f"CLEAN {edition}")
    for edition, students in LOAD.items():
        events.append(f"CAPACITY {edition} {students}")
        outcome(edition, "capacity", "capacity_passed")
        outcome(edition, "load-check", "rechecked")
        folder = f"{edition}-load"
        zipped = b64decode(take(f"{folder}.json.gz.b64"), validate=True)
        with GzipFile(fileobj=BytesIO(zipped)) as stream:
            row = stream.read(REPORT_LIMIT + 1)
        _require(0 < len(row) <= REPORT_LIMIT, "Load report size")
        events.append(f"{sha256(row).hexdigest()}  {folder}/receipt.json")
        wave = field.receipt(row, spec, edition, students=students)
        _require(wave["target"] == TARGET and wave["edition"] == edition and wave["release"] == spec["release"]
                 and wave["server_sha256"] == fresh.package(edition)["sha256"]
                 and wave["restore"]["verified_latest"] == wave["metrics"]["previous_verified"] == students
                 and wave["metrics"]["submissions"] == wave["metrics"]["portal_results"] == 2 * students,
                 "Wrong classroom or counts in " + folder)
        outputs = field.outputs(wave, spec, pin)
        _require(outputs["receipt.json"] == row, "Canonical capacity receipt")
        for name in ("RESULT.html", "summary.json"):
            _require(take(f"{folder}/{name}") == outputs[name], "Mismatched load report " + name)
        events.extend([f"{sha256(outputs['verified.json']).hexdigest()}  {folder}/verified.json", f"CLEAN {folder}"])
        reports[folder] = outputs
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require("FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Confirm no containers remained at shutdown")
    _require(responses == [s for s in lines if s.lstrip().startswith("{")], "Unmatched station status")
    _require(offset == 31 and not any(raw[end:]) and events == [s for s in lines if s in events
             or s.startswith(("OFFLINE ", "START ", "PREFLIGHT ", "CAPACITY ", "CLEAN ", "[VM] trial result "))
             or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")], "Unexpected VM events")
    return reports


def verify(home, spec, pin, listing, *, publish=False):
    reports = collect(home, spec, pin, listing)
    for folder, outputs in reports.items():
        report = home / folder
        if publish:
            report.mkdir(mode=0o700)
            for name, content in outputs.items():
                receive._write(report / name, content)
        _require(field.recheck(report, spec, pin) == folder.removesuffix("-load"), "Recheck packaged report")
        for name, blob in outputs.items():
            _require(_read(report / name, REPORT_LIMIT) == blob, "Stored receipt changed")
    return dict(release=spec["release"], program_sha256=pin, inputs_sha256=sha256(listing).hexdigest(),
                target=TARGET, virtual_machine=True, synthetic=True, physical_hardware_verified=False,
                external_google_account_tested=False, production_approved=False, passed=True,
                guest_log_sha256=sha256(_read(home / "guest.log", 256 << 10)).hexdigest(),
                report_disk_sha256=sha256(_read(home / "report.raw", run.DISK_SIZE)).hexdigest(),
                receipts={k: sha256(v["receipt.json"]).hexdigest() for k, v in reports.items()})


def recheck(home, media, checker):
    run.x86_host.private(home)
    _require(not any(os.path.lexists(home / name) for name in (*run.ASSETS, "input.tar")), "Incomplete cleanup")
    return verify(home, *stage(media, checker))


def run_guest(home, media, checker, base):
    run.x86_host.private(base)
    original = stage(media, checker, home)
    fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        staged = {"input.tar": arm._image_identity(fd, "input.tar")}

        def remember():
            staged.update({name: arm._image_identity(fd, name) for name in run.ASSETS})

        print(f"Starting offline Ubuntu station. See {home / 'guest.log'}", flush=True)
        run.boot_arm(base, home, on_staged=remember)
        result = verify(home, *original, publish=True)
        _require(stage(media, checker) == original and verify(home, *original) == result, "Trial inputs changed")
        size = sum(identity[2] for identity in staged.values())
        arm._release_clone(home, fd, staged)
        return result, size
    finally:
        os.close(fd)


def fresh_guest(home, media, checker, node):
    """Never adopt an existing base for deletion. Only clear the new trial's private files."""
    _require(node.is_file() and node.resolve(strict=True) == node, "Use the pinned Linux Node archive")
    initial = stage(media, checker)
    guest = home / "guest"
    with qa_run.attempt(home, media) as (scratch, report):
        base = scratch / "base"
        plan._command("practice/prepare.py", "arm64", base, "--node", node)
        original = plan.inventory(scratch)
        result, size = run_guest(guest, media, checker, base)
        _require(stage(media, checker) == initial and recheck(guest, media, checker) == result
                 and plan.inventory(scratch) == original, "Preserving the VM for diagnosis")
        report.update(result, clone_and_input_bytes=size, base_bytes=original[1],
                      temporary_file_bytes=original[1] + size)
    return result


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--checker", type=_cli_path, required=True)
    trial = parser.add_mutually_exclusive_group(required=True)
    trial.add_argument("--node", type=_cli_path, help="Build and discard a private base after verified success")
    trial.add_argument("--base", type=_cli_path)
    trial.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    home = args.home
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    _require(home.parent.resolve(strict=True) == home.parent and args.media.resolve(strict=True) == args.media
             and args.checker.resolve(strict=True) == args.checker and not home.is_relative_to(args.media)
             and not home.is_relative_to(args.checker), "Use private physical directories outside delivery media")
    if args.verify:
        result = recheck(home, args.media, args.checker)
    else:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Use Apple Silicon")
        if args.node:
            result = fresh_guest(home, args.media, args.checker, args.node)
        else:
            _require(not home.is_relative_to(args.base), "Keep the original VM idle and intact")
            result, size = run_guest(home, args.media, args.checker, args.base)
            result.update(clone_and_input_bytes=size)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
