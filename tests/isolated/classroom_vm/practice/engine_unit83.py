"""Exercise a dedicated systemd grading engine on a new offline Ubuntu 24.04 ARM64 VM.

Only the Ubuntu package builder needs network access. No service, daemon configuration
or user group is ever installed by the host. --verify reads a completed QA directory.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ORIGINAL = sys.path[:]
sys.path[:0] = [str(ROOT), str(HERE.parent)]
try:
    from practice import storage81 as base
    from scripts import build_classroom62 as release
    from scripts.delivery_signature.verify import _unique
    from scripts.institution_receiving.receive import _write
    from scripts.maintenance import qa_run
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = ORIGINAL

CHECK = "Review the isolated systemd engine trial"
AREA = ROOT / "build/engine-unit83-arm"
CONFIG = ROOT / "scripts/grading/engine83"
CLASSROOM = "Autograde-Classroom-R10.49.62-standard-ubuntu-arm64.zip"
TOOL = "Autograde-Engine-R10.49.62.pyz"
PINS = {
    "autograde-grader.service": "8944c7ced5db92421f1bcccb886af794fc700f1d5734a6fc2767dbc006f28f2f",
    "daemon.json": "52b3a0ebab6c156f158b7da5cda86120add85c9430ce65b18f4aebf12116ce83",
    CLASSROOM: "4ea00aac7a791d70898020cf25368607ba4444f3c439cc371b8a9cc845c86da8",
    TOOL: "89c9d55fd72bb43017c3a278aa3bab45941cc315010fd3ba26f4878dd86f2540",
}
GUEST = "ff56e2815f8aabbcb011ce134c0073e2021c3ca0a864eea0f928159351892e21"
ENTITLEMENTS = "2143b4883f9e901caeb69b50f71adc36695ac0f8aaf7f502d3e020d5385a267e"
HEADER = b"Autograde engine QA 83 only\n"
DISK_SIZE = 65536
CYCLE = ["needs_grader", "installed", "ready", "passed", "present", "unavailable"]
INIT = b"""#!/bin/sh
set -eu
[ "$$" -eq 1 ] && [ "$(id -u)" -eq 0 ] && [ "$(uname -m)" = aarch64 ] || exit 91
exec /usr/lib/systemd/systemd --unit=engine-unit83.target --show-status=no --log-level=warning
"""
TARGET = b"""[Unit]
Description=One offline grading-engine installation trial
Wants=engine-unit83.service
"""
RUNNER = b"""[Unit]
Description=Test only the private guest
After=local-fs.target
SuccessAction=poweroff
FailureAction=poweroff
[Service]
Type=oneshot
TimeoutStartSec=600
StandardOutput=tty
StandardError=inherit
TTYPath=/dev/console
ExecStart=/usr/bin/python3.12 -ISB /opt/engine-unit83.py
"""
ASSEMBLY = b"""test -x root/usr/bin/dockerd
test -x root/usr/lib/systemd/systemd
test -x root/usr/bin/systemctl
for unit in docker.service docker.socket containerd.service; do
    ln -s /dev/null "root/etc/systemd/system/$unit"
done
install -m 644 /helpers/engine-unit83.service /helpers/engine-unit83.target root/etc/systemd/system/
install -m 644 /helpers/engine-unit83.py root/opt/engine-unit83.py
"""


def checked(path, pin, limit=32 << 10):
    _require(path.resolve(strict=True) == path, CHECK)
    data = _read(path, limit)
    _require(sha256(data).hexdigest() == pin, CHECK)
    return data


def template():
    """Only a pinned, isolated copy of the existing Apple VZ harness can be changed."""
    sources = {name: checked(HERE.parent / name, pin) for name, pin in base.PIN.items()}
    sources["ag-init"] = INIT
    sources["ag-trial"] = base.run.GUEST.encode()
    sources["engine-unit83.service"] = RUNNER
    sources["engine-unit83.target"] = TARGET
    code = checked(HERE / "engine_unit83_guest.py", GUEST)
    _require(code.count(b"PINS = None") == 1, CHECK)
    sources["engine-unit83.py"] = code.replace(b"PINS = None", b"PINS = " + repr(PINS).encode())
    compile(sources["engine-unit83.py"], "engine-unit83.py", "exec")
    sources["prepare.sh"] = sources["prepare.sh"].replace(
        b" docker.io iproute2 ", b" docker.io iproute2 systemd ")
    assembly = sources["assemble"].splitlines(keepends=True)
    group, = [line for line in assembly if line.startswith(b"sed -i 's/^docker:")]
    sources["assemble"] = sources["assemble"].replace(group, ASSEMBLY)
    _require(b"iproute2 systemd " in sources["prepare.sh"] and b":ubuntu/" not in sources["assemble"], CHECK)
    return sources


def boot_inputs(root, sources, node):
    directory = root / "classroom_vm"
    directory.mkdir(mode=0o700)
    for name, data in sources.items():
        _write(directory / name, data)
    permissions = root / "bicycle_vm"
    permissions.mkdir(mode=0o700)
    filename = "boot.entitlements"
    _write(permissions / filename, checked(HERE.parent.parent / "bicycle_vm" / filename, ENTITLEMENTS))
    with (root / "builder.log").open("xb") as log:
        output = subprocess.check_output(["/bin/bash", directory / "prepare.sh", node, root], stdin=subprocess.DEVNULL,
                                         stderr=log, text=True).strip()
    work = Path(output)
    _require(work.parent == root and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", work.name), CHECK)
    base.run.x86_host.private(work)
    _require({p.name for p in work.iterdir()} == set(base.run.ASSETS)
             and all(p.is_file() and not p.is_symlink() for p in work.iterdir())
             and all(_read(directory / k, len(v)) == v for k, v in sources.items()), CHECK)
    return work


def materials(tool):
    _require(tool.name == TOOL, CHECK)
    return {name: checked(tool if name == TOOL else CONFIG / name, pin, 1 << 20)
            for name, pin in PINS.items() if name != CLASSROOM}


def stage(media, work, data):
    folder = work.parent / "grade"
    row = release.build(media, folder, "ubuntu-arm64", "standard")
    _require(row["verified"] is True and row["archive"] == CLASSROOM and row["sha256"] == PINS[CLASSROOM], CHECK)
    with tarfile.open(work / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
        for name, pin in PINS.items():
            content = checked(folder / CLASSROOM, pin, 162 << 20) if name == CLASSROOM else data[name]
            _require(sha256(content).hexdigest() == pin, CHECK)
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(content), 0o600
            archive.addfile(entry, BytesIO(content))
    _write(work / "report.raw", HEADER.ljust(DISK_SIZE, b"\0"))


def profile():
    return dict(inputs=PINS, pid1="systemd", os="Ubuntu 24.04", cpu="arm64", operator_uid=1000,
                docker_group=False, dedicated_group="autograde-engine", socket_mode="0660",
                default_socket_contacted=False, default_socket_preserved=True, service_start_rejected=True,
                private_mount=True, containerd_private=True, mount_type="tmpfs", mount_bytes=1536 << 20,
                mount_mode="0700", mount_flags=["rw", "nosuid", "nodev"], runtime_mode="0711",
                image_sha256=release.image_for("ubuntu-arm64").split("@sha256:")[-1], starts=2,
                empty_at_each_start=True, runtime_removed_after_both_stops=True, statuses=["unavailable"] + CYCLE * 2,
                run_commands=4, synthetic_read_only_probes=2, orphan_containers=0, network_interfaces=["lo"],
                operator_path_preserved=True, selected_node="v26.15.1", residual_mounts=0)


def events(digest):
    cycle = ["started", *CYCLE[:-1], "run-confirmed", "stopped", "unavailable"]
    labels = ["isolated", "unavailable", "refused", *cycle, *cycle, "receipt " + digest]
    return ["[UNIT83] " + item for item in labels]


def validate(disk, serial):
    _require(len(disk) == DISK_SIZE and disk[:512] == HEADER.ljust(512, b"\0"), CHECK)
    blob = disk[512:].rstrip(b"\0")
    _require(0 < len(blob) <= 8192, CHECK)
    row = json.loads(blob, object_pairs_hook=_unique)
    expected = profile()
    _require(type(row) is dict and type(row.get("systemd")) is int and row["systemd"] == 255
             and type(row.get("docker")) is str and re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", row["docker"]), CHECK)
    expected.update(systemd=row["systemd"], docker=row["docker"])
    _require(blob == json.dumps(expected, sort_keys=True, separators=(",", ":")).encode(), CHECK)
    lines = serial.decode().splitlines()
    _require(lines[-2:] == ["VZ OK", "STOP"] and "HALT" not in lines
             and [s for s in lines if "[UNIT83]" in s] == events(sha256(blob).hexdigest()), CHECK)
    return row


def receipt(disk, serial):
    return dict(release="R10.49.62", edition="standard", target="ubuntu-arm64",
                synthetic=True, production_approved=False, field_acceptance=False, virtual_machine=True,
                physical_hardware_verified=False, performance_measured=False, passed=True,
                observed=validate(disk, serial), guest_log_sha256=sha256(serial).hexdigest(),
                report_disk_sha256=sha256(disk).hexdigest(),
                vm_scripts={k: sha256(v).hexdigest() for k, v in template().items()})


def collect(home):
    return receipt(_read(home / "report.raw", DISK_SIZE), _read(home / "guest.log", 256 << 10))


def replay(folder):
    """Rebuild the zero-padded report from the published JSON and verify both device digests."""
    report = json.loads(_read(folder / "summary.json", 32 << 10), object_pairs_hook=_unique)
    text = json.loads(_read(folder / "console.json", 16 << 10), object_pairs_hook=_unique)
    _require(type(report) is dict and type(report.get("temporary_file_bytes")) is int
             and report["temporary_file_bytes"] > 10 << 30 and type(text) is str, CHECK)
    payload = json.dumps(report.get("observed"), sort_keys=True, separators=(",", ":")).encode()
    disk = (HEADER.ljust(512, b"\0") + payload).ljust(DISK_SIZE, b"\0")
    expected = receipt(disk, text.encode())
    expected.update(temporary_file_bytes=report["temporary_file_bytes"], scratch_removed=True)
    _require(json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True), CHECK)
    return expected


def verify(home):
    base.run.x86_host.private(home)
    _require({p.name for p in home.iterdir()} == {"report.raw", "guest.log", "verified.json", "summary.json"}, CHECK)
    expected = collect(home)
    verified = json.loads(_read(home / "verified.json", 32 << 10), object_pairs_hook=_unique)
    summary = json.loads(_read(home / "summary.json", 32 << 10), object_pairs_hook=_unique)
    _require(type(verified) is dict and type(verified.get("temporary_file_bytes")) is int
             and verified["temporary_file_bytes"] > 10 << 30, CHECK)
    expected.update(temporary_file_bytes=verified["temporary_file_bytes"])
    _require(json.dumps(verified, sort_keys=True) == json.dumps(expected, sort_keys=True)
             and json.dumps(summary, sort_keys=True) == json.dumps(dict(expected, scratch_removed=True), sort_keys=True), CHECK)
    return summary


def exercise(home, node, media, tool):
    _require(home.parent == AREA and AREA.resolve(strict=True) == AREA
             and home.name not in (".", "..") and node.resolve(strict=True) == node and node.is_file()
             and media.resolve(strict=True) == media and media.is_dir(), CHECK)
    base.run.x86_host.private(AREA)
    base.precheck(AREA)
    sources = template()
    inputs = materials(tool)
    with qa_run.attempt(home, media) as (scratch, report):
        print("Preparing private Ubuntu guest", flush=True)
        work = boot_inputs(scratch, sources, node)
        stage(media, work, inputs)
        print("Booting offline systemd guest", flush=True)
        with (home / "guest.log").open("xb") as log:
            subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                           timeout=720, check=True)
        _write(home / "report.raw", _read(work / "report.raw", DISK_SIZE))
        result = collect(home)
        _require(materials(tool) == inputs and sources == template()
                 and release.build(media, scratch / "grade", "ubuntu-arm64", "standard", check=True)["verified"]
                 and collect(home) == result, CHECK)
        size = sum(p.stat().st_size for p in scratch.rglob("*") if not p.is_symlink() and p.is_file())
        _require(size > 10 << 30, CHECK)
        report.update(result, temporary_file_bytes=size)
    return verify(home)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--engine", type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Read a private completed trial without launching a VM")
    mode.add_argument("--replay", action="store_true", help="Check the compact archived report and serial evidence")
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    values = (args.node, args.media, args.engine)
    if args.verify or args.replay:
        _require(not any(values), CHECK)
        result = replay(args.home) if args.replay else verify(args.home)
    else:
        _require(all(values), "Provide --node, --media and --engine to build a fresh private VM")
        result = exercise(args.home, *values)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
