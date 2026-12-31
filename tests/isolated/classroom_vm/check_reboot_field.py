"""Field tool acceptance. A single, fresh ARM64 VM disk serves both boots."""
import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_boot_service as boot
from scripts import build_reboot_check as kit
from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_boot import reboot_check

CHECK = "Check the server handover record"
LABEL = "[field] "
WITNESS = '''def witness(phase):
    private = HOME / "handover"
    first = phase == "before"
    if first:
        run(*USER, "mkdir", "-m700", private)
    command = (*USER, "/usr/bin/python3.12", "-ISB", HOME / "reboot_check.py")
    state = private / "private.json"
    output = private / (phase + ".json")
    raw = run(*command, phase, "--state", state, "--report", output, report=True)
    assert output.read_text() == raw + "\\n"
    assert all((p.stat().st_mode & 0o777)==0o600 and p.stat().st_uid==1000 for p in (output, state))
    if first:
        reject = private / "same-boot.json"
        run(*command, "after", "--state", state, "--report", reject, deny=True)
        assert not reject.exists()
    else:
        before = json.loads((private / "before.json").read_bytes())
        assert json.loads(raw)["trial_id"] == before["trial_id"]
    # The QA server uses a one-day test certificate. Require the expiry
    # warning and the ten independently checked HTTPS results on both boots.
    child = subprocess.run([*USER, "SSL_CERT_FILE=" + str(CERT), "/usr/bin/python3.12", "-ISB",
                            HOME / "Autograde-Portal-Check.pyz", "--portal-url", "https://127.0.0.1:20010",
                            "--api-url", "https://127.0.0.1:20000", "--json"],
                           stdin=subprocess.DEVNULL, cwd=HOME, capture_output=True, timeout=45)
    assert child.returncode == 2 and not child.stderr and b"127.0.0.1" not in child.stdout
    response = json.loads(child.stdout)
    probe = response["result"]
    assert response["ok"] is False and probe["state"] == "warning"
    assert len(probe["checks"]) == 4 and all(v["code"] == "ok" for v in probe["checks"].values())
    assert probe["portal"] == dict.fromkeys(("instructor_portal","student_portal","instructor_login",
                                             "student_bootstrap","javascript","stylesheet"), "ok")
    print("[seat] checked-10-short-certificate", flush=True)
    print("[field] " + raw, flush=True)


'''


def inputs(media):
    payload = boot.inputs(media, True)
    original = payload.pop("controller.py").decode()
    file = "reboot_check.py"
    tool = _read(boot.TOOLS / file, 32 << 10)
    compile(tool, file, "exec")
    pins = {k: sha256(v).hexdigest() for k, v in payload.items()}
    with TemporaryDirectory() as tmp:
        path = Path(tmp).resolve() / kit.TOOL
        kit.seat.build(path, with_portal=True)
        program = boot.vm.checked(path, kit.SEAT_PIN, 65536)
    payload[file] = tool
    payload[kit.TOOL] = program
    updated = dict(pins, **{file:sha256(tool).hexdigest(), kit.TOOL:kit.SEAT_PIN})
    pairs = (("PINS = " + repr(pins), "PINS = " + repr(updated)),
             ("def lesson(phase):", WITNESS + "def lesson(phase):"),
             ('    lesson("before")', '    lesson("before")\n    witness("before")'),
             ('    lesson("after")', '    witness("after")\n    lesson("after")'))
    for target, replacement in pairs:
        _require(original.count(target) == 1, CHECK)
        original = original.replace(target, replacement)
    compile(original, "controller.py", "exec")
    return {"controller.py": original.encode(), **payload}


def reports(serials):
    times = []
    answers = []
    for phase, lines in zip(("before", "after"), serials, strict=True):
        _require(lines.splitlines().count("[seat] checked-10-short-certificate") == 1, CHECK)
        raw, = [row.removeprefix(LABEL) for row in lines.splitlines() if row.startswith(LABEL)]
        values = json.loads(raw)
        stamp = values["checked_at"]
        times.append(datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
        routes = dict.fromkeys(reboot_check.ROUTES, True)
        expected = dict(schema="autograde-reboot-check-v1", phase=phase, trial_id=values["trial_id"],
                        checked_at=stamp, ok=True, enabled=True, docker=True, reboot_observed=phase=="after",
                        production_approved=False, scope="server_only", internal=routes, https=routes,
                        release="6e6e9655ee88", edition="standard", architecture="arm64", proxy="dedicated")
        _require(re.fullmatch("[a-f0-9]{32}", values["trial_id"])
                 and reboot_check.encode(expected) == (raw + "\n").encode(), CHECK)
        answers.append(expected)
    _require(times[1] > times[0] and answers[0]["trial_id"] == answers[1]["trial_id"], CHECK)
    return answers


def verify(home, payload):
    proof = boot.verify(home, payload)
    if (home / "console.json").exists():
        logs = json.loads(_read(home / "console.json", 8192))["serial"]
    else:
        logs = [_read(home / f"boot-{n}.log", 4096).decode() for n in (1, 2)]
    pair = reports(logs)
    return dict(**proof, field_reports=[sha256(reboot_check.encode(r)).hexdigest() for r in pair],
                same_boot_blocked=True, disk_count=1, anonymous_checks_per_boot=10, expiry_warning=True)


def replay(home, media):
    result = verify(home, inputs(media))
    summary = json.loads(_read(home / "summary.json", 65536))
    logical, allocated = (summary[k] for k in ("temporary_file_bytes", "allocated_bytes"))
    _require(type(logical) is int and type(allocated) is int and 0 < allocated <= logical and logical > 14 << 30
             and summary == dict(result, temporary_file_bytes=logical, allocated_bytes=allocated, scratch_removed=True), CHECK)
    print("Reboot witness, grading and disk removal verified.")


def archive(home, media, target):
    replay(home, media)
    disk = _read(home / "report.raw", boot.SIZE)
    compact = dict(serial=[_read(home / f"boot-{n}.log", 4096).decode() for n in (1,2)],
                   records=[disk[n*8192:(n+1)*8192].rstrip(b"\0").decode() for n in (1,2)])
    target.mkdir(mode=0o700)
    boot._write(target / "console.json", (json.dumps(compact, indent=2) + "\n").encode())
    boot._write(target / "summary.json", _read(home / "summary.json", 65536))
    replay(target, media)


def run(home, media, node):
    payload = inputs(media)
    with qa_run.attempt(home, media, preserve_busy=True) as (scratch, report):
        # Helpers bound read-only by Docker may stay busy. Keep only these
        # small scripts outside the managed scratch tree. Never reuse a disk.
        base = home / "preparation"
        boot.prepare(base, node, True)
        blank, inventory = boot.blank_images(base, True)
        for item in boot.vm.base.run.ASSETS:
            path = blank / item
            meta = path.lstat()
            _require((meta.st_ino, meta.st_size, meta.st_mtime_ns) == inventory[path]
                     and not os.path.lexists(scratch / item), CHECK)
            os.rename(path, scratch / item)
        boot.package(payload, scratch)
        for index in (1, 2):
            print("Ubuntu ARM64, boot", index, flush=True)
            boot.observe(scratch, home, index)
        boot._write(home / "report.raw", _read(scratch / "report.raw", boot.SIZE))
        _require(inputs(media) == payload and not any(blank.iterdir()), CHECK)
        report.update(verify(home, payload))
        files = {p.name: p.lstat() for p in scratch.iterdir()}
        _require(files.keys()==set(boot.vm.base.run.ASSETS) | {"input.tar", "report.raw"}
                 and all((files[k].st_ino,files[k].st_size)==inventory[blank/k][:2] for k in boot.vm.base.run.ASSETS),
                 CHECK)
        report.update(temporary_file_bytes=sum(v.st_size for v in files.values()),
                      allocated_bytes=sum(v.st_blocks*512 for v in files.values()))
        verified_builds.wait_idle(scratch)
    replay(home, media)


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--node", type=_cli_path)
    cli.add_argument("--archive", type=_cli_path)
    choice = cli.add_mutually_exclusive_group(required=True)
    choice.add_argument("--output", type=_cli_path)
    choice.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if args.output and args.node and not args.archive:
        run(args.output, args.media, args.node)
    elif args.verify and not args.node:
        if args.archive:
            archive(args.verify, args.media, args.archive)
        else:
            replay(args.verify, args.media)
    else:
        cli.error("Choose --output with --node or --verify with optional --archive")
