"""Networkless, one-installation fault trial for the unchanged Ubuntu .62 course.

Run HOME --media ORIGINALS --node NODE_TGZ --engine ENGINE_PYZ from a regular
Apple Silicon user account with python3.12 -ISB. Verification starts no VM.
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
original = sys.path[:]
sys.path[:0] = [str(ROOT), str(HERE.parent)]
try:
    from practice import engine_portal83 as portal
    from scripts.delivery_signature.verify import _unique
    from scripts.institution_receiving.receive import _write
    from scripts.maintenance import qa_run
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original


unit = portal.unit
AREA = ROOT / "build/engine-fault84-arm"
CHECK = "Review the dedicated engine interruption trial"
TRANSPORT = "84df79767312eab102a42ccb094ad73f183025e0387b81b68c8ab671903f52e7"
SESSION = "f977b57fad63ddcf5ba2867702e3ce3e0735207fbf5d874412c2ef4d5dbe5787"
QA = "1aaaf5eb769a17a8aeee0d79824b206b85cc18a5465ec63293bcdc03f8f1fe2d"


def focus(source):
    body = portal.focus(source)
    anchor = b"    assert len(routes) == 1 and operations.status_sequence"
    _require(body.count(anchor) == 1, CHECK)
    result = body.split(anchor)[0] + b"""        exercise_faults(root, trial, web, api)
    assert len(routes) == 1 and operations.status_sequence == ["stopped", "https", "ready"]
    assert env["DOCKER_HOST"] == "unix:///run/autograde-grader/docker.sock"
    check_ports()
"""
    compile(result, "engine_fault84_trial.py", "exec")
    return result


def fixtures(media):
    raw = portal.fixtures(media)
    _require(sha256(raw).hexdigest() == portal.QA, CHECK)
    with tarfile.open(fileobj=BytesIO(raw), mode="r:") as previous:
        files = {item.name: previous.extractfile(item).read() for item in previous}
    files.pop("tests/isolated/engine_portal83_trial.py")
    files.pop("tests/isolated/engine_portal83_session.py")
    files["tests/isolated/engine_fault84_trial.py"] = focus(files[portal.SOURCE])
    files["tests/isolated/engine_fault84_session.py"] = unit.checked(HERE / "engine_fault84_session.py", SESSION)
    stream = BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, contents in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(contents), 0o600
            archive.addfile(entry, BytesIO(contents))
    return stream.getvalue()


def programs():
    sources = portal.programs()
    unit.checked(HERE / "engine_fault84_session.py", SESSION)
    guest = unit.checked(HERE / "engine_fault84_guest.py", TRANSPORT)
    _require(guest.count(b"FIXTURE_SHA = None") == 1, CHECK)
    guest = guest.replace(b"FIXTURE_SHA = None", b"FIXTURE_SHA = " + repr(QA).encode())
    compile(guest, "engine-fault84.py", "exec")
    sources["engine-fault84.py"] = guest
    sources["assemble"] = sources["assemble"].replace(
        b"/helpers/engine-portal83.py", b"/helpers/engine-portal83.py /helpers/engine-fault84.py")
    name = "engine-unit83.service"
    sources[name] = sources[name].replace(b"/opt/engine-portal83.py", b"/opt/engine-fault84.py")
    _require(b"/helpers/engine-fault84.py" in sources["assemble"] and b"/opt/engine-fault84.py" in sources[name], CHECK)
    return sources


def profile():
    return dict(inputs=unit.PINS, qa_sha256=QA, release="R10.49.62", edition="standard", pid1="systemd",
                systemd=255, ubuntu="24.04", cpu="arm64", docker="29.1.3", operator_uid=1000, docker_group=False,
                node="v26.15.1", engine_starts=3, engine_clean_stops=3, engine_status=["unavailable"] + portal.CYCLE * 3,
                engine_image_sha256=unit.profile()["image_sha256"], private_mount=True, mount_bytes=1536 << 20,
                residual_mounts=0, orphan_containers=0, portal_clean_stops=1, portal_starts=1, mfa=True,
                network_interfaces=["lo"], setup_installations=1, scores=[60, 100, 60, 60],
                formal_receipts=4, source_hashes_verified=4, logout_verified=True,
                faults=["engine_offline_before_upload", "engine_stop_while_managed_container_running"],
                interrupted_receipts=2, interrupted_status="infra_failed", failure_code="sandbox_execution_failed",
                while_interrupted=dict(upload_http=202, result_http=404, score=None, previous_best=100,
                                       student_interrupted=True, instructor_recovery_form=True, rows_with_grade=0),
                recovery=dict(request_http=303, instructor_requests=2, retries_per_receipt=1,
                              same_submission_id=True, same_receipt_record=True, same_received_at=True,
                              same_digest=True, score=60, previous_best=100, no_automatic_retry=True))


def events():
    start = ["started", *portal.CYCLE[:-1]]
    stop = ["managed-grading", "stopped", "unavailable"]
    items = ["isolated", "unavailable", *start, "setup", "baseline", "offline-ready", *stop, "offline-accepted",
             "offline-persisted", "offline-separate", "offline-interrupted", *start, "offline-requested",
             "offline-recovered", "running-ready", "running-accepted", "managed-running", *stop[1:],
             "running-persisted", "running-separate", "running-interrupted", *start, "running-requested",
             "running-recovered", "history", "clean", *stop]
    engine = {"isolated", "managed-running", *start, *stop}
    return [("[UNIT83] " if item in engine else "[FAULT84] ") + item for item in items]


def disk_image():
    payload = json.dumps(profile(), separators=(",", ":"), sort_keys=True).encode()
    return (unit.HEADER.ljust(512, b"\0") + payload).ljust(unit.DISK_SIZE, b"\0"), sha256(payload).hexdigest()


def receipt(disk, serial):
    expected, digest = disk_image()
    lines = serial.decode().splitlines()
    observed = [s for s in lines if "[UNIT83]" in s or "[FAULT84]" in s]
    _require(disk == expected and lines[-2:] == ["VZ OK", "STOP"] and "HALT" not in lines
             and observed == events() + ["[UNIT83] receipt " + digest], CHECK)
    return dict(release="R10.49.62", target="ubuntu-arm64", edition="standard", synthetic=True,
                production_approved=False, field_acceptance=False, virtual_machine=True, physical_hardware_verified=False,
                performance_measured=False, graphical_ide_tested=False, browser_tested=False,
                passed=True, observed=profile(), guest_log_sha256=sha256(serial).hexdigest(),
                report_disk_sha256=sha256(disk).hexdigest(), qa_manifest_sha256=portal.FRESH.INPUT_PIN,
                vm_scripts={k: sha256(v).hexdigest() for k, v in programs().items()})


def failure(serial):
    """Report only the validated prefix and fixed diagnostic types, never student content."""
    prefix, diagnostics = [], []
    plan = events()
    for line in serial.decode(errors="replace").splitlines():
        if line.startswith(("[FAULT84]", "[UNIT83]")):
            if not diagnostics and len(prefix) < len(plan) and line == plan[len(prefix)]:
                prefix.append(line)
            elif re.fullmatch(r"\[FAULT84\] (?:failure [a-zA-Z]{1,40} [0-9,:]{1,50}|unexpected "
                              r"(?:infra_failed|assessment_failed|published|failed|rejected|HTTP[0-9]{3}))"
                              r"|\[UNIT83\] failed [a-zA-Z]{1,40} line [0-9]{1,6}", line):
                diagnostics.append(line)
            else:
                diagnostics.append("unrecognized")
    return dict(passed=False, production_approved=False, guest_log_sha256=sha256(serial).hexdigest(),
                matched=prefix, diagnostics=diagnostics, next_expected=plan[len(prefix)] if len(prefix) < len(plan) else "receipt")


def collect(home):
    return receipt(_read(home / "report.raw", unit.DISK_SIZE), _read(home / "guest.log", 256 << 10))


def verify(home, *, replay=False):
    def read(name):
        return json.loads(_read(home / name, 32 << 10), object_pairs_hook=_unique)

    report = read("summary.json")
    if replay:
        serial = read("console.json")
        _require(type(serial) is str, CHECK)
        observed = receipt(disk_image()[0], serial.encode())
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
        print("Booting offline systemd fault guest", flush=True)
        try:
            with (home / "guest.log").open("xb") as console:
                subprocess.run(["./boot"], cwd=work, stdin=subprocess.DEVNULL, stdout=console,
                               stderr=subprocess.STDOUT, timeout=1920, check=True)
            _write(home / "report.raw", _read(work / "report.raw", unit.DISK_SIZE))
            result = collect(home)
        except (ValueError, subprocess.SubprocessError):
            info = failure(_read(home / "guest.log", 256 << 10))
            _write(home / "failure.json", (json.dumps(info, indent=2, sort_keys=True) + "\n").encode())
            raise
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
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--replay", action="store_true")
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
