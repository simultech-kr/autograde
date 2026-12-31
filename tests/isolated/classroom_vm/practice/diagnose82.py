"""Check the standalone .62 web diagnosis on a new, offline Ubuntu ARM64 classroom.

Use a fresh output and --node on Apple Silicon. --verify replays the guest
evidence against the original media, without a new guest or cleanup.
"""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import islice
import json
import os
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from practice import station62 as vm
from scripts.delivery_signature.verify import _unique
from scripts.institution_receiving import receive
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

TOOL = "Autograde-Diagnose-R10.49.62.pyz"
PIN = "29a28d8fc8ebdb15c8330b961f0c84bf111be994776fcdd8a00fa7a83889a494"
GUEST = "9fe757ae25bc26a9cfc39deaed7e386a2076c3dfe19ddd51ac7380f1910bbc2c"
DRIVER = b"set -euo pipefail\nexport AUTOGRADE_DIAGNOSE_VM=82\nexec python3.12 -ISB diagnose82_guest.py\n"
OUTCOMES = dict(original="verified", missing="needs_grader", grader="verified", install="installed",
                probe="ready", ready="ready", diagnose="passed", verify="rechecked", recheck="passed")
FILES = ("receipt.json", "verified.json", "RESULT.html", "summary.json")
SLOTS = tuple(k + ".json" for k in list(OUTCOMES)[:-2]) + ("diagnosis.json", "verify.json", "recheck.json", *FILES)
INVALID = "Check the original Ubuntu diagnostic and station results"
exact = vm.fresh.gate.base._exact


def digest(raw):
    return sha256(raw).hexdigest()


def encode(row):
    return (json.dumps(row, sort_keys=True, allow_nan=False, ensure_ascii=False, indent=2) + "\n").encode()


def inputs(media, spec, station, tool):
    # The original station builder checks the entire pyz, the installation ZIP and the QA sources.
    issued = list(islice(vm.inputs(media, spec, station), 2))
    _require([name for name, _ in issued] == [vm.TOOL, vm.fresh.package("standard")["name"]], INVALID)
    yield from issued
    yield TOOL, vm.arm.checked(tool, PIN, 1 << 20)
    yield "diagnose82_guest.py", vm.arm.checked(HERE / "diagnose82_guest.py", GUEST, 32 << 10)
    yield "fast_update_trial", DRIVER


def transport(tool):
    # Bind the new input/output formats on a private copy. Keep the original .62 gate intact.
    source = spec_from_file_location("_diagnosis_transport", HERE / "station62.py")
    runner = module_from_spec(source)
    source.loader.exec_module(runner)
    runner.inputs = lambda media, spec, raw: inputs(media, spec, raw, tool)
    runner.verify = verify
    return runner


def observation(data, receipt):
    """Keep only checked public fields. The tool may add private diagnostic details."""
    expected = dict(schema="autograde.web-diagnosis.v1", release="R10.49.62", edition="standard",
                    target=vm.TARGET, station_sha256=vm.TOOL_PIN, server_sha256=receipt["classroom"]["sha256"],
                    synthetic=True, production_approved=False, code="passed", ok=True, stage="verified",
                    scores=receipt["portal_and_api_history"], previous_best=receipt["previous_best"],
                    restored=True, verified=True, node_version="v26.15.1")
    _require(type(data) is dict, INVALID)
    exact({k: data.get(k) for k in expected}, expected, "diagnosis")
    for key in ("signed", "external_google_account_tested", "physical_hardware_verified"):
        _require(data.get(key, False) is False, INVALID)
    runs = data.get("runs")
    _require(type(runs) is list and len(runs) == 2, INVALID)
    checked = []
    for item, phase in zip(runs, ("initial", "restored")):
        _require(type(item) is dict and item.get("phase") == phase and item.get("stop_requested") is True
                 and type(item.get("value")) is int and (item.get("result"), item["value"]) in
                 (("exit", 0), ("exit", 143), ("signal", 15)), INVALID)
        checked.append({k: item[k] for k in ("phase", "result", "value", "stop_requested")})
    return dict(expected, runs=checked)


def read_slots(raw, lines, listing):
    _require(len(raw) == vm.run.DISK_SIZE and raw[:10].isdigit() and lines[-2:] == ["VZ OK", "STOP"]
             and any(s.startswith('PRETTY_NAME="Ubuntu 24.04') for s in lines)
             and any(s.startswith("Linux ") and s.endswith(" aarch64") for s in lines)
             and "HALT" not in lines and not any(s.startswith("FAIL ") for s in lines), INVALID)
    system = [s for s in lines if s.startswith("OFFLINE ")]
    _require(len(system) == 1 and re.fullmatch(r"OFFLINE arm64 linux/arm64 v26\.15\.1 Python 3\.12\.\d+",
                                             system[0]), INVALID)
    events = [row[66:] + ": OK" for row in listing.decode().splitlines()] + system
    events += [f"CHECK {stage} {code}" for stage, code in OUTCOMES.items()]
    blobs = {}
    end = 10
    for index, name in enumerate(SLOTS, 1):
        start = index * vm.run.SLOT
        blob = raw[start:start + vm.run.SLOT].rstrip(b"\0")
        _require(not any(raw[end:start]) and 0 < len(blob) < vm.run.SLOT, INVALID)
        end = start + len(blob)
        events.append(f"{digest(blob)}  {name}")
        blobs[name] = blob
    tail = ["FINISHED", "[VM] trial result 0", "0", "[VM] complete", "[VM] stopping engine"]
    _require(not any(raw[end:]) and "\n".join(tail) in "\n".join(lines), INVALID)
    _require(events == [s for s in lines if s.startswith(("CHECK ", "OFFLINE ")) or s.endswith(": OK")
                        or re.match("[a-f0-9]{64}  ", s)] and
             [s for s in lines if s.startswith("[VM] trial result ")] == [tail[1]], INVALID)
    return blobs


def validate(blobs, spec, pin):
    def row(name):
        return json.loads(blobs[name + ".json"], object_pairs_hook=_unique)

    _require(pin == vm.TOOL_PIN and set(blobs) == set(SLOTS), INVALID)
    for stage, code in OUTCOMES.items():
        if stage in ("diagnose", "recheck"):
            continue
        if stage in ("grader", "install", "probe"):
            expected = dict(release=spec["release"], target=vm.TARGET, edition="standard", code=code, ok=True,
                            runner_image=spec["runner_image"], production_approved=False)
        else:
            ok = stage != "missing"
            expected = dict(cpu="arm64", code=code, ok=ok, release=spec["release"], edition="standard" if ok else None,
                            message=vm.field.HINTS[code], signed=False, production_approved=False,
                            external_google_account_tested=False, physical_hardware_verified=False)
        exact(row(stage), expected, stage)
    receipt = vm.field.receipt(blobs["receipt.json"], spec, "standard")
    expected = vm.fresh.expected("standard")
    del expected["classroom"]["grader_checks"]  # Checked above in the three separate grader responses.
    exact(receipt, expected, "original")
    outputs = vm.field.outputs(receipt, spec, pin)
    _require(all(outputs[name] == blobs[name] for name in FILES), INVALID)
    diagnosis = row("diagnosis")
    _require(encode(diagnosis) == encode(row("diagnose")) == encode(row("recheck")), INVALID)
    return observation(diagnosis, receipt), outputs


def verify(home, spec, pin, listing, *, publish=False):
    vm.run.x86_host.private(home)
    _require(_read(home / "staged.sha256", 4096) == listing, INVALID)
    log = _read(home / "guest.log", 256 << 10)
    raw = _read(home / "report.raw", vm.run.DISK_SIZE)
    blobs = read_slots(raw, log.decode().splitlines(), listing)
    diagnosis, outputs = validate(blobs, spec, pin)
    folder = home / "rehearsal"
    if publish:
        folder.mkdir(mode=0o700)
        for name, blob in outputs.items():
            receive._write(folder / name, blob)
        receive._write(home / "diagnosis.json", encode(diagnosis))
    _require(vm.field.recheck(folder, spec, pin) == "standard"
             and all(_read(folder / name, vm.REPORT_LIMIT) == blob for name, blob in outputs.items())
             and _read(home / "diagnosis.json", 64 << 10) == encode(diagnosis), INVALID)
    return dict(mode="diagnose", virtual_machine=True, external_google_account_tested=False,
                physical_hardware_verified=False, signed=False, passed=True, synthetic=True, production_approved=False,
                release=spec["release"], target=vm.TARGET, edition="standard", tool_sha256=PIN, program_sha256=pin,
                inputs_sha256=digest(listing), guest_log_sha256=digest(log), report_disk_sha256=digest(raw),
                receipt_sha256=digest(outputs["receipt.json"]), diagnosis_sha256=digest(encode(diagnosis)),
                original_result_rechecked=True, diagnosis_rechecked=True,
                grader_checks=["needs_grader", "verified", "installed", "ready"])


def run(runner, args):
    home, media, checker = args.output, args.media, args.checker
    _, _, listing = runner.stage(media, checker)
    if args.check_inputs:
        return dict(inputs_sha256=digest(listing))
    guest = home / "guest"
    if args.node:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64" and args.node.is_file()
                 and args.node.resolve(strict=True) == args.node, "Use Apple Silicon and the Linux ARM64 Node archive")
        with qa_run.attempt(home, media) as (work, report):
            base = work / "base"
            vm.plan._command("practice/prepare.py", "arm64", base, "--node", args.node)
            inventory = vm.plan.inventory(work)
            result, size = runner.run_guest(guest, media, checker, base)
            _require(digest(listing) == result["inputs_sha256"] and runner.recheck(guest, media, checker) == result
                     and vm.plan.inventory(work) == inventory, INVALID)
            report.update(result, clone_and_input_bytes=size, base_bytes=inventory[1],
                          temporary_file_bytes=inventory[1] + size)
            free = shutil.disk_usage(home).free
        vm.arm.report_cleanup("시험용 기본 디스크와 준비 파일", inventory[1], free, shutil.disk_usage(home).free)
    result = runner.recheck(guest, media, checker)
    receipt = json.loads(_read(home / "verified.json", 64 << 10), object_pairs_hook=_unique)
    sizes = {k: receipt.get(k) for k in ("base_bytes", "clone_and_input_bytes", "temporary_file_bytes")}
    _require(all(type(v) is int and v > 0 for v in sizes.values()) and not any(home.glob("work-*"))
             and sizes["base_bytes"] + sizes["clone_and_input_bytes"] == sizes["temporary_file_bytes"], INVALID)
    exact(receipt, dict(result, **sizes), "verified")
    summary = json.loads(_read(home / "summary.json", 64 << 10), object_pairs_hook=_unique)
    exact(summary, dict(receipt, scratch_removed=True), "summary")
    return summary


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=_cli_path)
    for name in ("media", "checker", "tool"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-inputs", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--node", type=_cli_path)
    args = parser.parse_args()
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
             and sys.dont_write_bytecode and os.getuid() == os.geteuid() != 0, "Use Python 3.12 -ISB")
    _require(args.sha256 == PIN and args.tool.name == TOOL and args.output.resolve() == args.output
             and all(p.resolve(strict=True) == p and not args.output.is_relative_to(p)
                     for p in (args.media, args.checker, args.tool.parent)), INVALID)
    print(json.dumps(run(transport(args.tool), args), sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
