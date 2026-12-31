"""Time single-use Docker cases in a dedicated, networkless .62 development VM only."""
from argparse import ArgumentParser
from base64 import b64decode
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT), str(HERE.parent)]

from practice import storage81 as base_vm
from practice import worker_count62 as worker
from practice import worker_count62_review as review
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

vm = worker.vm
run = vm.run
INVALID = "Check the original lifecycle-study guest"


def boot_sources():
    # A fresh ext4 disk and default persistent Docker root. No daemon
    # diagnostics, system identity or Docker settings enter the serial log.
    template = {key: vm.arm.checked(HERE.parent / key, pin, 16384) for key, pin in base_vm.PIN.items()}
    template["ag-init"] = template["ag-init"].replace(
        b"tail -4 /var/log/engine\n", b"").replace(b"\nid\n", b"\n")
    template["assemble"] = template["assemble"].replace(b"truncate -s 10G root.img", b"truncate -s 16G root.img")
    template["ag-trial"] = run.GUEST.encode()
    return template


def prepare(base, node):
    base_vm.precheck(base.parent)
    _require(node.is_file() and node.resolve(strict=True) == node
             and not os.path.lexists(base) and base.parent.resolve(strict=True) == base.parent,
             "Use new physical VM paths")
    template = boot_sources()
    vm.plan._command("fast_update.py", "prepare", base)
    for key, data in template.items():
        path = base / "classroom_vm" / key
        expected = run.GUEST.encode() if key == "ag-trial" else vm.arm.checked(HERE.parent / key, base_vm.PIN[key], 16384)
        _require(_read(path, 16384) == expected, INVALID)
        if data != expected:
            path.write_bytes(data)
    _require(all(_read(base / "classroom_vm" / k, 32 << 10) == v for k, v in template.items()), INVALID)
    folder = Path(subprocess.check_output(
        ["/bin/bash", base / "classroom_vm/prepare.sh", node, base], text=True).strip())
    _require(folder.parent == base and (folder / "boot").is_file(), INVALID)
    receive._write(base / "path", (str(folder) + "\n").encode())
    return folder

GUEST = "0329d37d78523418aaf5236104a23567b16543373f158878e4c376d2bab13854"
PHASES = ("create_to_start", "start_to_die", "die_to_destroy")


def qa_observer(source):
    """Time calls in a copy of the load client. The server wheel and station stay intact."""
    before = b'    with patch.object(client, "json", profile):'
    _require(sha256(source).hexdigest() == worker.CHILD and source.count(before) == 1, INVALID)
    replacement = b'''    import time
    setup = client.set_up_modules
    marks = []
    def watch(call, *, terminal=False):
        def observed(*args, **kwargs):
            marks.append(time.time_ns())
            output = call(*args, **kwargs)
            marks.append(time.time_ns())
            if terminal:
                require(len(marks) == 6, "trial")
                with Path(__file__).with_name("wave.clock").open("x") as clock:
                    json.dump(marks, clock)
            return output
        return observed
    def install_clock():
        setup()
        client.clients._wave = watch(client.clients._wave)
        client.institution._table_draft = watch(client.institution._table_draft, terminal=True)
    with patch.object(client, "json", profile), patch.object(client, "set_up_modules", install_clock):'''
    result = source.replace(before, replacement)
    compile(result, "lifecycle82_child.py", "exec")
    return result


def driver(original):
    _require(sha256(original).hexdigest() == worker.DRIVER, INVALID)
    body = base_vm.driver(original)
    begin, tail = body.split(b"name=${STORAGE81_ROUND:?}\n")
    body = begin.replace(b"four fresh Google classrooms", b"one fresh Google classroom")
    body += b"name=01-disk\nslot=1\n" + tail.split(b"esac\n", 1)[1]
    body = body.replace(b'"worker_count62_child.py"', b'"lifecycle82_guest.py"')
    body += b'''    deliver durations.json
    test "$slot" = 4
    sync
    echo FINISHED
'''
    _require(b"STORAGE81_ROUND" not in body and body.count(b'lifecycle82_guest.py') == 1
             and b'--workers 8' in body, INVALID)
    return body


def stage(media, checker, home=None):
    def write(archive=None):
        def add(name, data):
            if archive is not None:
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o600
                archive.addfile(entry, BytesIO(data))
            pins[name] = sha256(data).hexdigest()

        pins = {}
        for key, data in worker.inputs(media, checker):
            if key == "worker_count62_child.py":
                key, data = "lifecycle82_child.py", qa_observer(data)
            elif key == "fast_update_trial":
                data = driver(data)
            add(key, data)
        collector = vm.arm.checked(HERE / "lifecycle82_guest.py", GUEST, 32 << 10)
        compile(collector, "lifecycle82_guest.py", "exec")
        add("lifecycle82_guest.py", collector)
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


def details(groups):
    expected = {"setup": 40, "first": 200, "final": 200, "follow_up": 4}
    _require(type(groups) is dict and groups.keys() == expected.keys(), INVALID)
    for name, rows in groups.items():
        _require(type(rows) is list and (40 <= len(rows) <= 200 if name == "setup" else len(rows) == expected[name])
                 and all(type(r) is list and len(r) == 3
                         and all(type(t) is int and 0 < t < 120_000_000_000 for t in r) for r in rows)
                 and sorted(rows) == rows, INVALID)

    def profile(rows):
        values = {phase: sorted(r[i] for r in rows) for i, phase in enumerate(PHASES)}
        values["create_to_destroy"] = sorted(sum(r) for r in rows)
        total = sum(values["create_to_destroy"])
        n = len(rows)
        return dict(cases=n, phases={phase: dict(
            mean_ms=round(sum(seq) / n / 1e6, 4), p50_ms=round(seq[(50*n-1)//100]/1e6, 4),
            p95_ms=round(seq[(95*n-1)//100]/1e6, 4), max_ms=round(seq[-1]/1e6, 4),
            summed_seconds=round(sum(seq)/1e9, 6), share_pct=round(sum(seq)*100/total, 4))
            for phase, seq in values.items()})
    return dict(setup=profile(groups["setup"]), first=profile(groups["first"]),
                final=profile(groups["final"]), follow_up=profile(groups["follow_up"]),
                students=profile(groups["first"] + groups["final"]))


def summary(row, resources, groups):
    review.validate(row, 8)
    review.check_resources(resources, 1, 8, row["capacity"]["elapsed_seconds"], None)
    return dict(release="R10.49.62", target=vm.TARGET, workers=8, students=40, vcpus=8, memory_gib=8,
                virtual_machine=True, production_approved=False, field_acceptance=False, synthetic=True,
                physical_hardware_verified=False, external_google_account_tested=False, edition="google",
                stages=details(groups), performance=review.measurements(row),
                previous_verified=row["capacity"]["metrics"]["previous_verified"],
                verified_latest=row["capacity"]["restore"]["verified_latest"],
                portal_results=row["capacity"]["metrics"]["portal_results"],
                retries=row["capacity"]["metrics"]["retries"],
                docker_persistent_ext4=True, orphan_containers=0, cpu_busy_pct=resources["cpu_busy_pct"],
                io_wait_pct=resources["cpu_iowait_pct"], memory_available_min_kib=resources["memory_available_min_kib"],
                notes=["One run on a shared host. Concurrent work may affect timings.",
                       "Managed cases only. Setup includes readiness, published examples, two dry runs and a cafe draft.",
                       "Follow-up is a separate instructor draft validation after both student submissions.",
                       "Per-case durations in ns. The event window excludes creation before create and client wait after destroy.",
                       "Each case has one create, start, successful driver exit and destroy. Student scores are checked separately.",
                       "Shares are calculated from summed per-container intervals. Overlapping intervals are not wall time.",
                       "Start to die includes supervisor and runtime overhead. P50 and P95 use nearest rank."])


def summarize(path):
    def read(name):
        return json.loads(_read(path / name, worker.MAX), object_pairs_hook=_unique)
    return summary(read("capacity.json"), read("resources.json"), read("durations.json"))


def collect(home, listing):
    run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == listing, INVALID)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    raw = _read(home / "report.raw", run.DISK_SIZE)
    _require(len(raw) == run.DISK_SIZE and raw[:10].isdigit()
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and any(s.startswith("Python 3.12.") for s in lines)
             and "v26.15.1" in lines and "linux/arm64" in lines and "HALT" not in lines
             and lines[-2:] == ["VZ OK", "STOP"]
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines), INVALID)
    slot, end = 1, 10

    def take(name):
        nonlocal end, slot
        pos = slot * run.SLOT
        blob = raw[pos:pos + run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:pos]) and 0 < len(blob) < run.SLOT, INVALID)
        end = pos + len(blob)
        slot += 1
        with GzipFile(fileobj=BytesIO(b64decode(blob, validate=True))) as stream:
            data = stream.read(worker.MAX + 1)
        _require(0 < len(data) <= worker.MAX, INVALID)
        events.extend([f"{sha256(data).hexdigest()}  {name}", f"{sha256(blob).hexdigest()}  {name}.gz.b64"])
        return data, json.loads(data, object_pairs_hook=_unique)

    events = [line[66:] + ": OK" for line in listing.decode().splitlines()]
    events.extend(["OFFLINE ARM64 8CPU", "START 01-disk", '{"ok":true,"code":"measured"}'])
    count_slot = len(events)
    events.append(None)
    payload, row = take("01-disk.json")
    _, trace = take("01-disk.trace.json")
    events.append("END 01-disk")
    compact, groups = take("durations.json")
    measured = worker.resources(trace, 1, 8)
    report = summary(row, measured, groups)
    events[count_slot] = f'LIFECYCLES {len(groups["setup"])} 200 200 4'
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    observed = [s for s in lines if s in events or s.startswith((
        "{", "LIFECYCLE", "OFFLINE ", "START ", "END ", "[VM] trial result "))
        or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")]
    _require(observed == events and not any(raw[end:]), INVALID)
    return {"capacity.json": payload, "resources.json": worker.encode(measured),
            "durations.json": compact, "summary.json": worker.encode(report)}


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
    return dict(release="R10.49.62", target=vm.TARGET, classroom="google", workers=8, students=40,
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
    base_vm.precheck(home.parent)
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

        print(f"Offline lifecycle study. See {home / 'guest.log'}", flush=True)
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


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--checker", type=_cli_path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--base", type=_cli_path, help="Use a private base created by this script's prepare()")
    operation.add_argument("--node", type=_cli_path, help="Build and retire a new base. Guest is HOME/guest")
    operation.add_argument("--verify", action="store_true", help="Check the halted guest without booting")
    operation.add_argument("--summarize", action="store_true", help="Recompute the summary from the archived .62 measurements")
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
    if args.verify:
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
