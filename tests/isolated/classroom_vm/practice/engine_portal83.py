"""Run a synthetic .62 standard class across a real systemd grading engine restart.

This is a separate trial from installation recovery, the service isolation check,
and the 40-student comparison. It uses one installation and no backup restore.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
original = sys.path[:]
sys.path[:0] = [str(ROOT), str(HERE.parent)]
try:
    from practice import engine_unit83 as unit
    from scripts.delivery_signature.verify import _unique
    from scripts.institution_receiving.receive import _write
    from scripts.maintenance import qa_run
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original


AREA = ROOT / "build/engine-portal83-arm"
CHECK = "Review the dedicated systemd portal trial"
FRESH = unit.base.vm.fresh
INPUTS = ROOT / "docs/testing/assets/fresh79-arm/staged.sha256"
TRANSPORT = "729c4b943a166ce5f6d671b363470c66e02f9f66daaa94cd5f7ce36cb3875d5c"
SESSION = "9d0f18c2e0cc0a6622ece38f3549007752e69f454483a6fa23947d656b666e91"
QA = "4954f40af5eb5f5012d38a9934002f7f33292a5ad1083cdca138c26927c49238"
CYCLE = ["needs_grader", "installed", "ready", "passed", "unavailable"]
SOURCE = "tests/isolated/check_setup_first_class.py"
SUMS = "docs/testing/assets/compact62/SHA256SUMS"


def approved():
    listing = unit.checked(INPUTS, FRESH.INPUT_PIN)
    return {line[66:]: line[:64] for line in listing.decode().splitlines()}


def focus(source):
    """Keep the reviewed first-install and HTTPS checks. Replace the detached-restore tail only."""
    _require(sha256(source).hexdigest() == approved()[SOURCE], CHECK)
    split = b"        if operations:\n            old_ide = prior_ide(trial, web, api)\n"
    _require(source.count(split) == 1, CHECK)
    body = source.split(split)[0]
    anchor = b"DOCKER_HOST=local_docker(),"
    _require(body.count(anchor) == 1, CHECK)
    body = body.replace(anchor, anchor + b' DOCKER_CONFIG=os.environ["DOCKER_CONFIG"],')
    body += b"""
    assert len(routes) == 1 and operations.status_sequence == ["stopped", "https", "ready"]
    assert env["DOCKER_HOST"] == "unix:///run/autograde-grader/docker.sock"
    check_ports()
    restart_engine(root)
    assert not run("status")["running"]
    with running():
        current = verify_recovered(trial, web, api)
        assert current[1] == 60 and current[0] not in (trial.first, trial.final)
    assert len(routes) == 2 and operations.status_sequence == ["stopped", "https", "ready"] * 2
    check_ports()
"""
    compile(body, "engine_portal83_trial.py", "exec")
    return body


def fixtures(media):
    """Five offline QA wheels and pinned QA scripts. Only the shipped standard ZIP is installed."""
    pins = approved()
    files = dict(islice(FRESH.inventory(media), 5))
    _require(len(files) == 5 and all(k.startswith("qa-cache/wheels/") and k.endswith(".whl") for k in files), CHECK)
    files[SUMS] = unit.checked(ROOT / SUMS, pins[SUMS])
    files.update(FRESH._fixtures())
    _require(all(sha256(data).hexdigest() == pins[k] for k, data in files.items()), CHECK)
    files.pop("fast_update_trial")
    files["tests/isolated/engine_portal83_trial.py"] = focus(files[SOURCE])
    files["tests/isolated/engine_portal83_session.py"] = unit.checked(HERE / "engine_portal83_session.py", SESSION)
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, body in sorted(files.items()):
            _require(not Path(name).is_absolute() and ".." not in Path(name).parts and not name.startswith("media/"), CHECK)
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(body), 0o600
            archive.addfile(item, BytesIO(body))
    return stream.getvalue()


def programs():
    sources = unit.template()
    # Only the disposable root disk, controller entry point and outer harness wait change.
    # No product, image, server or grader limit is modified.
    sources["assemble"] = sources["assemble"].replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img")
    end = b"mke2fs -t ext4 "
    _require(sources["assemble"].count(end) == 1, CHECK)
    sources["assemble"] = sources["assemble"].replace(end,
        b"install -m 644 /helpers/engine-portal83.py /helpers/portal83.tar root/opt/\n" + end)
    sources["engine-unit83.service"] = unit.RUNNER.replace(
        b"/opt/engine-unit83.py", b"/opt/engine-portal83.py").replace(b"TimeoutStartSec=600", b"TimeoutStartSec=1800")
    code = unit.checked(HERE / "engine_portal83_guest.py", TRANSPORT)
    _require(code.count(b"FIXTURE_SHA = None") == 1, CHECK)
    code = code.replace(b"FIXTURE_SHA = None", b"FIXTURE_SHA = " + repr(QA).encode())
    compile(code, "engine-portal83.py", "exec")
    sources["engine-portal83.py"] = code
    unit.checked(HERE / "engine_portal83_session.py", SESSION)
    return sources


def profile():
    return dict(inputs=unit.PINS, qa_sha256=QA, release="R10.49.62", edition="standard",
                pid1="systemd", systemd=255, ubuntu="24.04", cpu="arm64", docker="29.1.3",
                operator_uid=1000, docker_group=False, node="v26.15.1", engine_starts=2, engine_clean_stops=2,
                engine_status=["unavailable"] + CYCLE * 2, statuses_per_start=["stopped", "https", "ready"],
                engine_image_sha256=unit.profile()["image_sha256"], private_mount=True, mount_bytes=1536 << 20,
                managed_case_events_on_both_engines=True, residual_mounts=0, orphan_containers=0,
                portal_clean_stops=2, portal_starts=2, mfa=True, network_interfaces=["lo"],
                sqlite_same_inode_and_digest_during_engine_restart=True, setup_installations=1, student_claims=2,
                scores=[60, 100, 60], previous_best=[60, 100], existing_scores_after_restart=[100, 60],
                history_source_hashes_verified=3, logout_verified=True)


def events(digest):
    start = ["started", *CYCLE[:-1]]
    stop = ["managed-grading", "stopped", "unavailable"]
    items = ["isolated", "unavailable", *start, "setup", "first-clean", *stop, *start,
             "state-intact", "second-clean", *stop, "receipt " + digest]
    return [("[PORTAL83] " if item in {"setup", "first-clean", "state-intact", "second-clean"}
             else "[UNIT83] ") + item for item in items]


def receipt(disk, serial):
    expected = profile()
    data = json.dumps(expected, separators=(",", ":"), sort_keys=True).encode()
    _require(disk == (unit.HEADER.ljust(512, b"\0") + data).ljust(unit.DISK_SIZE, b"\0"), CHECK)
    lines = serial.decode().splitlines()
    _require(lines[-2:] == ["VZ OK", "STOP"] and "HALT" not in lines
             and [s for s in lines if "[UNIT83]" in s or "[PORTAL83]" in s] == events(sha256(data).hexdigest()), CHECK)
    return dict(release="R10.49.62", target="ubuntu-arm64", edition="standard", synthetic=True,
                production_approved=False, field_acceptance=False, virtual_machine=True, physical_hardware_verified=False,
                performance_measured=False, graphical_ide_tested=False, browser_tested=False, detached_restore=False,
                passed=True, observed=expected, guest_log_sha256=sha256(serial).hexdigest(),
                report_disk_sha256=sha256(disk).hexdigest(), qa_manifest_sha256=FRESH.INPUT_PIN,
                vm_scripts={k: sha256(v).hexdigest() for k, v in programs().items()})


def collect(home):
    return receipt(_read(home / "report.raw", unit.DISK_SIZE), _read(home / "guest.log", 256 << 10))


def verify(home, *, replay=False):
    def read(name):
        return json.loads(_read(home / name, 32 << 10), object_pairs_hook=_unique)

    report = read("summary.json")
    if replay:
        payload = json.dumps(profile(), separators=(",", ":"), sort_keys=True).encode()
        serial = read("console.json")
        _require(type(serial) is str, CHECK)
        observed = receipt((unit.HEADER.ljust(512, b"\0") + payload).ljust(unit.DISK_SIZE, b"\0"), serial.encode())
    else:
        unit.base.run.x86_host.private(home)
        _require({p.name for p in home.iterdir()} == {"report.raw", "guest.log", "verified.json", "summary.json"}, CHECK)
        observed = collect(home)
    _require(type(report) is dict and type(report.get("temporary_file_bytes")) is int
             and report["temporary_file_bytes"] > 16 << 30, CHECK)
    observed.update(temporary_file_bytes=report["temporary_file_bytes"])
    if not replay:
        _require(json.dumps(read("verified.json"), sort_keys=True) == json.dumps(observed, sort_keys=True), CHECK)
    observed.update(scratch_removed=True)
    _require(json.dumps(report, sort_keys=True) == json.dumps(observed, sort_keys=True), CHECK)
    return report


def exercise(home, node, media, tool):
    _require(home.parent == AREA and home.name not in (".", "..") and node.resolve(strict=True) == node and node.is_file()
             and media.resolve(strict=True) == media and media.is_dir(), CHECK)
    unit.base.run.x86_host.private(AREA)
    unit.base.precheck(AREA)
    inputs = unit.materials(tool)
    sources = programs()
    qa = fixtures(media)
    _require(sha256(qa).hexdigest() == QA, CHECK)
    with qa_run.attempt(home, media) as (scratch, report):
        print("Preparing single-use Ubuntu 24.04 guest", flush=True)
        work = unit.boot_inputs(scratch, dict(sources, **{"portal83.tar": qa}), node)
        unit.stage(media, work, inputs)
        print("Booting offline systemd classroom guest", flush=True)
        with (home / "guest.log").open("xb") as console:
            subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=console,
                           stderr=subprocess.STDOUT, timeout=1920, check=True)
        _write(home / "report.raw", _read(work / "report.raw", unit.DISK_SIZE))
        result = collect(home)
        _require(unit.materials(tool) == inputs and sources == programs() and fixtures(media) == qa
                 and unit.release.build(media, scratch / "grade", "ubuntu-arm64", "standard", check=True)["verified"]
                 and collect(home) == result, CHECK)
        size = sum(p.stat().st_size for p in scratch.rglob("*") if not p.is_symlink() and p.is_file())
        _require(size > 16 << 30, CHECK)
        report.update(result, temporary_file_bytes=size)
    return verify(home)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--engine", type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Read a finished private trial")
    mode.add_argument("--replay", action="store_true", help="Read a compact archived trial")
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    launch = (args.node, args.media, args.engine)
    if args.verify or args.replay:
        _require(not any(launch), CHECK)
        result = verify(args.home, replay=args.replay)
    else:
        _require(all(launch), "Provide --node, --media and --engine for a new isolated QA deployment")
        result = exercise(args.home, *launch)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
