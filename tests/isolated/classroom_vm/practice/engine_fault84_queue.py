"""Observe both isolated .62 engine faults with the pinned read-only Queue CLI.

Run HOME --media ORIGINALS --node NODE_TGZ --engine ENGINE_PYZ --queue QUEUE_PYZ.
Only a new dedicated guest is eligible. --verify and --replay are read-only.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
original = sys.path[:]
sys.path.insert(0, str(HERE.parent))
try:
    from practice import engine_fault84 as fault
    from practice.engine_fault84 import (
        AREA, QA, ROOT, _cli_path, _read, _require, _unique, _write, disk_image, fixtures, qa_run, unit,
    )
finally:
    sys.path[:] = original


CHECK = "Review the dedicated interrupted queue observation"
QUEUE = "Autograde-Queue-R10.49.62.pyz"
PIN = "9536b31dfffa4f48537195157514b532cd703a95a48b825e9709225ae5551280"
TRANSPORT = "589da1dc533c20893026eca7134bc8de2e9286c68427da074a9a58aa97de02e0"
STAGES = ("offline", "running")


def observer(path):
    _require(path.name == QUEUE, CHECK)
    return unit.checked(path, PIN, 64 << 10)


def programs():
    sources = fault.programs()
    guest = unit.checked(HERE / "engine_fault84_queue_guest.py", TRANSPORT)
    _require(guest.count(b"QUEUE_SHA = None") == 1, CHECK)
    guest = guest.replace(b"QUEUE_SHA = None", b"QUEUE_SHA = " + repr(PIN).encode())
    compile(guest, "engine-queue84.py", "exec")
    sources["engine-queue84.py"] = guest

    def replace(name, old, new):
        _require(sources[name].count(old) == 1, CHECK)
        sources[name] = sources[name].replace(old, new)

    entry = b"/helpers/engine-fault84.py"
    replace("assemble", entry, entry + b" /helpers/engine-queue84.py /helpers/" + QUEUE.encode())
    replace("engine-unit83.service", b"/opt/engine-fault84.py", b"/opt/engine-queue84.py")
    # This extra gate in the disposable QA student keeps the portal alive after the last
    # score is verified. Neither product code nor any receipt/regrade checks change.
    command = b"exec checks/bin/python -IB tests/isolated/engine_portal83_session.py"
    wait = b"""sed -i '/^    signal(mode + "-recovered")$/a\\    expect("observed")' tests/isolated/engine_portal83_session.py\n"""
    replace("engine-portal83.py", command, wait + command)
    compile(sources["engine-portal83.py"], "engine-portal83.py", "exec")
    return sources


def receipt(disk, serial):
    report = fault.receipt(disk, serial)
    lines = iter(serial.decode().splitlines())
    streams = {}
    total = 0

    def next_line():
        return next(lines, "")

    def need_line(value):
        _require(next_line() == value, CHECK)

    plan = iter(fault.events())
    for stage in STAGES:
        samples = []

        def sample():
            row = next_line()
            prefix = f"[QUEUE84] {stage} {len(samples)+1} "
            _require(row.startswith(prefix) and len(samples) < 62, CHECK)
            samples.append(row[len(prefix):])
            return samples[-1]

        def through(boundary):
            for marker in plan:
                need_line(marker)
                if marker == boundary:
                    return
            raise ValueError(CHECK)

        through(f"[FAULT84] {stage}-interrupted")
        _require(sample() in {"engine offline", "engine unknown"}, CHECK)
        through("[UNIT83] passed")
        while (item := sample()) != "interrupted ready":
            _require(item in {"engine offline", "engine needs_grader", "engine unknown"}, CHECK)
        through(f"[FAULT84] {stage}-recovered")
        while (item := sample()) != "resolved ready":
            _require(item in {"interrupted ready", "waiting ready"}, CHECK)
        need_line(f"[QUEUE84] {stage} complete {len(samples)}")
        streams[stage] = dict(samples=samples, code="resolved", engine="ready", cli_exit=0, scope="site",
                              counts=dict(waiting=0, running=0, latest=0, older=0, blocked=0, other_failures=0),
                              follow=dict(tracked=1, completed=1, published=1, held=0, unresolved=0))
        total += len(samples)
    for line in (*plan, "[UNIT83] receipt " + disk_image()[1], "VZ OK", "STOP"):
        need_line(line)
    _require(not list(lines), CHECK)
    report.update(vm_scripts={k: sha256(v).hexdigest() for k, v in programs().items()},
                  queue=dict(sha256=PIN, watches=streams, total_samples=total, watch_seconds_limit=300))
    return report


def failure(serial):
    row = fault.failure(serial)
    pattern = (r"\[QUEUE84\] (?:offline|running) (?:[1-9][0-9]? (?:engine|waiting|resolved|interrupted) "
               r"(?:offline|ready|needs_grader|unknown)|complete [1-9][0-9]?|rejected "
               r"(?:database|mismatch|internal|configuration|installation|stopped|changed|attention|"
               r"cancelled|interrupted|engine|quiet|waiting|resolved|busy|limit))")
    row["observer"] = [s for s in serial.decode(errors="replace").splitlines() if re.fullmatch(pattern, s)]
    return row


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


def exercise(home, node, media, tool, queue):
    _require(home.parent == AREA and home.name not in (".", "..") and node.resolve(strict=True) == node and node.is_file()
             and media.resolve(strict=True) == media and media.is_dir(), CHECK)
    unit.base.run.x86_host.private(AREA)
    unit.base.precheck(AREA)
    cli = observer(queue)
    inputs = unit.materials(tool)
    sources = programs()
    qa = fixtures(media)
    _require(sha256(qa).hexdigest() == QA, CHECK)
    with qa_run.attempt(home, media) as (scratch, report):
        print("Preparing single-use Ubuntu 24.04 guest", flush=True)
        work = unit.boot_inputs(scratch, dict(sources, **{"portal83.tar": qa, QUEUE: cli}), node)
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
        _require(observer(queue) == cli and unit.materials(tool) == inputs and sources == programs() and fixtures(media) == qa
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
    parser.add_argument("--queue", type=_cli_path)
    parser.add_argument("--engine", type=_cli_path)
    parser.add_argument("--node", type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    launch = (args.node, args.media, args.engine, args.queue)
    if args.verify or args.replay:
        _require(not any(launch), CHECK)
        result = verify(args.home, replay=args.replay)
    else:
        _require(all(launch), "Provide --node, --media, --engine and --queue for a new isolated QA deployment")
        result = exercise(args.home, *launch)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
