"""Verify both Ubuntu portal ZIPs on one offline, systemd-managed ARM64 field engine."""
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
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[3]), str(HERE.parent)]
import first_class as arm
from practice import engine_unit83 as vm
from scripts import build_field_engine as build
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving.receive import _write
from scripts.maintenance import verified_builds
from scripts.qa_files import _cli_path, _read, _require

ENGINE = "1b90a9d9e3974425215447f279a367a538dbe373aaad4ac531ea31c1afeec8c3"
GUEST = "8e6854e40b11ae845dc713b70f718c68bf4a88cace0dfd6d7450632fd1dc7f63"
HEADER = b"Autograde field engine QA\n"
SIZE = 1 << 20
CPU = "arm64"
KIT = build.app.check.PACKAGE.format(CPU)
CHECK = "Review the dedicated Ubuntu field engine, original inputs and receipts"
PINS = {build.SERVICE: build.SERVICE_SHA, "daemon.json": build.app.engine.CONFIG_SHA,
        build.TOOL: ENGINE, KIT: build.app.CHECKERS[CPU],
        **{f"Autograde-Portal-{k}.zip": v for k, v in build.app.report.PINS.items()}}


def sources():
    files = vm.template()
    guest = vm.checked(HERE / "field_engine_guest.py", GUEST)
    _require(guest.count(b"PINS = None") == 1, CHECK)
    files["engine-unit83.py"] = guest.replace(b"PINS = None", b"PINS = " + repr(PINS).encode())
    for name, old, new in (("assemble", b"truncate -s 10G root.img", b"truncate -s 16G root.img"),
                           ("engine-unit83.service", b"TimeoutStartSec=600", b"TimeoutStartSec=1300")):
        _require(files[name].count(old) == 1, CHECK)
        files[name] = files[name].replace(old, new)
    return files


def stage(media, directory, path=None):
    build.publish(directory, check=True)
    kit = media / ("Autograde-Ubuntu-Check-" + build.app.VERSION)
    def add(archive):
        for name, pin in PINS.items():
            folder = (kit if name == KIT else media / build.field.FOLDER if name.endswith(".zip")
                      else directory / build.NAME)
            body = vm.checked(folder / name, pin, 160 << 20)
            if archive is not None:
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(body), 0o600
                archive.addfile(entry, BytesIO(body))
    if path is None:
        add(None)
    else:
        with tarfile.open(path / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
            add(archive)
        _write(path / "report.raw", HEADER.ljust(SIZE, b"\0"))


def report_files(edition, row):
    html = build.app.result_page(row, edition, CPU, ENGINE)
    return {"summary.json": build.app.trial._encode(row),
            "verified.json": build.app.trial._encode({k: v for k, v in row.items() if k != "scratch_removed"}),
            "RESULT.html": html}


def digests(files):
    return {key: sha256(value).hexdigest() for key, value in files.items()}


def compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def checked_record(data, events):
    """Match both file triples to the console and require a complete engine and VM lifecycle."""
    row = json.loads(data, object_pairs_hook=_unique)
    version = row["engine"]["docker"]
    _require(type(version) is str and re.fullmatch(r"29\.\d{1,3}\.\d{1,3}", version), CHECK)
    statuses = ["needs_grader", "installed", "passed", "ready"]
    engine = dict(systemd=255, docker=version, cpu=CPU, operator_uid=1000, docker_group=False,
                  private_mount=True, mount_type="tmpfs", mount_bytes=1536 << 20, socket_mode="0660",
                  default_socket_preserved=True, service_start_rejected=True, orphan_containers=0,
                  runtime_removed=True, network_interfaces=["lo"], statuses=statuses, run_host=build.app.engine.HOST)
    labels = ["isolated", "refused", "started", *statuses, "run-confirmed"]
    hashes, reports = {}, {}
    for edition in build.app.report.PINS:
        labels.extend((edition + " trial", edition + " verified"))
        reports[edition] = row["reports"][edition]
        hashes[edition] = digests(report_files(edition, reports[edition]))
    labels.extend(("stopped", "receipt " + sha256(data).hexdigest()))
    _require(data == compact(dict(engine=engine, inputs=PINS, reports=reports, files=hashes))
             and events == labels, CHECK)
    return dict(synthetic=True, production_approved=False, passed=True, physical_hardware_verified=False,
                virtual_machine=True, inputs=PINS, files=hashes, engine=engine, events=labels,
                scripts=digests(sources()), release=build.app.VERSION, target="ubuntu-arm64")


def collect(disk, serial, destination):
    """Preserve only aggregate measurements and approved lifecycle events."""
    raw = _read(disk, SIZE)
    _require(len(raw) == SIZE and raw[:512] == HEADER.ljust(512, b"\0"), CHECK)
    lines = _read(serial, 256 << 10).decode().splitlines()
    _require(lines[-2:] == ["VZ OK", "STOP"] and not any("HALT" in ln for ln in lines), CHECK)
    events = [ln.removeprefix("[FIELD] ") for ln in lines if "[FIELD]" in ln]
    data = raw[512:].rstrip(b"\0")
    receipt = checked_record(data, events)
    payload = json.loads(data)
    destination.mkdir(mode=0o700)
    for edition, report in payload["reports"].items():
        folder = destination / edition
        folder.mkdir(mode=0o700)
        for name, body in report_files(edition, report).items():
            _write(folder / name, body)
    _write(destination / "host.json", build.app.trial._encode(receipt))
    _require(verify(destination) == receipt, CHECK)
    return receipt


def verify(destination):
    details = _read(destination / "host.json", 64 << 10)
    host = json.loads(details, object_pairs_hook=_unique)
    reports = {key: build.app.verify(destination / key, key, CPU, ENGINE) for key in build.app.report.PINS}
    verified = checked_record(compact(dict(engine=host["engine"], inputs=PINS, reports=reports,
                                           files=host["files"])), host["events"])
    _require(details == build.app.trial._encode(verified), CHECK)
    return verified


def launch(home, media, directory, node, *, scenario=None):
    scenario = scenario or sys.modules[__name__]
    _require(home.is_absolute() and home.parent.resolve(strict=True) == home.parent
             and not home.is_relative_to(media) and node.resolve(strict=True) == node and node.is_file(), CHECK)
    vm.base.precheck(home.parent)
    stage(media, directory)
    approved = scenario.sources()
    home.mkdir(mode=0o700)
    scratch = home / "bootset"
    scratch.mkdir(mode=0o700)
    work = vm.boot_inputs(scratch, approved, node)
    stage(media, directory, work)
    _require(approved == scenario.sources(), CHECK)
    fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        staged = {name: arm._image_identity(fd, name) for name in (*arm.run.ASSETS, "input.tar")}
        state = dict(staged=staged, folder=work.name, ino=work.lstat().st_ino, sources=digests(approved),
                     transport=arm._image_identity(fd, "report.raw")[:3])
        _write(home / "identity.json", build.app.trial._encode(state))
        print("Starting offline Ubuntu VM", flush=True)
        with (home / "guest.log").open("xb") as log:
            subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=log,
                           stderr=subprocess.STDOUT, timeout=1360, check=True)
        finish(home, media, directory, state, scenario=scenario)
    finally:
        os.close(fd)


def idle_images(work):
    # Apple file sharing may retain the directory and a removed Node input.
    # Neither is retired here. Any open boot, disk or guest input blocks release.
    allowed = {b""}
    if not os.path.lexists(work / "node.tgz"):
        allowed.add(b"/node.tgz")
    if not verified_builds._open_names(work).issubset(allowed):
        raise verified_builds.StillOpen("시험 디스크 사용 중")


def release_report(directory, fd, reports, receipt, identity):
    """Retire the padded transport only after independent reconstruction from the saved reports."""
    body = {name: receipt[name] for name in ("engine", "inputs", "files")}
    body["reports"] = {key: build.app.verify(reports / key, key, CPU, ENGINE) for key in build.app.report.PINS}
    payload = compact(body)
    _require(checked_record(payload, receipt["events"]) == receipt == verify(reports), CHECK)
    return retire_transport(directory, fd, payload, identity)


def retire_transport(directory, fd, payload, identity):
    name = "report.raw"
    _require(_read(directory / name, SIZE) == (HEADER.ljust(512, b"\0") + payload).ljust(SIZE, b"\0"), CHECK)
    idle_images(directory)
    _require(os.path.samestat(directory.lstat(), os.fstat(fd)) and arm._image_identity(fd, name) == identity, CHECK)
    os.unlink(name, dir_fd=fd)
    return SIZE


def finish(home, media, directory, state, *, scenario=None):
    scenario = scenario or sys.modules[__name__]
    work = home / "bootset" / state["folder"]
    _require(re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", work.name)
             and work.parent == home / "bootset" and work.resolve(strict=True) == work
             and work.lstat().st_ino == state["ino"] and digests(scenario.sources()) == state["sources"], CHECK)
    for attempt in range(16):
        try:
            idle_images(work)
            break
        except verified_builds.StillOpen:
            if attempt == 15:
                raise
            time.sleep(1)
    descriptor = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        transport = arm._image_identity(descriptor, "report.raw")
        _require(transport[:3] == tuple(state["transport"]), CHECK)
    finally:
        os.close(descriptor)
    receipt = scenario.collect(work / "report.raw", home / "guest.log", home / "reports")
    stage(media, directory)
    _require(json.loads(_read(home / "identity.json", 4096), object_pairs_hook=_unique)
             == json.loads(compact(state)) and scenario.verify(home / "reports") == receipt, CHECK)
    fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        staged = {name: tuple(data) for name, data in state["staged"].items()}
        idle_images(work)
        _require(arm._image_identity(fd, "report.raw") == transport, CHECK)
        arm._release_clone(work, fd, staged)
        removed = sum(item[2] for item in staged.values())
        removed += scenario.release_report(work, fd, home / "reports", receipt, transport)
    finally:
        os.close(fd)
    _require(scenario.verify(home / "reports") == receipt, CHECK)
    _write(home / "cleanup.json", build.app.trial._encode(
        dict(disks_removed=True, passed=True, temporary_file_bytes=removed, production_approved=False,
             receipt_sha256=sha256(_read(home / "reports/host.json", 64 << 10)).hexdigest())))


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--media", type=_cli_path, required=True, help="Parent of the checker and server folders")
    parser.add_argument("--engine-parent", type=_cli_path, help="Use a separate staged engine package")
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = parser.parse_args()
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0 and bool(args.node) == bool(args.output)):
        parser.error("Use Python 3.12 -ISB as a regular user and pass --node only with --output")
    os.umask(0o077)
    directory = args.engine_parent or args.media
    if args.output:
        launch(args.output, args.media, directory, args.node)
    else:
        stage(args.media, directory)
        verify(args.verify)
    print("Both field-engine installation and recovery reports verified.")


if __name__ == "__main__":
    main()
