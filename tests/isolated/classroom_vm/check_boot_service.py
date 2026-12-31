"""Run an offline two-boot Ubuntu trial on Apple Silicon, or replay its compact evidence."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from practice import engine_unit83 as vm
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require
from scripts.institution_receiving.receive import _write
import check_offline_install as installer

CHECK = "Check the isolated Ubuntu boot trial"
SERVICE = "autograde-portal@.service"
TOOLS = ROOT / "scripts/ubuntu_boot"
SIZE = 65536
# The guest has no NIC, host mounts or Docker socket. Only the separate
# read-only transport and a bounded receipt disk cross the guest boundary.
ENTRY = b"""import hashlib,os,sys,tarfile
from pathlib import Path
assert __debug__ and os.getuid()==0 and os.getppid()==1 and sys.flags.isolated
assert Path('/proc/1/comm').read_text().strip()=='systemd'
assert 'init=/usr/sbin/ag-init' in Path('/proc/cmdline').read_text().split()
assert 'classroom-test.service' in Path('/proc/self/cgroup').read_text()
assert Path('/dev/vda').stat().st_rdev == Path('/').stat().st_dev
assert Path('/dev/vdb').is_block_device() and Path('/dev/vdc').is_block_device()
assert Path('/sys/class/block/vdc/ro').read_text().strip()=='1'
assert {p.name for p in Path('/sys/class/net').iterdir()}=={'lo'}
with open('/dev/vdb','rb') as f:
    seal=f.read(512)
assert seal.startswith(b'Autograde VM boot trial\\n')
with tarfile.open('/dev/vdc','r|') as t:
    item=t.next()
    assert item.name=='controller.py' and item.isreg() and 0<item.size<=65536
    data=t.extractfile(item).read()
assert seal.splitlines()[1]==hashlib.sha256(data).hexdigest().encode()
exec(compile(data,'controller.py','exec'),{'__name__':'__main__','QA_ONLY':True})
"""
RUNNER = b"""[Unit]
Description=Verify an isolated classroom across a cold boot
Wants=docker.service
After=docker.service local-fs.target
SuccessAction=poweroff
FailureAction=poweroff
[Service]
Type=oneshot
StandardOutput=tty
StandardError=inherit
TTYPath=/dev/console
TimeoutStartSec=2000
ExecStart=/usr/bin/python3.12 -ISB /opt/verify-guest.py
"""
ASSEMBLY = b"""units=root/etc/systemd/system
mkdir -p "$units/multi-user.target.wants"
ln -sf /dev/null "$units/nginx.service"
ln -sf /dev/null "$units/serial-getty@hvc0.service"
install -m 644 /helpers/classroom-test.service "$units/"
ln -s ../classroom-test.service "$units/multi-user.target.wants/classroom-test.service"
install -m 644 /helpers/verify-guest.py root/opt/
echo '{"features":{"containerd-snapshotter":true},"bridge":"none","iptables":false,"ip6tables":false}' >root/etc/docker/daemon.json
test -x root/usr/lib/systemd/systemd
"""


def template(bus=False):
    files = {k: vm.checked(HERE / k, pin) for k, pin in vm.base.PIN.items()}
    files["prepare.sh"] = files["prepare.sh"].replace(b" docker.io iproute2 ", b" docker.io iproute2 systemd ")
    if bus:
        files["prepare.sh"] = files["prepare.sh"].replace(b"iproute2 systemd ", b"iproute2 systemd dbus ")
    files["ag-init"] = vm.INIT.replace(b"engine-unit83.target", b"multi-user.target")
    files["ag-trial"] = b"#!/bin/sh\nexit 99\n"
    files["assemble"] = files["assemble"].replace(b"truncate -s 10G root.img", ASSEMBLY + b"truncate -s 14G root.img")
    files["verify-guest.py"] = ENTRY
    files["classroom-test.service"] = RUNNER
    _require(ASSEMBLY in files["assemble"] and b"iproute2 systemd " in files["prepare.sh"], CHECK)
    return files


def prepare(directory, node, bus=False):
    vm.base.precheck(directory.parent)
    directory.mkdir(mode=0o700)
    home = vm.boot_inputs(directory, template(bus), node)
    _write(directory / "image", home.name.encode())
    print("Prepared blank guest", home, flush=True)


def candidate_files(media):
    from zipfile import ZipFile, ZipInfo
    from scripts.build_ubuntu_boot import MEDIA
    from scripts.classroom_trial import GRADERS
    from scripts.portal_installer import arm_cache, field_cache
    folder, pin, _ = MEDIA["6e6e9655ee88"]
    archive = "Autograde-Portal-standard.zip"
    # Only shared inputs. No older server, checker or installer runs in this VM.
    raw = vm.checked(media / ("Autograde-Ubuntu-Check-" + installer.kit.RELEASE) / installer.CHECKER,
                     installer.kit.PINS["arm64"], 160 << 20)
    with ZipFile(BytesIO(raw)) as bundle:
        grader = bundle.read("grader.pyz")
    _require(sha256(grader).hexdigest() == GRADERS["arm64"], CHECK)
    data = BytesIO()
    with ZipFile(data, "w") as cache:
        for name, value in sorted(field_cache.payload(media, "arm64").items()):
            cache.writestr(ZipInfo(name), value)
    return {archive: vm.checked(media / folder / archive, pin, 16 << 20),
            "arm_cache.py": _read(Path(arm_cache.__file__), 32768), "grader.pyz": grader,
            "boot_candidate.py": _read(HERE / "boot_candidate.py", 32768),
            "wheels-cache.zip": data.getvalue()}


def inputs(media, candidate=False):
    app = installer.kit
    setup = installer.tool
    payload = {"portal_boot.py": _read(TOOLS / "portal_boot.py", 64 << 10),
               SERVICE: _read(TOOLS / SERVICE, 4096),
               "offline_install_guest.py": _read(HERE / "offline_install_guest.py", 32768),
               "boot_lesson.py": _read(HERE / "boot_lesson.py", 32768)}
    if candidate:
        payload.update(candidate_files(media))
    for folder, name, pin in () if candidate else (
        (app.FOLDER, "Autograde-Portal-standard.zip", app.app.PINS["standard"]),
        ("Autograde-Ubuntu-Setup-" + app.RELEASE, setup.NAME, sha256(setup.build()).hexdigest()),
        ("Autograde-Ubuntu-Check-" + app.RELEASE, installer.CHECKER, app.PINS["arm64"]),
    ):
        payload[name] = vm.checked(media / folder / name, pin, 160 << 20)
    pins = {k: sha256(v).hexdigest() for k, v in payload.items()}
    program = _read(HERE / "boot_service_guest.py", 32768)
    _require(program.count(b"PINS = None") == 1, CHECK)
    controller = program.replace(b"PINS = None", b"PINS = " + repr(pins).encode())
    compile(controller, "controller.py", "exec")
    return {"controller.py": controller, **payload}


def package(payload, work):
    with tarfile.open(work / "input.tar", "x", format=tarfile.USTAR_FORMAT) as t:
        for k, data in payload.items():
            entry = tarfile.TarInfo(k)
            entry.size, entry.mode = len(data), 0o600
            t.addfile(entry, BytesIO(data))
    marker = b"Autograde VM boot trial\n" + sha256(payload["controller.py"]).hexdigest().encode() + b"\n"
    _write(work / "report.raw", marker.ljust(SIZE, b"\0"))


def observe(work, home, index):
    log = home / f"boot-{index}.log"
    with log.open("xb") as out:
        subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                       timeout=2100, check=True)
    data = _read(work / "report.raw", SIZE)
    part = data[index * 8192:(index + 1) * 8192].rstrip(b"\0")
    serial = _read(log, 256 << 10).decode().splitlines()
    _require(serial[-1] == "STOP" and "VZ OK" in serial and part and
             "[boot] proof-" + sha256(part).hexdigest() in serial, CHECK)
    return json.loads(part)


def blank_images(base, candidate):
    blank = base / _read(base / "image", 64).decode()
    _require(blank.resolve(strict=True) == blank and blank.parent == base
             and set(p.name for p in blank.iterdir()) == set(vm.base.run.ASSETS)
             and all(_read(base / "classroom_vm" / k, len(v)) == v
                     for k, v in template(candidate).items()), CHECK)
    inventory = {}
    for path in (blank, *blank.iterdir()):
        meta = path.lstat()
        _require(path.resolve(strict=True) == path and meta.st_uid == os.getuid() and
                 (path == blank or (path.is_file() and meta.st_nlink == 1)), CHECK)
        inventory[path] = (meta.st_ino, meta.st_size, meta.st_mtime_ns)
    return blank, inventory


def retire_images(base, before, home, media, candidate):
    # The preparation container can still hold its helper scripts or the empty
    # directory long after the VM has stopped. Recheck only the four disk inputs.
    replay(home, media, candidate)
    blank, current = blank_images(base, candidate)
    _require(current == before, CHECK)
    _write(base / "path", str(blank).encode())
    return installer.field.release_disks(base, before)


def fresh(node, home, media, candidate):
    _require(not os.path.lexists(home), "Use a new private trial directory")
    with qa_run.attempt(home.with_name(home.name + "-preparation"), media, preserve_busy=True) as (scratch, record):
        base = scratch / "base"
        prepare(base, node, candidate)
        _, before = blank_images(base, candidate)
        run(base, home, media, candidate)
        size = retire_images(base, before, home, media, candidate)
        record.update(passed=True, production_approved=False, blank_disk_files_removed=True,
                      temporary_file_bytes=size, receipt_sha256=sha256(_read(home / "summary.json", 65536)).hexdigest())


def run(base, home, media, candidate=False):
    vm.base.precheck(home.parent)
    payload = inputs(media, candidate)
    blank, before = blank_images(base, candidate)
    with qa_run.attempt(home, media, preserve_busy=True) as (scratch, report):
        work = scratch / "guest"
        work.mkdir(mode=0o700)
        for name in vm.base.run.ASSETS:
            subprocess.run(["/bin/cp", "-c", blank / name, work / name], check=True)
        package(payload, work)
        for index in (1, 2):
            print("Boot", index, flush=True)
            observe(work, home, index)
        _write(home / "report.raw", _read(work / "report.raw", SIZE))
        _require(inputs(media, candidate) == payload and blank_images(base, candidate)[1] == before, CHECK)
        report.update(verify(home, payload))
        report.update(temporary_file_bytes=sum(p.stat().st_size for p in scratch.rglob("*") if p.is_file()))


def verify(home, payload):
    """Check both boots, their order, the exact exercise and the CLI inputs."""
    import re
    candidate = "boot_candidate.py" in payload
    expected = [
        ["cold-1", "installing", "installed", "guarded", "first-ready", "graded-60"],
        ["cold-2", "clock-wait", "ready-before-login", "graded-100", "recovered", "drained", "proxy-preserved", "manual"],
    ]
    digest = sha256(payload["controller.py"]).hexdigest().encode()
    image = bytearray((b"Autograde VM boot trial\n" + digest + b"\n").ljust(SIZE, b"\0"))
    if (home / "console.json").exists():
        # Public evidence stores only the two short serial logs and decoded
        # device records. Restore the exact disk layout, including padding.
        compact = json.loads(_read(home / "console.json", 8192))
        _require(set(compact) == {"serial", "records"} and len(compact["serial"]) == len(compact["records"]) == 2, CHECK)
        disk = bytearray(image)
        for n, value in enumerate(compact["records"], 1):
            raw = value.encode()
            _require(len(raw) < 8192, CHECK)
            disk[n * 8192:n * 8192 + len(raw)] = raw
        serials = [value.encode() for value in compact["serial"]]
    else:
        disk = _read(home / "report.raw", SIZE)
        serials = [_read(home / f"boot-{idx}.log", 256 << 10) for idx in (1, 2)]
    boots, logs = [], []
    for idx, events in enumerate(expected, 1):
        serial = serials[idx - 1]
        lines = serial.decode().splitlines()
        blob = disk[idx * 8192:(idx + 1) * 8192].rstrip(b"\0")
        result = json.loads(blob)
        _require(isinstance(result["boot"], str) and re.fullmatch(
            "[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}", result["boot"])
            and re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", result["docker"]), CHECK)
        lag = result["clock_lag_seconds"]
        _require(type(lag) is int and (lag == 0 if idx == 1 else 1 <= lag <= 100), CHECK)
        row = dict(clock_lag_seconds=lag, boot=result["boot"], pid1="systemd", systemd=255, phase=idx, docker=result["docker"],
                   online_users=None if idx == 1 else 0, score=60 if idx == 1 else 100)
        _require(blob == json.dumps(row, sort_keys=True, separators=(",", ":")).encode(), CHECK)
        image[idx * 8192:idx * 8192 + len(blob)] = blob
        marks = events + ["proof-" + sha256(blob).hexdigest()]
        _require([s for s in lines if s.startswith("[boot] ")] == ["[boot] " + e for e in marks] and
                 lines[-1] == "STOP" and lines.count("VZ OK") == 1, CHECK)
        boots.append(row)
        logs.append(sha256(serial).hexdigest())
    _require(boots[0]["boot"] != boots[1]["boot"] and boots[0]["docker"] == boots[1]["docker"]
             and image == disk, CHECK)
    return dict(passed=True, production_approved=False, synthetic=True, system="Ubuntu 24.04 ARM64 VM",
                physical_server_verified=False, actual_google_signin=False, release="6e6e9655ee88" if candidate else "08ca712571a0",
                system_bus=candidate, edition="standard", boots=boots, logs=logs, observed=expected, interfaces=["lo"],
                inputs={k: sha256(v).hexdigest() for k, v in payload.items()},
                os_builder={k: sha256(v).hexdigest() for k, v in template(candidate).items()},
                report_sha256=sha256(disk).hexdigest())


def archive(home, media, candidate, target):
    replay(home, media, candidate)
    disk = _read(home / "report.raw", SIZE)
    compact = dict(serial=[_read(home / f"boot-{n}.log", 4096).decode() for n in (1, 2)],
                   records=[disk[n*8192:(n+1)*8192].rstrip(b"\0").decode() for n in (1, 2)])
    target.mkdir(mode=0o700)
    _write(target / "console.json", (json.dumps(compact, indent=2) + "\n").encode())
    _write(target / "summary.json", _read(home / "summary.json", 65536))
    replay(target, media, candidate)


def replay(home, media, candidate=False):
    report = verify(home, inputs(media, candidate))
    summary = json.loads(_read(home / "summary.json", 65536))
    size = summary["temporary_file_bytes"]
    _require(type(size) is int and size > 14 << 30 and summary == dict(
        report, temporary_file_bytes=size, scratch_removed=True), CHECK)
    print("Two cold boots and automatic cleanup verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--base", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--archive", type=_cli_path, help="Copy a verified raw trial to new compact records")
    parser.add_argument("--candidate", action="store_true", help="Test 6e6e9655ee88 with a system D-Bus")
    parser.add_argument("--node", type=_cli_path, help="Prepare and retire the blank guest in the same attempt")
    sub = parser.add_mutually_exclusive_group(required=True)
    sub.add_argument("--prepare", type=_cli_path, metavar="NODE_LINUX_ARM64_TAR_GZ")
    sub.add_argument("--output", type=_cli_path)
    sub.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    os.umask(0o077)
    _require(not args.archive or args.verify, "Use --archive with --verify")
    if args.prepare:
        _require(args.base and not args.media and not args.node, "Supply only --base and --prepare")
        prepare(args.base, args.prepare, args.candidate)
    elif args.verify:
        _require(args.media and not args.base and not args.node, "Supply only --media and --verify")
        if args.archive:
            archive(args.verify, args.media, args.candidate, args.archive)
        else:
            replay(args.verify, args.media, args.candidate)
    else:
        _require(args.media and bool(args.base) != bool(args.node), "Supply --media and one of --base or --node")
        if args.node:
            fresh(args.node, args.output, args.media, args.candidate)
        else:
            run(args.base, args.output, args.media, args.candidate)
            replay(args.output, args.media, args.candidate)


if __name__ == "__main__":
    main()
