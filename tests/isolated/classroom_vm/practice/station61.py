"""Stage exactly one R10.49.61 checker and the two original Ubuntu server ZIPs."""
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
from practice import run
from scripts import build_station61 as build, station61 as field
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require
import first_class as arm


def stage(media, folder, home):
    spec, raw, _ = build.kit(media, "arm64")
    _require(raw == _read(folder / spec["file"], 110 << 20), "Use the reviewed checker")
    files = {spec["file"]: raw}
    for name, meta in spec["servers"].items():
        files[name] = build.accounts.checked(media / build.SERVER / name, meta["sha256"], 160 << 20)
    files["fast_update_trial"] = _read(HERE / "station61.sh", 8192)
    sums = run.sums({name: sha256(data).hexdigest() for name, data in files.items()})
    if home:
        home.mkdir(mode=0o700)
        with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as package:
            for name, blob in (files | {"SHA256SUMS": sums}).items():
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(blob), 0o600
                package.addfile(entry, BytesIO(blob))
        with (home / "staged.sha256").open("xb") as out:
            out.write(sums)
    return spec, sha256(raw).hexdigest(), sums


def check(home, spec, pin, sums):
    run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == sums, "VM inputs changed")
    raw = _read(home / "report.raw", run.DISK_SIZE)
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(len(raw) == run.DISK_SIZE and raw[:10].isdigit() and lines[-2:] == ["VZ OK", "STOP"]
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and "v26.15.1" in lines and "linux/arm64" in lines, "Check guest runtime and clean shutdown")
    events = [line[66:] + ": OK" for line in sums.decode().splitlines()] + ["OFFLINE arm64"]
    offset, end = 1, 10

    def take(name):
        nonlocal offset, end
        pos = offset * run.SLOT
        blob = raw[pos:pos + run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:pos]) and 0 < len(blob) < run.SLOT, "Report slot")
        offset += 1
        end = pos + len(blob)
        events.append(f"{sha256(blob).hexdigest()}  {name}")
        return blob

    receipts = {}
    for edition in run.EDITION:
        def outcome(test, code, passed):
            status = take(f"{edition}-{test}.json")
            data = json.loads(status, object_pairs_hook=_unique)
            marker = events[-1]
            _require(lines.count(marker) == 1 and lines.index(marker) > 0
                     and lines[lines.index(marker) - 1].encode() + b"\n" == status, "Inconsistent terminal result")
            expected = dict(ok=passed, code=code, edition=edition if passed else None,
                            cpu="arm64", release=build.VERSION, message=field.HINTS[code],
                            physical_hardware_verified=False, signed=False, production_approved=False,
                            external_google_account_tested=False)
            build.gate.base._exact(data, expected, test)

        events.append(f"START {edition}")
        outcome("verified", "verified", True)
        outcome("check", "needs_grader" if edition == "standard" else "ready", edition == "google")
        events.append(f"PREFLIGHT {edition}")
        outcome("passed", "passed", True)
        row = take(f"{edition}/receipt.json")
        data = field.receipt(row, spec, edition)
        build.gate.base._exact(data, build.gate.expected(edition, "final", 61), edition)
        outputs = field.outputs(data, spec, pin)
        _require(outputs["receipt.json"] == row, "Canonical receipt")
        for name in ("verified.json", "RESULT.html", "summary.json"):
            _require(take(f"{edition}/{name}") == outputs[name], "Mismatched report " + name)
        receipts[edition] = outputs
        outcome("recheck", "rechecked", True)
        outcome("reuse", "output", False)
        outcome("altered", "receipt", False)
        students = 20 if edition == "standard" else 40
        events.append(f"CAPACITY {edition} {students}")
        outcome("capacity", "capacity_passed", True)
        outcome("load-check", "rechecked", True)
        folder = f"{edition}-load"
        zipped = b64decode(take(f"{folder}.json.gz.b64"), validate=True)
        with GzipFile(fileobj=BytesIO(zipped)) as stream:
            raw_row = stream.read(field.REPORT_LIMIT + 1)
        _require(0 < len(raw_row) <= field.REPORT_LIMIT, "Load report size")
        events.append(f"{sha256(raw_row).hexdigest()}  {folder}/receipt.json")
        wave = field.receipt(raw_row, spec, edition, students=students)
        if students == 40:
            build.gate.validate_capacity(wave, edition, "capacity40", 61)
        outputs = field.outputs(wave, spec, pin)
        _require(outputs["receipt.json"] == raw_row, "Canonical capacity receipt")
        for name in ("RESULT.html", "summary.json"):
            _require(take(f"{folder}/{name}") == outputs[name], "Mismatched load report")
        events.append(f"{sha256(outputs['verified.json']).hexdigest()}  {folder}/verified.json")
        receipts[folder] = outputs
        events.append(f"CLEAN {edition}")
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    _require("FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Confirm no containers remained at shutdown")
    _require(not any(raw[end:]) and events == [s for s in lines if s in events
             or s.startswith(("OFFLINE ", "START ", "PREFLIGHT ", "CAPACITY ", "CLEAN ", "[VM] trial result "))
             or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")], "Unexpected VM events")
    return receipts


def verify(home, spec, pin, sums, publish):
    for name, outputs in check(home, spec, pin, sums).items():
        edition = name.removesuffix("-load")
        report = home / name
        if publish:
            report.mkdir(mode=0o700)
            for name, content in outputs.items():
                field.write(report / name, content)
        _require(field.recheck(report, spec, pin) == edition, "Recheck packaged report")
        for name, blob in outputs.items():
            _require(_read(report / name, field.REPORT_LIMIT) == blob, "Stored receipt changed")


def fresh(home, media, checker, node):
    """Own one new base for this run only. An adopted base can never be deleted here."""
    import ide_rehearsal as suite
    from scripts.maintenance import qa_run

    _require(node.is_file() and node.resolve(strict=True) == node, "Use a physical Linux Node archive")
    # Reject incomplete media before provisioning a multi-gigabyte image.
    spec, pin, sums = stage(media, checker, None)
    guest = home / "guest"
    with qa_run.attempt(home, media) as (scratch, report):
        base = scratch / "base"
        suite._command("practice/prepare.py", "arm64", base, "--node", node)
        original = suite.inventory(scratch)
        suite._command("practice/station61.py", guest, "--media", media, "--checker", checker, "--base", base)
        _require(stage(media, checker, None) == (spec, pin, sums), "Changed trial inputs")
        verify(guest, spec, pin, sums, False)
        _require(not any(os.path.lexists(guest / f) for f in (*run.ASSETS, "input.tar"))
                 and suite.inventory(scratch) == original, "Keep the VM for diagnosis")
        report.update(passed=True, production_approved=False, release=spec["release"],
                      program_sha256=pin, inputs_sha256=sha256(sums).hexdigest(), temporary_file_bytes=original[1])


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
             and not home.is_relative_to(args.media) and not home.is_relative_to(args.checker), "Private report path")
    if args.verify:
        verify(home, *stage(args.media, args.checker, None), False)
    elif args.node:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Use Apple Silicon")
        fresh(home, args.media, args.checker, args.node)
    else:
        _require(sys.platform == "darwin" and not home.is_relative_to(args.base), "Use Apple Silicon")
        run.x86_host.private(args.base)
        inputs = stage(args.media, args.checker, home)
        fd = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            staged = {"input.tar": arm._image_identity(fd, "input.tar")}

            def remember():
                staged.update({name: arm._image_identity(fd, name) for name in run.ASSETS})

            run.boot_arm(args.base, home, on_staged=remember)
            verify(home, *inputs, True)
            verify(home, *inputs, False)
            arm._release_clone(home, fd, staged)
        finally:
            os.close(fd)
    print("Both offline Ubuntu field reports verified.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
