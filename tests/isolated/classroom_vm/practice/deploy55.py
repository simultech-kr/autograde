"""Prove offline grader registration and reuse in a disposable ARM64 guest.

Only check.py runs from each Classroom kit. This is neither a classroom
submission trial nor permission to deploy the server. Use --verify to compare
the retained evidence locally without booting a VM or inspecting host Docker.
"""
from argparse import ArgumentParser
import fcntl
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import sys
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
original = sys.path[:]
sys.path[:0] = [str(HERE.parent), str(ROOT)]
try:
    from practice import run as vm
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.portal_update import account_release as release
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original

base = vm.station.fit.base
VERSION = "R10.49.55"
TARGET = "ubuntu-arm64"
RUNNER = vm.station.image_for("arm64")
GRADER = "grader/Autograde-Python-Grader-linux-arm64.pyz"
PLAN = [
    ["standard", "--verify-only", "verified"],
    ["standard", "--check", "missing"],
    ["google", "--verify-only", "verified"],
    ["google", "--check", "missing"],
    ["standard", "--install-grader", "installed"],
    ["standard", "--check", "ready"],
    ["standard", "--install-grader", "ready"],
    ["google", "--check", "ready"],
    ["google", "--install-grader", "ready"],
]


def trial_bytes():
    script = _read(HERE / "deploy55.sh", 16384)
    _require(script.count(b"@PLAN@") == script.count(b"@RUNNER@") == 1, "Review guest script")
    return script.replace(b"@PLAN@", repr(PLAN).encode()).replace(b"@RUNNER@", RUNNER.encode())


def kit(edition, target=TARGET):
    return f"Autograde-Classroom-{VERSION}-{edition}-{target}.zip"


def check_kit(source, edition):
    compact = f"Autograde-Compact-{edition}-{TARGET}.zip"
    names = {"START.html", "check.py", "SHA256SUMS", "classroom/START.html", GRADER,
             "seats/START.html", "seats/SHA256SUMS", f"seats/Autograde-Seats-{VERSION}.pyz"}
    names.update("server/" + n for n in (compact, "Autograde-Setup.pyz", "Autograde-Operate.pyz",
                 "START.html", "OPERATE.html", "OPERATE.md", "NOTICES.txt", "README.md", "review.json", "SHA256SUMS"))
    inventory = {}
    with ZipFile(source) as archive:
        _require(archive.namelist() == sorted(names) and not archive.comment, "Unexpected kit contents")
        for item in archive.infolist():
            name = item.filename
            limit = 160 if name == "server/" + compact else 64 if name == GRADER else 8
            _require(item.orig_filename == name and not item.flag_bits & 1
                     and item.external_attr == 0o100600 << 16 and item.compress_type == ZIP_STORED
                     and item.compress_size == item.file_size and 0 < item.file_size <= limit << 20, "Kit member")
            with archive.open(item) as stream:
                inventory[name] = [item.file_size, file_digest(stream, "sha256").hexdigest()]
        for prefix in ("", "server/", "seats/"):
            lines = {k.removeprefix(prefix): v[1] for k, v in inventory.items()
                     if k.startswith(prefix) and k != prefix + "SHA256SUMS"}
            _require(archive.read(prefix + "SHA256SUMS") == vm.sums(lines), "Inner checksums")
    approved = {GRADER: vm.station.GRADERS["arm64"], "server/Autograde-Setup.pyz": release.SETUP_PIN,
                "server/Autograde-Operate.pyz": release.OPERATIONS_PIN, "server/" + compact: base._compact(release)[compact]}
    _require(all(inventory[name][1] == pin for name, pin in approved.items()), "Unexpected server or grader")
    _, command = inventory.pop("check.py")
    del inventory["SHA256SUMS"]
    spec = dict(target=TARGET, edition=edition, release=VERSION, grader=GRADER, runner_image=RUNNER, files=inventory)
    template = _read(ROOT / "scripts/classroom55/check.py", 64 << 10)
    expected = template.replace(b"SPEC = None", b"SPEC = " + repr(spec).encode())
    _require(template.count(b"SPEC = None") == 1 and sha256(expected).hexdigest() == command, "Unexpected check.py")


def input_pins(kits, pin):
    _require(release.VERSION == VERSION and base._digest(pin), "Independent kit index pin required")
    index = base._sums(_read(kits / "SHA256SUMS", 4096), pin)
    names = {kit(ed, target) for ed in vm.EDITION for target in (TARGET, "ubuntu-amd64", "macos-arm64")}
    names.update({"START.html", "manifest.json", f"Autograde-Intake-{VERSION}.zip",
                  f"Autograde-Portal-Update-{VERSION}.zip"})
    _require(index.keys() == names and len(set(index.values())) == len(names), "Unexpected classroom catalog")
    pins = {}
    for ed in vm.EDITION:
        name = kit(ed)
        with _regular(kits / name) as (source, size):
            _require(0 < size <= 200 << 20 and file_digest(source, "sha256").hexdigest() == index[name],
                     "Kit fingerprint")
            source.seek(0)
            check_kit(source, ed)
        pins["media55/" + name] = index[name]
    pins["fast_update_trial"] = sha256(trial_bytes()).hexdigest()
    return pins


def collect(home, pins, pin):
    vm.x86_host.private(home)
    staged = _read(home / "staged.sha256", 4096)
    _require(list(pins) == ["media55/" + kit(ed) for ed in vm.EDITION] + ["fast_update_trial"]
             and pins["fast_update_trial"] == sha256(trial_bytes()).hexdigest() and staged == vm.sums(pins),
             "Review staged inputs")
    disk = _read(home / "report.raw", vm.DISK_SIZE)
    raw = disk[vm.SLOT:vm.SLOT + vm.PAYLOAD_LIMIT].rstrip(b"\0")
    _require(len(disk) == vm.DISK_SIZE and re.fullmatch(rb"[0-9]{10}", disk[:10])
             and not any(disk[10:vm.SLOT]) and 0 < len(raw) < vm.PAYLOAD_LIMIT
             and not any(disk[vm.SLOT + len(raw):]), "Check result disk")
    report = json.loads(raw, object_pairs_hook=_unique)
    base._exact(report, dict(steps=PLAN, initial_images=0, runner_image=RUNNER, image_set_unchanged=True,
                             image_id=lambda v: type(v) is str and re.fullmatch("sha256:[0-9a-f]{64}", v),
                             final_containers=0, staging_removed=True), "Grader evidence")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(re.fullmatch(r"Python 3\.12\.\d+", s) for s in lines), "Check guest platform")
    digest = sha256(raw).hexdigest()
    expected = [name + ": OK" for name in pins] + ["CLASSROOM55 OFFLINE linux/arm64 EMPTY"]
    expected.extend("CLASSROOM55 " + " ".join(row) for row in PLAN)
    expected.extend([digest + "  grader.json", "FINISHED", "[VM] trial result 0", "[VM] complete",
                     "[VM] stopping engine"])
    observed = [s for s in lines if s in expected or s.startswith(("CLASSROOM55 ", "[VM] trial result "))
                or s.endswith((": OK", "  grader.json"))]
    _require(observed == expected and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine"
             in "\n".join(lines), "Check registration, reuse and final engine state")
    _require(lines.count("VZ OK") == lines.count("STOP") == 1 and lines[-1] == "STOP"
             and not any(s.startswith("HALT") for s in lines), "Missing VZ shutdown")
    return dict(release=VERSION, target=TARGET, synthetic=True, virtual_machine=True, native_hardware=False,
                tcg=False, production_approved=False, services_started=False, student_submission_tested=False,
                external_google_account_tested=False, offline_grader_passed=True, clean_vm_stop=True,
                checksums_sha256=pin, staged_sha256=sha256(staged).hexdigest(), guest_log_sha256=sha256(log).hexdigest(),
                inputs=pins, grader_sha256=vm.station.GRADERS["arm64"], report_sha256=digest, report=report)


def execute(args):
    pins = input_pins(args.kits, args.sha256)
    home = args.output
    if not args.verify:
        vm.x86_host.private(args.work)
        with _regular(args.work / "path") as (lock, _):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            vm.stage(home, args.kits, pins, trial_bytes())
            vm.boot_arm(args.work, home)
    result = collect(home, pins, args.sha256)
    output = home / "verified.json"
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    if args.verify:
        _require(_read(output, 64 << 10) == raw, "Different verification result")
    else:
        with output.open("xb") as stream:
            stream.write(raw)
        for name in ("input.tar", *vm.ASSETS):
            (home / name).unlink()
    print("Verified", VERSION, TARGET, "offline grader registration, standard and Google reuse, VM shutdown")


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--kits", type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True, help="Independent SHA-256 of the kit SHA256SUMS")
    parser.add_argument("--work", type=_cli_path, help="Private prepared ARM64 VM base")
    parser.add_argument("--output", type=_cli_path, required=True, help="Fresh run directory or evidence for --verify")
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
