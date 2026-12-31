"""Rehearse moving the current Python institution server with no guest network."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_boot_service as boot
from scripts.qa_files import _cli_path, _read, _require
from scripts.institution_receiving.receive import _write
from scripts.maintenance import qa_run

ERROR = "Check the two independent Ubuntu transfer trials"
LIMIT = 32 << 20
OFFSET = 1 << 20


def template():
    files = boot.template(True)
    # Both root disks must be generalized before systemd first sees them.
    marker = b"truncate -s 14G root.img"
    _require(files["assemble"].count(marker) == 1, ERROR)
    files["assemble"] = files["assemble"].replace(
        marker, b"rm -f root/var/lib/dbus/machine-id root/etc/machine-id\n: >root/etc/machine-id\n" + marker)
    return files


def prepare(base, node):
    boot.vm.base.precheck(base.parent)
    _require(node.resolve(strict=True) == node and base.parent.resolve(strict=True) == base.parent, ERROR)
    base.mkdir(mode=0o700)
    blank = boot.vm.boot_inputs(base, template(), node)
    _write(base / "path", str(blank).encode())
    return blank


def inspect_blank(base):
    blank = Path(_read(base / "path", 4096).decode())
    _require(blank.resolve(strict=True) == blank and blank.parent == base
             and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", blank.name)
             and set(p.name for p in blank.iterdir()) == set(boot.vm.base.run.ASSETS)
             and all(_read(base / "classroom_vm" / k, len(v)) == v for k, v in template().items()), ERROR)
    stamps = {}
    for path in (blank, *blank.iterdir()):
        meta = path.lstat()
        _require(path.resolve(strict=True) == path and meta.st_uid == os.getuid()
                 and (path == blank or path.is_file() and meta.st_nlink == 1), ERROR)
        stamps[path] = meta.st_ino, meta.st_size, meta.st_mtime_ns
    return blank, stamps


def provision(program):
    """Prepare only the new host with --for-restore, without an administrator."""
    old = b'run(*command, action, *options)'
    _require(program.count(old) == 1 and program.count(b'    admin = ') == 1, ERROR)
    program = program.replace(old, b'run(*command, action, *options, *(["--for-restore"] if action == "install" else []))')
    before, after = program.split(b"    admin = ")
    program = before + b'''    assert result["restore_pending"] and record["status"] == "restore-pending"
    assert not any((ROOT / "data").iterdir()) and control("status")["restore_pending"]
    assert not control("status")''' + after.split(b'    assert not control("status")')[1]
    compile(program, "boot_candidate.py", "exec")
    return program


def hashes(mapping):
    return {k: sha256(v).hexdigest() for k, v in mapping.items()}


def controller(payload, prior):
    pins = hashes(payload)
    if prior:
        pins["transfer.tar.gz"] = prior["transfer"]
        prior = {k: prior[k] for k in ("archive", "proof")}
    original = _read(HERE / "boot_service_guest.py", 32768)
    _require(original.count(b"def second():") == 1 and original.count(b"PINS = None") == 1, ERROR)
    program = original.split(b"def second():")[0]
    # Use the same controller digest in the trial and in the archive replay.
    program = program.replace(b"PINS = None", b"PINS = " + repr(dict(sorted(pins.items()))).encode())
    program += b"PRIOR = " + repr(prior).encode() + b"\n" + _read(HERE / "move_guest.py", 32768)
    compile(program, "controller.py", "exec")
    return {"controller.py": program, **payload}


def materials(media):
    from scripts.build_transfer_check import tool, releases
    releases(media)
    common = boot.inputs(media, True)
    del common["controller.py"]
    common["Autograde-Transfer.pyz"] = tool()
    return common


def receiving(common, prior):
    return controller({**common, "boot_candidate.py": provision(common["boot_candidate.py"])}, prior)


EVENTS = [
    ["installing", "installed", "guarded", "first-ready", "graded-60", "stopped", "blocked-service",
     "blocked-archive", "checked-source", "sealed"],
    ["pending", "blocked-report", "blocked-clock", "blocked-copy", "checked-target", "restored", "checked-restored", "ready",
     "graded-100", "stopped", "backed-up"],
]


def decode(evidence, step):
    _require(set(evidence) == {"serial", "raw"}, ERROR)
    lines, raw = evidence["serial"].splitlines(), evidence["raw"].encode()
    _require(0 < len(raw) < 8192 and lines[-1] == "STOP" and lines.count("VZ OK") == 1, ERROR)
    marks = [s.removeprefix("[boot] ") for s in lines if s.startswith("[boot] ")]
    _require(marks == EVENTS[step] + ["proof-" + sha256(raw).hexdigest()], ERROR)
    result = json.loads(raw)
    expected = {"machine", "cert", "boot", "transfer"}
    if step == 0:
        expected |= {"archive", "proof"}
        _require(type(result["length"]) is int and 0 < result["length"] < LIMIT - OFFSET, ERROR)
    else:
        _require(result["checked_receipts"] == 2, ERROR)
    _require(set(result) == expected | {"score", "docker", "systemd", "checked_receipts" if step else "length"}
             and all(re.fullmatch("[0-9a-f]{64}", result[k]) for k in expected)
             and result["score"] == (100 if step else 60) and result["systemd"] == 255
             and re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", result["docker"])
             and json.dumps(result, sort_keys=True, separators=(",", ":")).encode() == raw, ERROR)
    return result


def observe(blank, scratch, payload, step):
    work = scratch / ("source", "replacement")[step]
    work.mkdir(mode=0o700)
    for name in boot.vm.base.run.ASSETS:
        subprocess.run(["/bin/cp", "-c", blank / name, work / name], check=True)
    boot.package(payload, work)
    with (work / "report.raw").open("r+b") as out:
        out.truncate(LIMIT)
    print("Starting", work.name, flush=True)
    log = work / "serial.log"
    with log.open("xb") as output:
        subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                       timeout=2100, check=True)
    disk = _read(work / "report.raw", LIMIT)
    evidence = dict(serial=_read(log, 16 << 10).decode(), raw=disk[8192:16384].rstrip(b"\0").decode())
    row = decode(evidence, step)
    transfer = disk[OFFSET:OFFSET + row.get("length", 0)]
    marker = b"Autograde VM boot trial\n" + hashes(payload)["controller.py"].encode() + b"\n"
    _require(disk == marker.ljust(8192, b"\0") + evidence["raw"].encode().ljust(OFFSET - 8192, b"\0")
             + transfer.ljust(LIMIT - OFFSET, b"\0") and (step or sha256(transfer).hexdigest() == row["transfer"]), ERROR)
    return evidence, row, transfer


def verify(common, evidence):
    _require(type(evidence) is list and len(evidence) == 2, ERROR)
    a, b = [decode(item, i) for i, item in enumerate(evidence)]
    _require(all(a[k] != b[k] for k in ("boot", "cert", "machine"))
             and a["transfer"] == b["transfer"] and a["docker"] == b["docker"], ERROR)
    return dict(passed=True, synthetic=True, production_approved=False, physical_server_verified=False,
                actual_google_signin=False, edition="standard", release="6e6e9655ee88", guests=2, interfaces=["lo"],
                system="Ubuntu 24.04 ARM64", docker=a["docker"], cold_transfer=True, distinct_machines=True,
                distinct_certificates=True, previous_score=60, resubmission=100, replacement_backup_receipts=2,
                observations=EVENTS, os_builder=hashes(template()), source=hashes(controller(common, None)),
                target=hashes(receiving(common, a)), evidence_sha256=sha256(encode(evidence)).hexdigest())


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def replay(home, media):
    expected = verify(materials(media), json.loads(_read(home / "evidence.json", 65536)))
    row = json.loads(_read(home / "verified.json", 65536))
    sizes = row["temporary_file_bytes"]
    _require(type(sizes) is int and sizes > 28 << 30 and row == dict(expected, temporary_file_bytes=sizes)
             and json.loads(_read(home / "summary.json", 65536)) == dict(row, scratch_removed=True), ERROR)
    return row


def run(base, home, media):
    boot.vm.base.precheck(home.parent)
    common = materials(media)
    blank, before = inspect_blank(base)
    with qa_run.attempt(home, media, preserve_busy=True) as (scratch, record):
        first, prior, data = observe(blank, scratch, controller(common, None), 0)
        payload = receiving(common, prior)
        payload["transfer.tar.gz"] = data
        second, _, _ = observe(blank, scratch, payload, 1)
        evidence = [first, second]
        _require(materials(media) == common and inspect_blank(base)[1] == before, ERROR)
        _write(home / "evidence.json", encode(evidence))
        record.update(verify(common, json.loads(_read(home / "evidence.json", 65536))))
        record.update(temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()))
    replay(home, media)
    _require(inspect_blank(base)[1] == before, ERROR)
    return boot.installer.field.release_disks(base, before)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify", type=_cli_path)
    group.add_argument("--node", type=_cli_path)
    parser.add_argument("--output", type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or bool(args.verify) == bool(args.output):
        parser.error("Use --verify RECORD or --node NODE --output NEW_DIRECTORY")
    if args.node:
        home = args.output
        _require(not os.path.lexists(home), ERROR)
        with qa_run.attempt(home.with_name(home.name + "-prepare"), args.media, preserve_busy=True) as (temp, report):
            prepare(temp / "base", args.node)
            size = run(temp / "base", home, args.media)
            report.update(passed=True, production_approved=False, blank_disks_removed=True, temporary_file_bytes=size,
                          receipt_sha256=sha256(_read(home / "summary.json", 65536)).hexdigest())
    else:
        replay(args.verify, args.media)
    print("Verified two independent guests, 60 to 100, 2 receipts. No production approval.")


if __name__ == "__main__":
    main()
