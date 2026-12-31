"""Exercise the .55 single-file Ubuntu kits or recheck their private VM evidence.

The x86-64 guest emulates the hardware only. Its classroom trial runs with
the same limits as a physical installation, without AG_QA_X86_TCG.
"""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
original = sys.path[:]
sys.path[:0] = [str(HERE.parent), str(ROOT)]
try:
    from practice import run as vm
    from scripts import station55_receipts as receipts
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.portal_update import account_release as release
    from scripts.qa_files import _cli_path, _read, _require
    from scripts.station55_diagnostics import GUIDANCE
    from scripts.station_one_entry import ERRORS
finally:
    sys.path[:] = original

CPU, EDITION = vm.CPU, vm.EDITION
base = vm.station.fit.base
RELEASE = "R10.49.55"
FAILURES = ERRORS | GUIDANCE
TRIAL_PIN = "f7738b40c8f91db10b58a845d82ed14224361ea0f7d9fab69a63cd5161d7b50a"


def filenames(cpu, editions):
    _require(cpu in CPU and editions in (EDITION, ("standard",), ("google",)), "Invalid classroom selection")
    return [f"Autograde-Practice-{RELEASE}-{ed}-ubuntu-{cpu}.pyz" for ed in editions]


def trial_bytes(cpu, editions, full):
    _require(sha256(_read(HERE / "trial.sh", 16384)).hexdigest() == TRIAL_PIN, "Review guest script")
    script = vm.trial_bytes(cpu, editions, full)
    _require(script.count(b"media54/") == script.count(b"R10.49.54") == 2, "Unexpected practice paths")
    return (script.replace(b"media54/", b"media55/").replace(b"R10.49.54", RELEASE.encode())
            .replace(b"-name 'ag-first-*'", b"-name 'ag-first-*' -o -name 'ag-account-*'"))


def input_pins(media, pin, cpu, editions, script):
    _require(release.VERSION == RELEASE and base._digest(pin), "Independent release pin required")
    index = base._sums(_read(media / "SHA256SUMS", 4096), pin)
    names = {"START.html", "manifest.json", "components-arm64.json", "components-amd64.json"}
    for arch in CPU:
        names.update(filenames(arch, EDITION))
    _require(index.keys() == names and len(set(index.values())) == len(names), "Unexpected .55 inventory")
    _require(script in (trial_bytes(cpu, editions, False), trial_bytes(cpu, editions, True)),
             "Use the selected .55 trial")
    pins = {}
    for name in filenames(cpu, editions):
        with _regular(media / name) as (stream, size):
            _require(0 < size < 210 << 20 and file_digest(stream, "sha256").hexdigest() == index[name],
                     "Selected .55 kit changed")
        pins["media55/" + name] = index[name]
    pins["fast_update_trial"] = sha256(script).hexdigest()
    return pins


def _common(cpu, edition, passed):
    return dict(ok=passed, release=RELEASE, edition=edition, target="ubuntu-" + cpu, synthetic=True,
                production_approved=False, external_google_account_tested=False,
                message=lambda v: type(v) is str and 0 < len(v) < 512)


def check_status(raw, cpu, edition, *, full, installed=False):
    expected = dict(_common(cpu, edition, True), ready=full, rehearsal_passed=full)
    if full:
        server = f"Autograde-Server-{RELEASE}-{edition}-ubuntu-{cpu}.zip"
        expected.update(action="rehearse", code="passed", grader_installed=installed,
                        archive_sha256=release.DELIVERIES[server], services_started=True,
                        scores=[60, 100, 60], previous_best=100, restored=True, clean_stops=2)
    else:
        expected.update(action="preflight", code="needs_grader")
    base._exact(json.loads(raw, object_pairs_hook=_unique), expected, "Guest command status")
    return expected["code"]


def _failure(lines, cpu, editions):
    # Messages can include sensitive content. Only translate a recognized code locally.
    positions = [i for i, s in enumerate(lines) if s.startswith("[VM] trial result ")]
    if len(positions) != 1 or not positions[0] or lines[positions[0]] != "[VM] trial result 1":
        return None
    try:
        result = json.loads(lines[positions[0] - 1], object_pairs_hook=_unique)
        if type(result) is not dict or result.get("edition") not in editions or type(result.get("code")) != str:
            return None
        code, ed = result["code"], result["edition"]
        if code not in FAILURES:
            return None
        base._exact(result, dict(_common(cpu, ed, False), ready=False, rehearsal_passed=False, code=code),
                    "Error report")
    except (ValueError, RecursionError):
        return None
    return ed, code


def collect(home, pins, cpu, editions, full):
    vm.x86_host.private(home)
    staged = _read(home / "staged.sha256", 4096)
    _require(list(pins) == ["media55/" + n for n in filenames(cpu, editions)] + ["fast_update_trial"]
             and pins["fast_update_trial"] == sha256(trial_bytes(cpu, editions, full)).hexdigest()
             and staged == vm.sums(pins), "Review staging inputs")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    failure = _failure(lines, cpu, editions)
    if failure:
        ed, code = failure
        raise ValueError(f"Ubuntu {cpu} · {ed} · 모의 수업 실패 [{code}] · {FAILURES[code]}")
    vm.check_transcript(lines, pins, cpu, editions, full)
    _require(any(re.fullmatch(r"Python 3\.12\.\d+", s) for s in lines), "Check the guest Python runtime")
    disk = _read(home / "report.raw", vm.DISK_SIZE)
    _require(len(disk) == vm.DISK_SIZE and re.fullmatch(rb"\d{10}" + (b"\n" if cpu == "amd64" else b"\0"), disk[:11]),
             "Review result disk")
    index, end, cursor = 1, 11, -1

    def part(name, *, status=False):
        nonlocal index, end, cursor
        start = vm.SLOT * index
        index += 1
        raw = disk[start:start + vm.PAYLOAD_LIMIT].rstrip(b"\0")
        hits = [i for i, line in enumerate(lines) if line.endswith("  " + name)]
        _require(not any(disk[end:start]) and 0 < len(raw) < vm.PAYLOAD_LIMIT and len(hits) == 1
                 and hits[0] > cursor and lines[hits[0]] == sha256(raw).hexdigest() + "  " + name, "Check " + name)
        cursor = hits[0]
        if status:
            _require(cursor > 0 and lines[cursor - 1].encode() + b"\n" == raw, "Status differs from console")
        end = start + len(raw)
        return raw

    result = dict(release=RELEASE, target="ubuntu-" + cpu, virtual_machine=True, tcg=cpu == "amd64",
                  synthetic=True, production_approved=False, external_google_account_tested=False,
                  native_hardware=False, rehearsal_passed=False, preflights={}, trials={},
                  media_sha256={k: v for k, v in pins.items() if k.startswith("media55/")},
                  trial_script_sha256=pins["fast_update_trial"], guest_log_sha256=sha256(log).hexdigest(),
                  staged_sha256=sha256(staged).hexdigest())
    for ed in editions:
        raw = part(f"preflight-{ed}.json", status=True)
        _require(lines.index("PREFLIGHT " + ed) < cursor < lines.index("COLD OK " + ed),
                 "Preflight receipt out of sequence")
        code = check_status(raw, cpu, ed, full=False)
        result["preflights"][ed] = dict(sha256=sha256(raw).hexdigest(), code=code, ready=False, grader_created=False)
    if full:
        for i, ed in enumerate(editions):
            summary = part(f"summary-{ed}.json", status=True)
            _require(lines.index("START " + ed) < cursor, "Rehearsal summary before start")
            check_status(summary, cpu, ed, full=True, installed=i == 0)
            record = part(f"result-{ed}/rehearsal.json")
            html = part(f"result-{ed}/RESULT.html")
            _require(cursor < lines.index("CLEAN " + ed), "Result transfer after cleanup")
            trial = json.loads(record, object_pairs_hook=_unique)
            receipts.validate(trial, ed, "ubuntu-" + cpu)
            _require(receipts.render(trial) == html, "Mismatched result view")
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
    if bool(args.node) != (not args.verify and args.cpu == "amd64"):
        parser.error("Use --node exactly when starting an x86 guest")
    editions = (args.edition,) if args.edition else EDITION
    script = trial_bytes(args.cpu, editions, args.full)
    pins = input_pins(args.media, args.sha256, args.cpu, editions, script)
    if not args.verify:
        vm.stage(args.home, args.media, pins, script)
        if args.cpu == "arm64":
            vm.boot_arm(args.work, args.home)
        else:
            vm.boot_x86(args.work, args.home, args.node)
    result = collect(args.home, pins, args.cpu, editions, args.full)
    output = args.home / "verified.json"
    raw = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    if args.verify:
        _require(_read(output, 128 << 10) == raw, "Different verification result")
    else:
        with output.open("xb") as stream:
            stream.write(raw)
        for name in ["input.tar", *(vm.ASSETS if args.cpu == "arm64" else ())]:
            (args.home / name).unlink()
    print("Verified", RELEASE, args.cpu, *editions, "full rehearsal" if args.full else "cold preflight only")


if __name__ == "__main__":
    os.umask(0o077)
    main()
