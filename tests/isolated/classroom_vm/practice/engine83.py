"""Compare an opt-in launcher and a persistent control on a private, offline ARM64 VM."""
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

from practice import lifecycle82 as lifecycle
from practice import storage81 as base_vm
from practice import worker_count62 as worker
from practice import worker_count62_review as review
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

vm = worker.vm
run = vm.run
INVALID = "Check the original engine-study guest"


GUEST = "f49c3eabe6aa65eed2441b0019730d2f871e5112dd1ed17cf5403b42fdd3ba0f"


def boot_sources():
    helpers = {key: vm.arm.checked(HERE.parent / key, pin, 16384) for key, pin in base_vm.PIN.items()}
    source = vm.arm.checked(HERE / "engine83_guest.py", GUEST, 32 << 10)
    guard = vm.arm.checked(HERE / "storage81_guest.py", base_vm.GUEST, 32 << 10)
    # The minimal guest image has no checkout and no mounted host directories.
    # Embed the same reviewed observation functions into the private boot helper.
    embed = b"import types\nstorage = types.ModuleType('storage')\nexec(" + repr(guard).encode() + b", vars(storage))\n"
    source = source.replace(b"from practice import storage81_guest as storage\n", embed)
    compile(source, "private_boot", "exec")
    prefix, rest = helpers["ag-init"].split(b"dockerd -H ", 1)
    helpers["ag-init"] = prefix + b"""chgrp ubuntu /dev/vdb && chmod 660 /dev/vdb
chgrp ubuntu /dev/vdc && chmod 440 /dev/vdc
python3.12 -ISB - <<'ENGINE83'
""" + source + b"""
ENGINE83
echo "[VM] trial result $?"
""" + rest[rest.index(b"sleep 2; sync"):]
    helpers["prepare.sh"] = helpers["prepare.sh"].replace(
        b"    dockerd --version\n", b"    dockerd --version\n    command -v docker\n    command -v dockerd\n")
    helpers["assemble"] = b"".join(line for line in helpers["assemble"].splitlines(keepends=True)
                                   if not line.startswith(b"sed -i ")).replace(
                                       b"truncate -s 10G root.img", b"truncate -s 16G root.img")
    helpers["ag-trial"] = run.GUEST.encode()
    return helpers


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
    _require(all(_read(base / "classroom_vm" / k, 64 << 10) == v for k, v in template.items()), INVALID)
    folder = Path(subprocess.check_output(
        ["/bin/bash", base / "classroom_vm/prepare.sh", node, base], text=True).strip())
    _require(folder.parent == base and (folder / "boot").is_file(), INVALID)
    receive._write(base / "path", (str(folder) + "\n").encode())
    return folder


CONFIG = "52b3a0ebab6c156f158b7da5cda86120add85c9430ce65b18f4aebf12116ce83"
LOADER = "Autograde-Engine-R10.49.62.pyz"
TOOL = "89c9d55fd72bb43017c3a278aa3bab45941cc315010fd3ba26f4878dd86f2540"
ROUNDS = ("01-disk", "02-ram", "03-ram", "04-disk")


def driver(raw):
    """The unchanged 40-student scenario gets an already installed grader on the two product passes."""
    data = lifecycle.driver(raw)
    data = data.replace(b'01-disk\nslot=1', b'''${1:?}
case "$name" in
    01-disk) slot=1 ;; 02-ram) slot=4 ;; 03-ram) slot=7 ;; 04-disk) slot=10 ;; *) exit 3 ;;
esac''')
    data = data.replace(b'test -z "$(docker image ls -q)"', b'''test "$DOCKER_HOST" = unix:///run/autograde-grader/docker.sock
test "$DOCKER_CONFIG" = /run/autograde-grader/client
test -z "${DOCKER_CONTEXT+x}${DOCKER_CERT_PATH+x}${DOCKER_TLS_VERIFY+x}${BUILDKIT_HOST+x}"
export PATH="/usr/bin:/bin:/opt/node/bin:/usr/sbin:/sbin"''')
    data = data.replace(b"args=(--allow-install-grader)", b"""if [[ $name == *-ram ]]; then
        test -n "$(docker image ls -q)"
    else
        test -z "$(docker image ls -q)"
        args=(--allow-install-grader)
    fi""")
    data = data.replace(b'    sync\n    echo "END $name"\n    deliver durations.json\n    test "$slot" = 4\n    sync\n    echo FINISHED',
                        b'''    mv durations.json "$name.durations.json"
    deliver "$name.durations.json"
    sync
    echo "END $name"''')
    data = data.replace(b'one fresh Google classroom', b'one ABBA round')
    _require(data.count(b'--workers 8') == data.count(b'--allow-install-grader') == 1
             and b'04-disk) slot=10' in data and b'FINISHED' not in data, INVALID)
    return data


def collector():
    trusted = vm.arm.checked(HERE / "lifecycle82_guest.py", lifecycle.GUEST, 32 << 10)
    i = trusted.index(b'and not {"DOCKER_HOST"')
    j = trusted.index(b'\n\ndef collect(args):', i)
    guard = b'''and os.environ.get("DOCKER_HOST") == "unix:///run/autograde-grader/docker.sock"
          and os.environ.get("DOCKER_CONFIG") == "/run/autograde-grader/client"
          and not {"DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY", "BUILDKIT_HOST"}.intersection(os.environ)
          and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
          and Path("/sys/block/vdc/ro").read_text().strip() == "1"
          and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split(), "guest")
    check(command("docker", "info", "--format", "{{.DockerRootDir}} {{.Driver}}") ==
          "/run/autograde-grader/data/docker overlayfs", "storage")
'''
    updated = trusted[:i] + guard + trusted[j:]
    compile(updated, "private_event_reader", "exec")
    return updated


def stage(media, checker, product, home=None):
    """Write the exact config first. Only the guarded guest reads it as root."""
    def write(archive=None):
        def add(name, data):
            if archive is not None:
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o600
                archive.addfile(entry, BytesIO(data))
            pins[name] = sha256(data).hexdigest()

        pins = {}
        _require(product.name == LOADER and product.resolve(strict=True) == product, INVALID)
        add("daemon.json", vm.arm.checked(ROOT / "scripts/grading/engine83/daemon.json", CONFIG, 8192))
        add(LOADER, vm.arm.checked(product, TOOL, 24 << 20))
        for key, data in worker.inputs(media, checker):
            if key == "worker_count62_child.py":
                key, data = "lifecycle82_child.py", lifecycle.qa_observer(data)
            elif key == "fast_update_trial":
                data = driver(data)
            add(key, data)
        add("lifecycle82_guest.py", collector())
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


def summary(files):
    from statistics import median
    records = []
    previous = machine = None
    for i, name in enumerate(ROUNDS, 1):
        row, samples, proof, times = [json.loads(files[name + suffix], object_pairs_hook=_unique)
            for suffix in (".json", ".resources.json", ".storage.json", ".durations.json")]
        review.validate(row, 8)
        previous = review.check_resources(samples, i, 8, row["capacity"]["elapsed_seconds"], previous)
        base_vm.validate_storage(proof, i)
        current = (proof["docker_version"], proof["disk_device"], samples["memory_total_kib"])
        _require(machine is None or machine == current, INVALID)
        machine = current
        timing = lifecycle.details(times)
        cap = row["capacity"]
        records.append(dict(name=name, data_fs=proof["data_fs"], waves=review.measurements(row),
                            case_counts={phase: data["cases"] for phase, data in timing.items()},
                            per_student_case=timing["students"]["phases"],
                            verified_latest=cap["restore"]["verified_latest"],
                            previous_verified=cap["metrics"]["previous_verified"],
                            retries=cap["metrics"]["retries"], portal_results=cap["metrics"]["portal_results"],
                            cpu_busy_pct=samples["cpu_busy_pct"], io_wait_pct=samples["cpu_iowait_pct"],
                            memory_available_min_kib=samples["memory_available_min_kib"],
                            vda_written_bytes=proof["vda_written_bytes"]))
    groups = {}
    for fs in ("ext4", "tmpfs"):
        rows = [item for item in records if item["data_fs"] == fs]
        _require(len(rows) == 2, INVALID)
        groups[fs] = {phase: {key: round(median(row["waves"][phase][key] for row in rows), 6)
                              for key in rows[0]["waves"][phase]} for phase in ("first", "final")}
    return dict(release="R10.49.62", edition="google", target=vm.TARGET, workers=8, students=40, vcpus=8,
                memory_gib=8, virtual_machine=True, production_approved=False, field_acceptance=False,
                synthetic=True, physical_hardware_verified=False, external_google_account_tested=False,
                measurements=records, median_of_two=groups,
                notes=["Synthetic two-wave exercise on a shared host. No physical server or external Google login.",
                       "Measured in one guest with a new engine per run. Reboot and systemd were not exercised.",
                       "Two empty-engine warm-ups include one synthetic RAM probe, excluded from timed runs.",
                       "The two tmpfs passes use the product launcher. The ext4 comparison uses the same socket directly.",
                       "Resources cover the trial process, not peak daemon usage or preparation on the launcher.",
                       "Per-case times run from the create event to destroy. Concurrent intervals are not wall time."])


def summarize(path):
    return summary({name + suffix: _read(path / (name + suffix), worker.MAX)
                    for name in ROUNDS for suffix in (".json", ".resources.json", ".storage.json", ".durations.json")})


def collect(home, listing, *, progress=None):
    run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 8192) == listing, INVALID)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    n = 4
    if progress is not None:
        _require(type(progress) is int and 1 <= progress <= 4, INVALID)
        n = progress
        marker = "CLOSED " + ROUNDS[n-1]
        _require(lines.count(marker) == 1, "Waiting for " + marker)
        lines = lines[:lines.index(marker)+1]
    raw = _read(home / "report.raw", run.DISK_SIZE)
    _require(len(raw) == run.DISK_SIZE and raw[:10].isdigit()
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and sum(s.startswith("Python 3.12.") for s in lines) == n
             and lines.count("v26.15.1") == lines.count("linux/arm64") == n and "HALT" not in lines, INVALID)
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
    mounts = [line for line in lines if line.startswith("DETACHED ")]
    _require(len(mounts) == n + 2 and all(x in {"DETACHED direct", "DETACHED nested",
             "DETACHED direct retry", "DETACHED nested retry"} for x in mounts), INVALID)
    events.extend(["ENGINE 00-disk", mounts[0], "CLOSED 00-disk", "ENGINE 00-ram", "PRODUCT empty needs_grader",
                   "PRODUCT prepare installed", "PRODUCT ready ready", "PRODUCT probe passed",
                   "PRODUCT stopped unavailable", mounts[1], "CLOSED 00-ram"])
    measurements = [line for line in lines if line.startswith("MEASURE ")]
    _require(len(measurements) == n, INVALID)
    files = {}
    for i, name in enumerate(ROUNDS[:n], 1):
        ram = name.endswith("ram")
        events.append("ENGINE " + name)
        if ram:
            events.extend(["PRODUCT empty needs_grader", "PRODUCT prepare installed", "PRODUCT ready ready"])
        events.extend(["OFFLINE ARM64 8CPU", "START " + name, "MOUNTS " + name,
                       '{"ok":true,"code":"measured"}'])
        position = len(events)
        events.append(None)
        payload, row = take(name + ".json")
        _, trace = take(name + ".trace.json")
        compact, groups = take(name + ".durations.json")
        measured = worker.resources(trace, i, 8)
        review.validate(row, 8)
        review.check_resources(measured, i, 8, row["capacity"]["elapsed_seconds"], None)
        timing = lifecycle.details(groups)
        events[position] = f'LIFECYCLES {timing["setup"]["cases"]} 200 200 4'
        events.append("END " + name)
        if ram:
            events.append("PRODUCT stopped unavailable")
        evidence = measurements[i-1]
        proof = json.loads(evidence.removeprefix("MEASURE "), object_pairs_hook=_unique)
        base_vm.validate_storage(proof, i)
        events.extend([mounts[i+1], evidence, "CLOSED " + name])
        files[name + ".json"] = payload
        files[name + ".resources.json"] = worker.encode(measured)
        files[name + ".storage.json"] = worker.encode(proof)
        files[name + ".durations.json"] = compact
    if progress is None:
        _require(not any(raw[end:]) and slot == 13 and lines[-2:] == ["VZ OK", "STOP"]
                 and "DEFAULT CONNECTIONS 0\nFINISHED\n[VM] trial result 0" in "\n".join(lines), INVALID)
        events.extend(["DEFAULT CONNECTIONS 0", "FINISHED", "[VM] trial result 0"])
        files["summary.json"] = worker.encode(summary(files))
    transcript = [s for s in lines if s in events or s.startswith((
        "{", "LIFECYCLE", "MOUNTS ", "MEASURE ", "PRODUCT ", "OFFLINE ", "ENGINE ", "START ",
        "DEFAULT ", "DETACHED ", "END ", "CLOSED ", "STUDY STOP", "[VM] trial result "))
        or s.endswith(": OK") or (len(s) > 66 and s[64:66] == "  ")]
    _require(events == transcript, INVALID)
    return files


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
    mounts = [line.removeprefix("DETACHED ") for line in _read(home / "guest.log", 256 << 10).decode().splitlines()
              if line.startswith("DETACHED ")]
    return dict(release="R10.49.62", target=vm.TARGET, classroom="google", workers=8, students=40,
                default_socket_connections=0, daemon_config_sha256=CONFIG, launcher_sha256=TOOL,
                preliminary_checks=["disk", "ram", "ram_probe"],
                ordinary_unmounts=dict(zip(("00-disk", "00-ram", *ROUNDS), mounts, strict=True)),
                unprivileged_launcher_runs=2, prepared=2, ready=2, absent_before_prepare=2,
                failed_closed_after_shutdown=2, systemd_tested=False, reboot_tested=False,
                preexisting_server_tested=False, with_disposable_default_listener=True,
                measurements_verified=True, virtual_machine=True, synthetic=True, physical_hardware_verified=False,
                external_google_account_tested=False, production_approved=False, field_acceptance=False,
                inputs_sha256=sha256(listing).hexdigest(),
                init_sha256=sha256(boot_sources()["ag-init"]).hexdigest(),
                guest_log_sha256=sha256(_read(home / "guest.log", 256 << 10)).hexdigest(),
                report_disk_sha256=sha256(_read(home / "report.raw", run.DISK_SIZE)).hexdigest(),
                observations={k: sha256(v).hexdigest() for k, v in outputs.items()})


def recheck(home, media, checker, product):
    run.x86_host.private(home)
    _require(not any(os.path.lexists(home / k) for k in (*run.ASSETS, "input.tar")), "Incomplete cleanup")
    return verify(home, stage(media, checker, product))


def run_guest(home, media, checker, product, base):
    base_vm.precheck(home.parent)
    run.x86_host.private(base)
    expected = boot_sources()

    def unchanged():
        _require(all(_read(base / "classroom_vm" / k, 64 << 10) == data for k, data in expected.items()), INVALID)

    unchanged()
    listing = stage(media, checker, product, home)
    fd = os.open(home, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        saved = {"input.tar": vm.arm._image_identity(fd, "input.tar")}

        def staged():
            saved.update({name: vm.arm._image_identity(fd, name) for name in run.ASSETS})

        print(f"Offline engine study. See {home / 'guest.log'}", flush=True)
        run.boot_arm(base, home, on_staged=staged)
        result = verify(home, listing, publish=True)
        unchanged()
        _require(listing == stage(media, checker, product) and verify(home, listing) == result, INVALID)
        size = sum(entry[2] for entry in saved.values())
        vm.arm._release_clone(home, fd, saved)
        return result, size
    finally:
        os.close(fd)


def fresh_guest(home, media, checker, product, node):
    initial = stage(media, checker, product)
    with qa_run.attempt(home, media) as (scratch, report):
        base = scratch / "base"
        prepare(base, node)
        original = vm.plan.inventory(scratch)
        guest = home / "guest"
        result, size = run_guest(guest, media, checker, product, base)
        _require(stage(media, checker, product) == initial and recheck(guest, media, checker, product) == result
                 and vm.plan.inventory(scratch) == original, INVALID)
        report.update(result, passed=True, clone_and_input_bytes=size, base_bytes=original[1],
                      temporary_file_bytes=size + original[1])
    return result


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("home", type=_cli_path)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--checker", type=_cli_path)
    parser.add_argument("--product", type=_cli_path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--progress", type=int, choices=range(1, 5), help="Read closed rounds only")
    operation.add_argument("--base", type=_cli_path, help="Use a private base created by this script's prepare()")
    operation.add_argument("--node", type=_cli_path, help="Build and retire a new base. Guest is HOME/guest")
    operation.add_argument("--verify", action="store_true", help="Check the halted guest without booting")
    operation.add_argument("--summarize", action="store_true", help="Recompute the ABBA comparison from saved observations")
    args = parser.parse_args()
    home, media, checker, product = args.home, args.media, args.checker, args.product
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use python3.12 -ISB without sudo")
    if args.summarize:
        _require(media is None and checker is None and product is None and home.resolve(strict=True) == home, INVALID)
        print(json.dumps(summarize(home), sort_keys=True))
        return
    if not media or not checker or not product:
        parser.error("Provide --media, --checker and --product for the VM")
    _require(home.parent.resolve(strict=True) == home.parent and media.resolve(strict=True) == media
             and checker.resolve(strict=True) == checker and not home.is_relative_to(media)
             and not home.is_relative_to(checker), "Use private physical directories outside delivery media")
    if args.progress:
        files = collect(home, stage(media, checker, product), progress=args.progress)
        result = dict(complete=False, production_approved=False, field_acceptance=False,
                      waves={name: review.measurements(json.loads(files[name + ".json"]))
                             for name in ROUNDS[:args.progress]})
    elif args.verify:
        result = recheck(home, media, checker, product)
    elif args.node:
        result = fresh_guest(home, media, checker, product, args.node)
    else:
        _require(not home.is_relative_to(args.base), "Keep the original VM outside the guest")
        result, size = run_guest(home, media, checker, product, args.base)
        result.update(clone_and_input_bytes=size)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
