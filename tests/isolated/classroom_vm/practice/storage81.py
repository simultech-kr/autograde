"""Private ARM64 storage comparison. Only a newly provisioned, offline guest may run it."""
from argparse import ArgumentParser
from base64 import b64decode
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT), str(HERE.parent)]

from practice import worker_count62 as worker
from practice import worker_count62_review as review
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

vm = worker.vm
run = vm.run
NAMES = ("01-disk", "02-ram", "03-ram", "04-disk")
GUEST = "ab0b7a2590c5bcb50b2042dbe079bbdd9031b14d64ecfd3454776daab122281c"
PIN = {
    "ag-init": "d11dbdb877ce4a3d2f1388da51af05cc49350ac0f48b7ce9bf36facd2e71d48a",
    "assemble": "791a6625110487ba87e03547c00ea7425a728ab5248a17539dc5cae0c6fb6aa1",
    "boot.swift": "a2d0569b814ea59db115b7fd3da31e7eaf3244e9538458cf35a9afadf97f439a",
    "prepare.sh": "2ed8da7909da56efb84f805ce9cab9b397558b655609ffb097eededdbc301f1d",
}
INVALID = "Check the original storage-study guest"
CAP = 1536 << 20


def boot_sources():
    template = {key: vm.arm.checked(HERE.parent / key, pin, 16384) for key, pin in PIN.items()}
    guest = vm.arm.checked(HERE / "storage81_guest.py", GUEST, 32 << 10)
    compile(guest, "storage81_guest.py", "exec")
    # The supplied initial RAM disk and host boot executable are unchanged.
    # Only the new guest disk's init passes through this isolated experiment.
    prefix, tail = template["ag-init"].split(b"dockerd -H ", 1)
    end = tail[tail.index(b"sleep 2; sync"):]
    template["ag-init"] = prefix + b"""chgrp ubuntu /dev/vdb && chmod 660 /dev/vdb
chgrp ubuntu /dev/vdc && chmod 440 /dev/vdc
python3.12 -ISB - <<'STORAGE81'
""" + guest + b"""
STORAGE81
echo "[VM] trial result $?"
""" + end
    template["assemble"] = template["assemble"].replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img")
    template["ag-trial"] = run.GUEST.encode()
    return template


def precheck(path):
    _require(sys.platform == "darwin" and os.uname().machine == "arm64" and os.getuid() != 0,
             "Use an ordinary account on Apple Silicon")
    def read(*args):
        return subprocess.check_output(args, text=True, timeout=10)
    ram = int(read("/usr/sbin/sysctl", "-n", "hw.memsize"))
    pressure = read("/usr/bin/memory_pressure", "-Q")
    free = int(re.search(r"System-wide memory free percentage: ([0-9]+)%", pressure)[1])
    _require(int(read("/usr/sbin/sysctl", "-n", "hw.logicalcpu")) >= 8
             and ram >= 16 << 30 and free >= 30 and ram * free // 100 >= 12 << 30
             and shutil.disk_usage(path).free >= 48 << 30, "Check VM capacity first")


def prepare(base, node):
    precheck(base.parent)
    _require(node.is_file() and node.resolve(strict=True) == node
             and not os.path.lexists(base) and base.parent.resolve(strict=True) == base.parent,
             "Use new physical VM paths")
    template = boot_sources()
    vm.plan._command("fast_update.py", "prepare", base)
    for key, data in template.items():
        path = base / "classroom_vm" / key
        expect = run.GUEST.encode() if key == "ag-trial" else vm.arm.checked(HERE.parent / key, PIN[key], 16384)
        _require(_read(path, 16384) == expect, "Unexpected blank VM helper")
        if data != expect:
            path.write_bytes(data)
    _require(all(_read(base / "classroom_vm" / k, 32 << 10) == v for k, v in template.items()), INVALID)
    vm_dir = Path(subprocess.check_output(
        ["/bin/bash", base / "classroom_vm/prepare.sh", node, base], text=True).strip())
    _require(vm_dir.parent == base and (vm_dir / "boot").is_file(), INVALID)
    receive._write(base / "path", (str(vm_dir) + "\n").encode())
    return vm_dir


def driver(old):
    before, tail = old.split(b"for name in 01-w4 02-w8 03-w8 04-w4; do\n")
    before = before.replace(b"slot=1\n", b"""name=${STORAGE81_ROUND:?}
case "$name" in
    01-disk) slot=1 ;; 02-ram) slot=3 ;; 03-ram) slot=5 ;; 04-disk) slot=7 ;; *) exit 3 ;;
esac
""")
    trial, _ = tail.split(b"\ndone\ntest")
    trial = trial.replace(b'if test "$name" = "01-w4"; then args=(--allow-install-grader); fi',
                          b'args=(--allow-install-grader)')
    trial = trial.replace(b'--workers "${name#*-w}"', b'--workers 8')
    return before + trial + b"\n"


def stage(media, checker, home=None):
    def write(package=None):
        def add(name, data):
            if package:
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o600
                package.addfile(entry, BytesIO(data))

        pins = {}
        for name, body in worker.inputs(media, checker):
            if name == "fast_update_trial":
                body = driver(body)
            pins[name] = sha256(body).hexdigest()
            add(name, body)
        listing = run.sums(pins)
        add("SHA256SUMS", listing)
        return listing

    if home is None:
        return write()
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
        listing = write(archive)
    receive._write(home / "staged.sha256", listing)
    return listing


def validate_storage(row, index):
    name = NAMES[index - 1]
    ram = name.endswith("ram")
    required = dict(index=index, name=name, data_fs="tmpfs" if ram else "ext4",
                    capacity_bytes=CAP if ram else None, image_sha256=vm.fresh.build.image_for(vm.TARGET).split(":")[-1],
                    image_verified=True, service_database_on_disk=True, request_read_only_on_disk=True,
                    root_read_only_overlay=True, case_tmpfs=True, snapshotter="overlayfs")
    counts = {"image_config_and_layer_bytes", "snapshots", "container_metadata_observed", "vda_written_bytes",
              "vda_write_ms", "docker_root_bytes"}
    extra = {"data_device", "disk_device", "docker_version", "tmpfs_free_bytes"}
    _require(type(row) is dict and set(row) == required.keys() | counts | extra
             and all(type(row[k]) is type(v) and row[k] == v for k, v in required.items())
             and all(type(row[k]) is int and 0 < row[k] < (1 << 47) for k in counts)
             and row["image_config_and_layer_bytes"] == 45093782 and row["snapshots"] >= 4
             and all(type(row[k]) is str and re.fullmatch("[0-9]{1,6}:[0-9]{1,8}", row[k])
                     for k in ("disk_device", "data_device"))
             and ((row["disk_device"] != row["data_device"]) == ram)
             and type(row["docker_version"]) is str and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", row["docker_version"]),
             INVALID)
    if ram:
        _require(type(row["tmpfs_free_bytes"]) is int and 0 < row["tmpfs_free_bytes"] < CAP
                 and row["docker_root_bytes"] < CAP, INVALID)
    else:
        _require(row["tmpfs_free_bytes"] is None, INVALID)


def collect(home, listing, *, progress=None):
    run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == listing, INVALID)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    if progress is not None:
        _require(type(progress) is int and 1 <= progress <= 4, INVALID)
        marker = "CLOSED " + NAMES[progress - 1]
        _require(lines.count(marker) == 1, "Waiting for " + marker)
        lines = lines[:lines.index(marker) + 1]
    raw = _read(home / "report.raw", run.DISK_SIZE)
    n = progress or 4
    _require(len(raw) == run.DISK_SIZE and raw[:10].isdigit()
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and sum(s.startswith("Python 3.12.") for s in lines) == n
             and lines.count("v26.15.1") == lines.count("linux/arm64") == n and "HALT" not in lines, INVALID)
    statuses = [s for s in lines if s.lstrip().startswith("{")]
    storage = [s for s in lines if s.startswith("MEASURE ")]
    _require(len(statuses) == len(storage) == n, INVALID)
    slot, end, events = 1, 10, []

    def take(key):
        nonlocal end, slot
        pos = slot * run.SLOT
        blob = raw[pos:pos + run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:pos]) and 0 < len(blob) < run.SLOT, INVALID)
        end = pos + len(blob)
        slot += 1
        with GzipFile(fileobj=BytesIO(b64decode(blob, validate=True))) as stream:
            data = stream.read(worker.MAX + 1)
        _require(0 < len(data) <= worker.MAX, INVALID)
        events.extend([f"{sha256(data).hexdigest()}  {key}", f"{sha256(blob).hexdigest()}  {key}.gz.b64"])
        return data, json.loads(data, object_pairs_hook=_unique)

    previous, proof, reports = None, None, {}
    for i, name in enumerate(NAMES[:n], start=1):
        status = statuses[i - 1]
        reply = json.loads(status, object_pairs_hook=_unique)
        _require(reply == dict(ok=True, code="measured") and reply["ok"] is True, INVALID)
        events.append("ENGINE " + name)
        events.extend(s[66:] + ": OK" for s in listing.decode().splitlines())
        events.extend(["OFFLINE ARM64 8CPU", "START " + name, status])
        payload, row = take(name + ".json")
        review.validate(row, 8)
        _, trace = take(name + ".trace.json")
        measured = worker.resources(trace, i, 8)
        previous = review.check_resources(measured, i, 8, row["capacity"]["elapsed_seconds"], previous)
        recorded = storage[i - 1]
        details = json.loads(recorded.removeprefix("MEASURE "), object_pairs_hook=_unique)
        validate_storage(details, i)
        if proof is None:
            proof = details
        _require(all(proof[k] == details[k] for k in
                     ("disk_device", "image_config_and_layer_bytes", "docker_version", "snapshotter")), INVALID)
        events.extend(["END " + name, recorded, "CLOSED " + name])
        reports[name + ".json"] = payload
        reports[name + ".resources.json"] = worker.encode(measured)
        reports[name + ".storage.json"] = worker.encode(details)
    if not progress:
        _require(lines[-2:] == ["VZ OK", "STOP"] and not any(raw[end:]) and slot == 9 and
                 "FINISHED\n[VM] trial result 0" in "\n".join(lines), INVALID)
        events.extend(["FINISHED", "[VM] trial result 0"])
    observed = [s for s in lines if s in events or s.startswith((
        "ENGINE ", "MEASURE ", "OFFLINE ", "START ", "END ", "CLOSED ", "[VM] trial result "))
        or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")]
    _require(events == observed, INVALID)
    return reports


def verify(home, listing, *, publish=False):
    outputs = collect(home, listing)
    reports = home / "observations"
    if publish:
        reports.mkdir(mode=0o700)
        for name, contents in outputs.items():
            receive._write(reports / name, contents)
    run.x86_host.private(reports)
    _require(set(outputs) == {p.name for p in reports.iterdir()}
             and all(_read(reports / k, worker.MAX) == v for k, v in outputs.items()), INVALID)
    return dict(release="R10.49.62", target=vm.TARGET, sequence=list(NAMES), workers=8, students=40,
                measurements_verified=True, virtual_machine=True, synthetic=True, physical_hardware_verified=False,
                external_google_account_tested=False, production_approved=False, field_acceptance=False,
                inputs_sha256=sha256(listing).hexdigest(),
                init_sha256=sha256(boot_sources()["ag-init"]).hexdigest(),
                guest_log_sha256=sha256(_read(home / "guest.log", 256 << 10)).hexdigest(),
                report_disk_sha256=sha256(_read(home / "report.raw", run.DISK_SIZE)).hexdigest(),
                observations={k: sha256(v).hexdigest() for k, v in outputs.items()})


def recheck(home, media, checker):
    run.x86_host.private(home)
    _require(not any(os.path.lexists(home / k) for k in (*run.ASSETS, "input.tar")), "Incomplete cleanup")
    return verify(home, stage(media, checker))


def run_guest(home, media, checker, base):
    precheck(home.parent)
    run.x86_host.private(base)
    expected = boot_sources()

    def unchanged():
        _require(all(_read(base / "classroom_vm" / k, 32 << 10) == data for k, data in expected.items()), INVALID)

    unchanged()
    listing = stage(media, checker, home)
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        saved = {"input.tar": vm.arm._image_identity(fd, "input.tar")}

        def staged():
            saved.update({name: vm.arm._image_identity(fd, name) for name in run.ASSETS})

        print(f"Offline storage study. See {home / 'guest.log'}", flush=True)
        run.boot_arm(base, home, on_staged=staged)
        result = verify(home, listing, publish=True)
        unchanged()
        _require(listing == stage(media, checker) and verify(home, listing) == result, INVALID)
        size = sum(entry[2] for entry in saved.values())
        vm.arm._release_clone(home, fd, saved)
        return result, size
    finally:
        os.close(fd)


def fresh_guest(home, media, checker, node):
    initial = stage(media, checker)
    with qa_run.attempt(home, media) as (scratch, report):
        base = scratch / "base"
        prepare(base, node)
        original = vm.plan.inventory(scratch)
        guest = home / "guest"
        result, size = run_guest(guest, media, checker, base)
        _require(stage(media, checker) == initial and recheck(guest, media, checker) == result
                 and vm.plan.inventory(scratch) == original, INVALID)
        report.update(result, passed=True, clone_and_input_bytes=size, base_bytes=original[1],
                      temporary_file_bytes=size + original[1])
    return result


def summarize(directory):
    """Read saved observations. Worker, image, OS and capacity checks still apply."""
    from statistics import median

    records, previous, common = [], None, None
    for i, name in enumerate(NAMES, 1):
        row, resources, proof = (json.loads(_read(directory / (name + suffix), worker.MAX),
                                            object_pairs_hook=_unique)
                                 for suffix in (".json", ".resources.json", ".storage.json"))
        review.validate(row, 8)
        cap = row["capacity"]
        previous = review.check_resources(resources, i, 8, cap["elapsed_seconds"], previous)
        validate_storage(proof, i)
        machine = (proof["disk_device"], proof["image_config_and_layer_bytes"],
                   proof["docker_version"], resources["memory_total_kib"])
        if common is None:
            common = machine
        _require(machine == common, INVALID)
        measurements = review.measurements(row)
        records.append(dict(name=name, data_fs=proof["data_fs"], waves=measurements,
                            samples=resources["samples"], cpu_busy_pct=resources["cpu_busy_pct"],
                            io_wait_pct=resources["cpu_iowait_pct"], memory_available_min_kib=resources["memory_available_min_kib"],
                            vda_written_bytes=proof["vda_written_bytes"], vda_write_ms=proof["vda_write_ms"],
                            verified_latest=cap["restore"]["verified_latest"], previous_verified=cap["metrics"]["previous_verified"],
                            portal_results=cap["metrics"]["portal_results"], retries=cap["metrics"]["retries"],
                            published_after_minute=cap["refresh"]["published_after_minute"]))
    groups = {}
    for fs in ("ext4", "tmpfs"):
        items = [r for r in records if r["data_fs"] == fs]
        _require(len(items) == 2, INVALID)
        groups[fs] = {
            phase: {key: round(median(r["waves"][phase][key] for r in items), 6) for key in items[0]["waves"][phase]}
            for phase in ("first", "final")
        }
    return dict(release="R10.49.62", workers=8, vcpus=8, memory_gib=8, students=40, edition="google",
                median_of_two=groups, measurements=records, synthetic=True, production_approved=False,
                physical_hardware_verified=False, field_acceptance=False, external_google_account_tested=False,
                virtual_machine=True, storage_study_only=True, each_run_imported_same_image_before_measurement=True,
                limitations=["Two runs per storage type on the same ARM64 guest",
                             "CPU, guest disk writes and memory include setup, grading and cleanup",
                             "Result timing ends on the HTTPS response and excludes browser rendering"])


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--checker", type=_cli_path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--base", type=_cli_path, help="Use a private base created by this script's prepare()")
    operation.add_argument("--node", type=_cli_path, help="Build and retire a new base. Guest is HOME/guest")
    operation.add_argument("--progress", type=int, choices=range(1, 5), help="Read only the first N closed trials")
    operation.add_argument("--verify", action="store_true", help="Check the halted guest without booting")
    operation.add_argument("--summarize", action="store_true", help="Summarize the 12 archived JSON files in HOME")
    args = parser.parse_args()
    home, media, checker = args.home, args.media, args.checker
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    if args.summarize:
        _require(media is None and checker is None and home.resolve(strict=True) == home, INVALID)
        print(json.dumps(summarize(home), sort_keys=True))
        return
    if not media or not checker:
        parser.error("Provide --media and --checker for the VM")
    _require(home.parent.resolve(strict=True) == home.parent and media.resolve(strict=True) == media
             and checker.resolve(strict=True) == checker and not home.is_relative_to(media)
             and not home.is_relative_to(checker), "Use private physical directories outside delivery media")
    if args.progress:
        outputs = collect(home, stage(media, checker), progress=args.progress)
        rows = []
        for name in NAMES[:args.progress]:
            row = json.loads(outputs[name + ".json"])
            rows.append(dict(file=name, waves=review.measurements(row),
                             resources=json.loads(outputs[name + ".resources.json"]),
                             storage=json.loads(outputs[name + ".storage.json"])))
        result = dict(complete=False, observations=rows, field_acceptance=False, production_approved=False)
    elif args.verify:
        result = recheck(home, media, checker)
    elif args.node:
        result = fresh_guest(home, media, checker, args.node)
    else:
        _require(not home.is_relative_to(args.base), "Keep the original VM outside the guest")
        result, size = run_guest(home, media, checker, args.base)
        result.update(clone_and_input_bytes=size)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
