"""Stage approved single-file QA kits, run an isolated Ubuntu guest or verify its recorded outputs."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import time


HERE = Path(__file__).resolve().parent
VM = HERE.parent
ROOT = VM.parents[2]
_original = sys.path[:]
sys.path[:0] = [str(VM), str(ROOT)]
try:
    import x86_host
    from fast_update import GUEST
    from scripts import check_portal_classroom as station
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = _original

EDITION = ("standard", "google")
CPU = ("arm64", "amd64")
ASSETS = ("boot", "Image", "initrd", "root.img")
RELEASE = "R10.49.54"
DISK_SIZE = 4 << 20
SLOT = 128 << 10
PAYLOAD_LIMIT = 64000


def filenames(cpu, editions):
    return [f"Autograde-Practice-{RELEASE}-{ed}-ubuntu-{cpu}.pyz" for ed in editions]


def trial_bytes(cpu, editions, full):
    _require(cpu in CPU and editions in (EDITION, ("standard",), ("google",)) and type(full) is bool,
             "Unrecognized guest profile")
    text = _read(HERE / "trial.sh", 16384).decode("ascii")
    return (text.replace("@CPU@", cpu).replace("@EDITIONS@", " ".join(editions))
            .replace("@MODE@", "full" if full else "preflight")).encode()


def input_pins(media, pin, cpu, editions, script):
    """Check the externally supplied manifest pin before any guest is prepared."""
    index = station.fit.base._sums(_read(media / "SHA256SUMS", 4096), pin)
    expected = {"START.html", "manifest.json", "components-arm64.json", "components-amd64.json"}
    for arch in CPU:
        expected.update(filenames(arch, EDITION))
    _require(index.keys() == expected and len(set(index.values())) == len(expected), "Practice file inventory")
    pins = {}
    for name in filenames(cpu, editions):
        with _regular(media / name) as (stream, size):
            _require(0 < size < 210 << 20 and file_digest(stream, "sha256").hexdigest() == index[name],
                     "Selected practice kit changed")
        pins["media54/" + name] = index[name]
    pins["fast_update_trial"] = sha256(script).hexdigest()
    return pins


def sums(pins):
    return "".join(f"{pin}  {name}\n" for name, pin in pins.items()).encode()


def stage(home, media, pins, script):
    """Only the selected pyz files, the trial script and their hashes may cross the guest boundary."""
    _require(home.parent.resolve(strict=True) == home.parent and not home.is_relative_to(media),
             "Use a new private path outside the media")
    home.mkdir(mode=0o700)
    with tarfile.open(home / "input.tar", "x", format=tarfile.USTAR_FORMAT) as archive:
        def add(name, size, stream):
            item = tarfile.TarInfo(name)
            item.mode, item.size = 0o600, size
            archive.addfile(item, stream)

        for name, pin in pins.items():
            if name == "fast_update_trial":
                continue
            with _regular(media / Path(name).name) as (stream, size):
                _require(0 < size < 210 << 20 and file_digest(stream, "sha256").hexdigest() == pin,
                         "Practice kit changed during staging")
                stream.seek(0)
                add(name, size, stream)
        add("fast_update_trial", len(script), BytesIO(script))
        listing = sums(pins)
        add("SHA256SUMS", len(listing), BytesIO(listing))
    (home / "staged.sha256").write_bytes(listing)


def boot_arm(work, home, *, on_staged=None, report_size=DISK_SIZE):
    _require(type(report_size) is int and report_size in (DISK_SIZE, 32 << 20),
             "Use the normal report disk or the fixed relocation disk")
    x86_host.private(work)
    vm = Path(_read(work / "path", 4096).decode().strip())
    _require(vm.parent == work and re.fullmatch(r"autograde-classroom\.[A-Za-z0-9]{6}", vm.name),
             "Check prepared VM")
    x86_host.private(vm)
    _require(_read(work / "classroom_vm/ag-trial", 65536) == GUEST.encode(), "Check VM startup")
    files = [vm / f for f in ASSETS]
    _require(all(f.is_file() and not f.is_symlink() for f in files), "Check prepared VM files")
    subprocess.run(["/bin/cp", "-c", *files, home], check=True)
    if on_staged is not None and report_size == DISK_SIZE:
        on_staged()
    with (home / "report.raw").open("xb") as stream:
        stream.write(str(int(time.time())).encode("ascii"))
        stream.truncate(report_size)
    # Relocation needs to identify the writable transfer disk before VM start.
    if on_staged is not None and report_size != DISK_SIZE:
        on_staged()
    with (home / "guest.log").open("xb") as log:
        subprocess.run(["./boot"], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                       cwd=home, timeout=3600, check=True)


def boot_x86(work, home, node):
    payload = _read(node, 96 << 20)
    _require(sha256(payload).hexdigest() == x86_host.NODE["amd64"], "Use the x64 Linux Node 26.15.1 archive")
    source = _read(VM / "x86_assemble", 16384)
    _require(source.count(b"truncate -s 12G system.raw") == 1, "Review x86 disk size")
    files = {"ag-init": x86_host.init_script(), "ag-trial": GUEST.encode(), "node.tgz": payload,
             "assemble": source.replace(b"truncate -s 12G system.raw", b"truncate -s 16G system.raw")}
    with TemporaryDirectory(dir=home) as tmp:
        root = Path(tmp)
        for name, data in files.items():
            (root / name).write_bytes(data)
        x86_host.system(work, home, [*(root / f for f in files), home / "input.tar"])


def _reported_failure(lines, cpu, editions):
    """Read a single negative result without echoing arbitrary guest content."""
    outcomes = [i for i, s in enumerate(lines) if s.startswith("[VM] trial result ")]
    if len(outcomes) != 1 or not outcomes[0] or lines[outcomes[0]] != "[VM] trial result 1":
        return None
    try:
        data = json.loads(lines[outcomes[0] - 1], object_pairs_hook=_unique)
        if not isinstance(data, dict) or data.get("edition") not in editions:
            return None
        code = data.get("code")
        if not isinstance(code, str) or code not in {"restore", "trial", "grader", "receipt", "space", "qa"}:
            return None
        station.fit.base._exact(data, dict(
            ok=False, ready=False, release=RELEASE, target="ubuntu-" + cpu, edition=data["edition"],
            synthetic=True, production_approved=False, external_google_account_tested=False,
            rehearsal_passed=False, code=code, message=lambda v: type(v) is str and 0 < len(v) < 512
        ), "Guest failure")
    except (ValueError, RecursionError):
        return None
    return data["edition"], code


def check_transcript(lines, pins, cpu, editions, full):
    """An emulator exit code alone does not establish a passing trial."""
    arch = {"arm64": "aarch64", "amd64": "x86_64"}[cpu]
    _require(any(s.startswith("Linux ") and s.endswith(" " + arch) for s in lines)
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines), "Check guest platform")
    failure = _reported_failure(lines, cpu, editions)
    if failure:
        edition, code = failure
        detail = (" · 같은 경로 재설치부터 복원·재제출 검증까지 확인하세요." if code == "restore" else "")
        raise ValueError(f"Ubuntu {cpu} · {edition} · 모의 수업 실패 [{code}]{detail}")
    events = [f"{name}: OK" for name in pins]
    events.extend(["v26.15.1", "linux/" + cpu, "OFFLINE local-engine " + cpu])
    for ed in editions:
        events.extend(["PREFLIGHT " + ed, "COLD OK " + ed])
    if full:
        for ed in editions:
            events.extend(["START " + ed, "CLEAN " + ed])
    events.extend(["FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"])
    prefixes = ("PREFLIGHT ", "COLD OK ", "START ", "CLEAN ", "[VM] trial result ", "OFFLINE local-engine ")
    _require(events == [line for line in lines if line in events or line.startswith(prefixes) or line.endswith(": OK")]
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Check offline guest sequence, clean stops and container count")
    if cpu == "amd64":
        _require(any(s.startswith("QEMU emulator version ") for s in lines)
                 and lines[-1].endswith("reboot: Power down"), "Missing QEMU shutdown")
    else:
        _require("VZ OK" in lines and lines[-1] == "STOP" and "HALT" not in lines, "Missing VZ shutdown")


def check_status(payload, cpu, edition, *, full, installed=False):
    data = json.loads(payload, object_pairs_hook=_unique)
    expected = dict(ok=True, release=RELEASE, edition=edition, target="ubuntu-" + cpu,
                    synthetic=True, production_approved=False, external_google_account_tested=False,
                    message=lambda value: type(value) is str and 0 < len(value) < 512,
                    ready=full, rehearsal_passed=full)
    if full:
        server = f"Autograde-Server-{RELEASE}-{edition}-ubuntu-{cpu}.zip"
        expected.update(action="rehearse", code="passed", grader_installed=installed,
                        archive_sha256=station.release.DELIVERIES[server], services_started=True,
                        scores=[60, 100, 60], previous_best=100, restored=True, clean_stops=2)
    else:
        expected.update(action="preflight", code="needs_grader")
    station.fit.base._exact(data, expected, "Guest command status")
    return data["code"]


def collect(home, pins, cpu, editions, full):
    x86_host.private(home)
    staged = _read(home / "staged.sha256", 4096)
    _require(staged == sums(pins), "Review staging inputs")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode("utf8").splitlines()
    check_transcript(lines, pins, cpu, editions, full)
    disk = _read(home / "report.raw", DISK_SIZE)
    _require(len(disk) == DISK_SIZE and re.fullmatch(rb"\d{10}" + (b"\n" if cpu == "amd64" else b"\0"), disk[:11]),
             "Review result disk")
    index, end = 1, 11

    def part(name, *, status=False):
        nonlocal index, end
        start = index * SLOT
        index += 1
        raw = disk[start:start + PAYLOAD_LIMIT].rstrip(b"\0")
        pin = sha256(raw).hexdigest()
        hits = [i for i, line in enumerate(lines) if line.endswith("  " + name)]
        _require(not any(disk[end:start]) and 0 < len(raw) < PAYLOAD_LIMIT and len(hits) == 1
                 and lines[hits[0]] == pin + "  " + name, "Check payload " + name)
        if status:
            _require(hits[0] > 0 and lines[hits[0] - 1].encode() + b"\n" == raw, "Status differs from console")
        end = start + len(raw)
        return raw

    result = dict(release=RELEASE, target="ubuntu-" + cpu, virtual_machine=True, tcg=cpu == "amd64",
                  synthetic=True, production_approved=False, external_google_account_tested=False,
                  native_hardware=False, rehearsal_passed=False, preflights={}, trials={},
                  media_sha256={k: v for k, v in pins.items() if k.startswith("media54/")},
                  trial_script_sha256=pins["fast_update_trial"], guest_log_sha256=sha256(log).hexdigest(),
                  staged_sha256=sha256(staged).hexdigest())
    for ed in editions:
        raw = part(f"preflight-{ed}.json", status=True)
        code = check_status(raw, cpu, ed, full=False)
        result["preflights"][ed] = dict(sha256=sha256(raw).hexdigest(), code=code, ready=False, grader_created=False)
    if full:
        for i, ed in enumerate(editions):
            summary = part(f"summary-{ed}.json", status=True)
            check_status(summary, cpu, ed, full=True, installed=i == 0)
            record = part(f"result-{ed}/rehearsal.json")
            html = part(f"result-{ed}/RESULT.html")
            trial = station.receipt(record, ed, "ubuntu-" + cpu)
            _require(station.render_summary(trial) == html, "Mismatched result view")
            result["trials"][ed] = dict(grader_installed=i == 0, summary_sha256=sha256(summary).hexdigest(),
                                        html_sha256=sha256(html).hexdigest(),
                                        rehearsal_sha256=sha256(record).hexdigest(), trial=trial)
        result["rehearsal_passed"] = True
    _require(not any(disk[end:]), "Unexpected guest data")
    return result


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("cpu", choices=CPU)
    parser.add_argument("work", type=_cli_path, help="Private directory produced by prepare.py")
    parser.add_argument("home", type=_cli_path, help="New isolated run directory, or existing one for --verify")
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True, help="Independent SHA-256 of SHA256SUMS")
    parser.add_argument("--node", type=_cli_path, help="Node 26.15.1 Linux x64 .tar.gz for an x86 run")
    parser.add_argument("--edition", choices=EDITION, help="Test only one edition")
    parser.add_argument("--full", action="store_true", help="Install the grader and rehearse submission and restore")
    parser.add_argument("--verify", action="store_true", help="Read existing evidence without a VM or Docker")
    args = parser.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -ISB as an unprivileged user")
    if not args.verify and sys.platform != "darwin":
        parser.error("Boot the VM from Apple Silicon")
    if not args.verify and args.cpu == "amd64" and args.node is None:
        parser.error("Supply the x64 Linux archive with --node")
    if args.node and (args.verify or args.cpu != "amd64"):
        parser.error("--node applies to x86 VM launch only")
    editions = (args.edition,) if args.edition else EDITION
    script = trial_bytes(args.cpu, editions, args.full)
    pins = input_pins(args.media, args.sha256, args.cpu, editions, script)
    if not args.verify:
        stage(args.home, args.media, pins, script)
        if args.cpu == "arm64":
            boot_arm(args.work, args.home)
        else:
            boot_x86(args.work, args.home, args.node)
    result = collect(args.home, pins, args.cpu, editions, args.full)
    output = args.home / "verified.json"
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    if args.verify:
        _require(_read(output, 128 << 10) == raw, "Different verification result")
    else:
        with output.open("xb") as stream:
            stream.write(raw)
        for name in ["input.tar", *(ASSETS if args.cpu == "arm64" else ())]:
            (args.home / name).unlink()
    print("Verified", RELEASE, args.cpu, *editions, "full rehearsal" if args.full else "cold preflight only")


if __name__ == "__main__":
    os.umask(0o077)
    main()
