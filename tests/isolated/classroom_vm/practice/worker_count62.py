"""Private 4–8–8–4 worker study, never field acceptance or a production configuration.

Measures one offline 8-vCPU Ubuntu guest. Only the four fresh Google runs
inside it differ in worker count. CPU and memory cover the entire child
invocation, including installation. Submission timings use the trial clock.
"""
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

from practice import station62 as vm
from practice import worker_count62_review as review
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

DRIVER = "6df4ef144923c78643d09b3a440bf37df73e8125ee905d57d2ea899dd70cd954"
CHILD = "7785c4a95b93905cdab0f931bbd0d703b03b182303477effd1fb453299fdf084"
SEQUENCE = (4, 8, 8, 4)
INVALID = "Check the original offline worker-study trial"
TRACE = "Check guest resource measurements"
MAX = 1 << 20


def inputs(media, checker):
    yield vm.TOOL, vm.arm.checked(checker / vm.TOOL, vm.TOOL_PIN, 24 << 20)
    classroom = vm.fresh.package("google")
    archive = BytesIO()
    vm.fresh.build.common.serialize(vm.fresh.build.assemble(media, vm.TARGET, "google"), archive)
    blob = archive.getvalue()
    _require(classroom["sha256"] == sha256(blob).hexdigest() == review.CLASSROOM
             and len(blob) == classroom["size"], "Use the issued .62 Google classroom")
    yield classroom["name"], blob
    yield "worker_count62_child.py", vm.arm.checked(HERE.parents[1] / "worker_count62_child.py", CHILD, 64 << 10)
    yield "fast_update_trial", vm.arm.checked(HERE / "worker_count62.sh", DRIVER, 8192)


def stage(media, checker, home=None):
    def write(package=None):
        def add(key, data):
            if package:
                entry = tarfile.TarInfo(key)
                entry.size, entry.mode = len(data), 0o600
                package.addfile(entry, BytesIO(data))

        pins = {}
        for name, data in inputs(media, checker):
            pins[name] = sha256(data).hexdigest()
            add(name, data)
        listing = vm.run.sums(pins)
        add("SHA256SUMS", listing)
        return listing

    if home is None:
        return write()
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as package:
        listing = write(package)
    receive._write(home / "staged.sha256", listing)
    return listing


def resources(trace, index, workers):
    """Summarize monotonic guest samples. PSI may be unavailable in the guest kernel."""
    _require(type(trace) is dict and set(trace) == {"cpu_count", "memory_total_kib", "interval_ms", "rows"}
             and trace["cpu_count"] == 8 and trace["interval_ms"] == 1000
             and type(trace["cpu_count"]) is type(trace["interval_ms"]) is int, TRACE)
    total, rows = trace["memory_total_kib"], trace["rows"]
    _require(type(total) is int and 6 << 20 <= total <= 8 << 20
             and type(rows) is list and 2 <= len(rows) <= 3602, TRACE)
    previous = None
    for i, row in enumerate(rows):
        _require(type(row) is list and len(row) == 10 and all(
            (j >= 7 and v is None) or (type(v) is int and 0 <= v < 1 << 63)
            for j, v in enumerate(row)), TRACE)
        _require(0 < row[4] <= total and row[1] >= row[2] + row[3] and row[6] == 0, TRACE)
        if previous:
            gap = row[0] - previous[0]
            _require((0 if i == len(rows) - 1 else 950) <= gap <= 20000 and row[1] >= previous[1]
                     and row[2] >= previous[2], TRACE)
            for j in range(7, 10):
                _require((previous[j] is None) == (row[j] is None)
                         and (row[j] is None or row[j] >= previous[j]), TRACE)
        previous = row

    def delta(n):
        return None if rows[0][n] is None else rows[-1][n] - rows[0][n]

    ticks, idle, io, elapsed = delta(1), delta(2), delta(3), delta(0)
    _require(0 < elapsed <= 3600000 and 0 < ticks and 0 <= io <= ticks - idle, TRACE)
    return dict(index=index, workers=workers, cpu_count=8, memory_total_kib=total, interval_ms=1000,
                start_monotonic_ms=rows[0][0], end_monotonic_ms=rows[-1][0], duration_ms=elapsed,
                samples=len(rows), memory_available_min_kib=min(r[4] for r in rows),
                memory_available_start_kib=rows[0][4], memory_available_end_kib=rows[-1][4],
                peak_runnable=max(r[5] for r in rows), cpu_busy_pct=round((ticks - idle - io) * 100 / ticks, 3),
                cpu_iowait_pct=round(io * 100 / ticks, 3), cpu_pressure_some_us=delta(7),
                memory_pressure_some_us=delta(8), memory_pressure_full_us=delta(9), oom_kills=0)


def encode(row):
    return (json.dumps(row, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()


def collect(home, listing, *, progress=None):
    """Validate a closed prefix for observation, or the entire halted guest for publication."""
    vm.run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == listing and review.SEQUENCE == SEQUENCE, INVALID)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    raw = _read(home / "report.raw", vm.run.DISK_SIZE)
    _require(len(raw) == vm.run.DISK_SIZE and raw[:10].isdigit()
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith("Python 3.12.") for s in lines)
             and "v26.15.1" in lines and "linux/arm64" in lines and "HALT" not in lines, INVALID)
    if progress is not None:
        _require(type(progress) is int and 1 <= progress <= len(SEQUENCE), INVALID)
        marker = "END " + review.FILES[progress - 1]
        _require(lines.count(marker) == 1, "Waiting for " + marker)
        lines = lines[:lines.index(marker) + 1]

    events = [line[66:] + ": OK" for line in listing.decode().splitlines()] + ["OFFLINE ARM64 8CPU"]
    slot, end = 1, 10

    def take(name):
        nonlocal slot, end
        pos = slot * vm.run.SLOT
        blob = raw[pos:pos + vm.run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:pos]) and 0 < len(blob) < vm.run.SLOT, INVALID)
        end = pos + len(blob)
        slot += 1
        with GzipFile(fileobj=BytesIO(b64decode(blob, validate=True))) as stream:
            data = stream.read(MAX + 1)
        _require(0 < len(data) <= MAX, INVALID)
        events.extend([f"{sha256(data).hexdigest()}  {name}", f"{sha256(blob).hexdigest()}  {name}.gz.b64"])
        return data, json.loads(data, object_pairs_hook=_unique)

    statuses = [s for s in lines if s.lstrip().startswith("{")]
    count = progress or len(SEQUENCE)
    _require(len(statuses) == count, INVALID)
    outputs, last = {}, -1
    for i, workers in enumerate(SEQUENCE[:count], start=1):
        stem = f"{i:02d}-w{workers}"
        status = statuses[i - 1]
        reply = json.loads(status, object_pairs_hook=_unique)
        _require(reply == dict(ok=True, code="measured") and reply["ok"] is True, INVALID)
        events.extend(["START " + stem, status])
        payload, row = take(stem + ".json")
        review.validate(row, workers)
        _, trace = take(stem + ".trace.json")
        measured = resources(trace, i, workers)
        _require(last <= measured["start_monotonic_ms"]
                 and measured["duration_ms"] + 100 >= row["capacity"]["elapsed_seconds"] * 1000, TRACE)
        last = measured["end_monotonic_ms"]
        outputs[stem + ".json"] = payload
        outputs[stem + ".resources.json"] = encode(measured)
        events.append("END " + stem)
    if progress is None:
        _require(lines[-2:] == ["VZ OK", "STOP"] and not any(raw[end:]) and slot == 9
                 and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
                 INVALID)
        events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    observed = [s for s in lines if s in events or s.startswith(("OFFLINE ", "START ", "END ", "[VM] trial result "))
                or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")]
    _require(events == observed, INVALID)
    return outputs


def verify(home, listing, *, publish=False):
    outputs = collect(home, listing)
    reports = home / "observations"
    if publish:
        reports.mkdir(mode=0o700)
        for name, contents in outputs.items():
            receive._write(reports / name, contents)
    vm.run.x86_host.private(reports)
    _require(set(outputs) == {p.name for p in reports.iterdir()}
             and all(_read(reports / k, MAX) == v for k, v in outputs.items()), INVALID)
    summary = review.summarize(reports)
    _require(summary["sequence"] == SEQUENCE and summary["field_acceptance"] is False
             and summary["production_approved"] is False, INVALID)
    return dict(release="R10.49.62", target=vm.TARGET, sequence=list(SEQUENCE), measurements_verified=True,
                virtual_machine=True, synthetic=True, physical_hardware_verified=False,
                external_google_account_tested=False, production_approved=False, field_acceptance=False,
                inputs_sha256=sha256(listing).hexdigest(),
                guest_log_sha256=sha256(_read(home / "guest.log", 256 << 10)).hexdigest(),
                report_disk_sha256=sha256(_read(home / "report.raw", vm.run.DISK_SIZE)).hexdigest(),
                observations={k: sha256(v).hexdigest() for k, v in outputs.items()})


def recheck(home, media, checker):
    vm.run.x86_host.private(home)
    _require(not any(os.path.lexists(home / k) for k in (*vm.run.ASSETS, "input.tar")), "Incomplete cleanup")
    return verify(home, stage(media, checker))


def run_guest(home, media, checker, base):
    vm.run.x86_host.private(base)
    listing = stage(media, checker, home)
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        saved = {"input.tar": vm.arm._image_identity(fd, "input.tar")}

        def staged():
            saved.update({name: vm.arm._image_identity(fd, name) for name in vm.run.ASSETS})

        print(f"Offline worker study. See {home / 'guest.log'}", flush=True)
        vm.run.boot_arm(base, home, on_staged=staged)
        result = verify(home, listing, publish=True)
        _require(listing == stage(media, checker) and verify(home, listing) == result, INVALID)
        size = sum(entry[2] for entry in saved.values())
        vm.arm._release_clone(home, fd, saved)
        return result, size
    finally:
        os.close(fd)


def fresh_guest(home, media, checker, node):
    _require(node.is_file() and node.resolve(strict=True) == node, "Use the pinned Linux Node archive")
    initial = stage(media, checker)
    with qa_run.attempt(home, media) as (scratch, report):
        base = scratch / "base"
        vm.plan._command("practice/prepare.py", "arm64", base, "--node", node)
        original = vm.plan.inventory(scratch)
        guest = home / "guest"
        result, size = run_guest(guest, media, checker, base)
        _require(stage(media, checker) == initial and recheck(guest, media, checker) == result
                 and vm.plan.inventory(scratch) == original, INVALID)
        # The scratch lifecycle requires a separate test-pass flag. This is
        # strictly a VM measurement, never field or production approval.
        report.update(result, passed=True, clone_and_input_bytes=size, base_bytes=original[1],
                      temporary_file_bytes=size + original[1])
    return result


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--checker", type=_cli_path, required=True)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--base", type=_cli_path, help="Prepare a clone. Keep the supplied original")
    operation.add_argument("--node", type=_cli_path, help="Build and retire a new base. Guest is HOME/guest")
    operation.add_argument("--progress", type=int, choices=range(1, 5), help="Read only the first N completed runs")
    operation.add_argument("--verify", action="store_true", help="Recheck halted guest outputs without booting")
    args = parser.parse_args()
    home, media, checker = args.home, args.media, args.checker
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    _require(home.parent.resolve(strict=True) == home.parent and media.resolve(strict=True) == media
             and checker.resolve(strict=True) == checker and not home.is_relative_to(media)
             and not home.is_relative_to(checker), "Use private physical directories outside delivery media")
    if args.progress:
        outputs = collect(home, stage(media, checker), progress=args.progress)
        rows = []
        for name in review.FILES[:args.progress]:
            row = json.loads(outputs[name + ".json"])
            rows.append(dict(file=name, waves=review.measurements(row),
                             resources=json.loads(outputs[name + ".resources.json"])))
        result = dict(complete=False, observations=rows, field_acceptance=False, production_approved=False)
    elif args.verify:
        result = recheck(home, media, checker)
    else:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Use Apple Silicon")
        if args.node:
            result = fresh_guest(home, media, checker, args.node)
        else:
            _require(not home.is_relative_to(args.base), "Use an idle original outside the guest")
            result, size = run_guest(home, media, checker, args.base)
            result.update(clone_and_input_bytes=size)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
