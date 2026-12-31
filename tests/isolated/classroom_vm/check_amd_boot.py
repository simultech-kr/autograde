"""Exercise cold starts and grading with the retained x86-64 lab builder.

Run with python3.12 -ISB. There is no VM network adapter, daemon forwarding,
host mount or control of the Mac's services. The original two builder images
and input kits are immutable. Replaying receipts never invokes Docker.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_boot_service as boot
import fresh_node24 as runtime
from scripts.qa_files import _cli_path, _read, _require
from scripts.maintenance import qa_run

profile = runtime.profile
CHECK = "Check x86-64 boot trial"
MARK = b"Autograde VM boot trial\n"
START = "[TCG] cold start "


def change(source, old, new):
    _require(source.count(old) == 1, CHECK)
    return source.replace(old, new)


def machine():
    # The VM uses a conventional RTC, minimal systemd (no bus) and a serial console.
    script = profile.assemble()
    units = boot.ASSEMBLY.replace(b"/helpers/", b"/").replace(b"hvc0", b"ttyS0")
    script = change(script, b"install -m755 /ag-trial root/opt/ag-trial", units)
    script = change(script, b"date +%s >report.raw\ntruncate -s 4M report.raw", b"cp /report.raw report.raw")
    script = change(script, b"exec setpriv", b"""for turn in 1 2; do
    echo "[TCG] cold start $turn"
    setpriv""")
    script = script.rstrip() + b""" </dev/null
    test "$(dd if=report.raw bs=1 skip=$((8192*turn)) count=1 status=none)" = "{"
done
"""
    init = boot.vm.INIT.replace(b"aarch64", b"x86_64").replace(b"engine-unit83.target", b"multi-user.target")
    return {"assemble": script, "ag-init": init, "verify-guest.py": boot.ENTRY,
            "classroom-test.service": change(boot.RUNNER, b"TimeoutStartSec=2000", b"TimeoutStartSec=6700")}


def guest(payload):
    # Same authenticated exercise, service registration and no-login test. Do
    # not inject clock drift, a process crash or a proxy swap into this trial.
    script = _read(HERE / "boot_service_guest.py", 32768).decode()
    script = change(script, '== ("boot_candidate.py" in PINS)', 'is False')
    script = change(script, "timeout=1050", "timeout=5200")
    script = change(script, 'capture_output=True, timeout=timeout',
                    'stdout=subprocess.PIPE, stderr=None if "boot_candidate.py" in args else subprocess.PIPE, timeout=timeout')
    script = change(script, 'job.stderr.decode', '(job.stderr or b"").decode')
    script = script[:script.index("    assert floor > before")] + script[script.index("    for _ in range(130):"):]
    script = change(script, "return int(floor-before)", "return max(0, int(floor-before))")
    script = script[:script.index("    # Simulate a real Next.js")] + script[script.index('    system("disable", "--now", UNIT)'):]
    script = script[:script.index("    # The independently started")] + script[script.index('    assert not run("docker", "ps", "-aq")'):]
    script = change(script, '    mark("manual")', '')
    script = change(script, '    mark("cold-"', '''    assert os.uname().machine == "x86_64"
    assert Path("/sys/devices/system/cpu/online").read_text().strip()=="0-1"
    assert run("/opt/node/bin/node", "--version") == "v24.18.0"
    mark("cold-"''')
    pins = {k: sha256(v).hexdigest() for k, v in payload.items()}
    script = change(script, "PINS = None", "PINS = " + repr(pins))
    compile(script, "controller.py", "exec")
    return {"controller.py": script.encode(), **payload}


def inputs(media):
    from amd_boot_inputs import inputs as data
    return guest(data(media))


def run(work, node, output, media):
    runtime.check_profile()
    runtime.check_runtime(node)
    baseline = profile.trusted(work)
    payload = inputs(media)
    files = machine()
    with qa_run.attempt(output, media, preserve_busy=True) as (scratch, result):
        boot.package(payload, scratch)
        archive = boot.vm.checked(node, runtime.NODE_PIN, runtime.NODE_SIZE)
        for name, data in {**files, "node.tgz": archive}.items():
            boot._write(scratch / name, data)
        print("Ubuntu x86-64, 2 vCPU, offline", flush=True)
        profile.engine.system(work, output, list(scratch.iterdir()))
        _require(baseline == profile.trusted(work) and inputs(media) == payload and machine() == files, CHECK)
        result.update(verify(output, payload))
        result["temporary_file_bytes"] = sum(f.stat().st_size for f in scratch.iterdir())


def verify(output, payload):
    seal = (MARK + sha256(payload["controller.py"]).hexdigest().encode() + b"\n").ljust(boot.SIZE, b"\0")
    if (output / "console.json").exists():
        compact = json.loads(_read(output / "console.json", 65536))
        _require(set(compact) == {"serial", "records"} and len(compact["records"]) == 2, CHECK)
        log, disk = compact["serial"].encode(), seal
        for idx, text in enumerate(compact["records"], 1):
            raw = text.encode()
            _require(0 < len(raw) < 8192, CHECK)
            disk = disk[:idx*8192] + raw + disk[idx*8192+len(raw):]
    else:
        log = _read(output / "guest.log", 256 << 10)
        disk = _read(output / "report.raw", boot.SIZE)
    sections = log.decode().split(START)
    _require(len(sections) == 3 and "QEMU emulator version " in sections[0], CHECK)
    records = []
    expected = (["cold-1", "installing", "installed", "guarded", "first-ready", "graded-60"],
                ["cold-2", "ready-before-login", "graded-100", "drained"])
    for index, events in enumerate(expected, 1):
        lines = sections[index].strip().splitlines()
        raw = disk[index * 8192:(index + 1)*8192].rstrip(b"\0")
        _require(lines[0] == str(index) and lines[-1].endswith("reboot: Power down")
                 and [line for line in lines if line.startswith("[boot] ")] ==
                 ["[boot] " + v for v in events + ["proof-" + sha256(raw).hexdigest()]], CHECK)
        row = json.loads(raw)
        expected_row = dict(boot=row["boot"], docker=row["docker"], clock_lag_seconds=0, phase=index, pid1="systemd",
                            systemd=255, online_users=None if index == 1 else 0, score=60 if index == 1 else 100)
        _require(re.fullmatch("[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}", row["boot"])
                 and re.fullmatch(r"\d+\.\d+\.\d+", row["docker"])
                 and raw == json.dumps(expected_row, sort_keys=True, separators=(",", ":")).encode(), CHECK)
        records.append(row)
        seal = seal[:index*8192] + raw + seal[index*8192+len(raw):]
    _require(seal == disk and records[0]["boot"] != records[1]["boot"]
             and records[0]["docker"] == records[1]["docker"], CHECK)
    return dict(passed=True, production_approved=False, synthetic=True, tcg=True, physical_machine=False,
                release="6e6e9655ee88", edition="standard", architecture="amd64", systemd=255,
                docker=records[0]["docker"], no_owner_login=True, routes_per_boot={"internal": 8, "https": 8},
                scores=[60,100], boots=2, node_sha256=runtime.NODE_PIN, log_sha256=sha256(log).hexdigest(),
                disk_sha256=sha256(disk).hexdigest(), inputs={k:sha256(v).hexdigest() for k,v in {**machine(), **payload}.items()})


def replay(output, media):
    result = verify(output, inputs(media))
    receipt = json.loads(_read(output / "verified.json", 32768))
    summary = json.loads(_read(output / "summary.json", 32768))
    size = receipt["temporary_file_bytes"]
    _require(type(size) is int and size > runtime.NODE_SIZE and receipt == dict(result, temporary_file_bytes=size)
             and summary == dict(receipt, scratch_removed=True), CHECK)


def archive(output, media, target):
    replay(output, media)
    disk = _read(output / "report.raw", boot.SIZE)
    compact = dict(serial=_read(output / "guest.log", 32768).decode(),
                   records=[disk[n*8192:(n+1)*8192].rstrip(b"\0").decode() for n in (1, 2)])
    target.mkdir(mode=0o700)
    boot._write(target / "console.json", (json.dumps(compact, indent=2) + "\n").encode())
    for name in ("summary.json", "verified.json"):
        boot._write(target / name, _read(output / name, 32768))
    replay(target, media)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("output", "media", "work", "node"):
        cli.add_argument("--" + name, type=_cli_path, required=name in ("output", "media"))
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--archive", type=_cli_path)
    args = cli.parse_args()
    if not args.verify and args.work and args.node and not args.archive:
        run(args.work, args.node, args.output, args.media)
    elif not args.verify or args.work or args.node:
        cli.error("Choose either --verify or --work and --node")
    if args.archive:
        archive(args.output, args.media, args.archive)
    else:
        replay(args.output, args.media)
    print("AMD64 cold boot and resubmission OK")


if __name__ == "__main__":
    os.umask(0o077)
    main()
