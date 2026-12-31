"""Check the independent .62 CLI before first class and after detached restoration.

Apple Silicon host, Python 3.12 -ISB. Use OUTPUT --media ORIGINALS --tool PYZ
--sha256 PIN and either --node LINUX_ARM64_TGZ, --check-inputs or --verify.
Verification re-reads both raw slots without provisioning or booting Ubuntu.
"""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fresh_arm64 as fresh
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

MODE = "readiness"
TOOL = "55a0c17beeafbf2a0c6504bb47a0a7f712fc2b77eb309fb929591a6d126ac292"
GUEST = "8b317e39f4250c4c63d84de2845b5b5b21fd2781c9f68eebf5d49dcec34b35c6"
LISTING = "bdc680fee275bcbe01c7c1ab304410ed706ce0f7cba35530014c61379485b4a8"
CHANGES = {
    "readiness.tool_sha256": "0" * 64, "readiness.signed": True,
    "readiness.production_approved": True, "readiness.interval_seconds": 0,
    "readiness.observations.0.routes": 16, "readiness.observations.1.passed_routes": 16,
    "readiness.observations.2.elapsed_ms": 19999, "readiness.observations.3.phase": "fresh",
    "readiness.observations.4.failed_at": None, "readiness.observations.5.completed": 2,
    "readiness.observations.5.elapsed_ms": True, "readiness.observations.5.passed_routes": 15,
}


def inventory(media, tool):
    # Check all original bytes, including the original driver, against the frozen listing.
    guest = "tests/isolated/readiness62_arm64_guest.py"
    index = {}
    for name, raw in fresh.inventory(media):
        _require(name not in index, "Repeated classroom input")
        index[name] = sha256(raw).hexdigest()
        if name == "fast_update_trial":
            raw = fresh._replace(raw.decode(), "exercise=tests/isolated/fresh_arm64_guest.py",
                                 "exercise=" + guest).encode()
        yield name, raw
    _require(sha256(fresh.arm.run.sums(index)).hexdigest() == fresh.INPUT_PIN, "Base inputs changed")
    yield guest, fresh.arm.checked(HERE / Path(guest).name, GUEST, 32 << 10)
    yield "media/Autograde-Ready-R10.49.62.pyz", fresh.arm.checked(tool, TOOL, 1 << 20)


def expected(edition, mode=MODE, release=62):
    _require((mode, release) == (MODE, 62), "Unexpected scenario")
    row = fresh.expected(edition)
    observations = []
    for phase in ("fresh", "restored"):
        for code, routes, passed in (("stopped", 0, 0), ("https", 16, 8), ("stable", 16, 16)):
            stable = code == "stable"
            observations.append(dict(
                phase=phase, code=code, routes=routes, passed_routes=passed,
                completed=3 if stable else 0, failed_at=None if stable else 1,
                elapsed_ms=lambda v, lo=20000 if stable else 0: type(v) is int and lo <= v <= 750000))
    row["readiness"] = dict(tool_sha256=TOOL, signed=False, production_approved=False,
                            required=3, interval_seconds=10, observations=observations)
    return row


def transport(tool):
    # Private instance only. Keep the original guest, validator and input pins unchanged.
    spec = spec_from_file_location("_readiness_transport", HERE / "fresh_arm64.py")
    runner = module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.MODE, runner.INPUT_PIN = MODE, LISTING
    runner.inventory = lambda media, packages=None: inventory(media, tool)
    runner.expected = expected
    runner.ALTERATIONS = {**fresh.ALTERATIONS, **CHANGES}
    return runner


def verify(runner, media, output):
    result = runner.recheck(media, output)
    receipt = json.loads(_read(output / "verified.json", 64 << 10), object_pairs_hook=_unique)
    sizes = ("base_bytes", "clone_and_input_bytes", "temporary_file_bytes")
    _require(all(type(receipt.get(k)) is int and receipt[k] > 0 for k in sizes)
             and receipt[sizes[2]] == receipt[sizes[0]] + receipt[sizes[1]], "Incomplete cleanup record")
    fresh.gate.base._exact(receipt, dict(result, passed=True, **{k: receipt[k] for k in sizes}), "receipt")
    summary = json.loads(_read(output / "summary.json", 64 << 10), object_pairs_hook=_unique)
    fresh.gate.base._exact(summary, dict(receipt, scratch_removed=True), "summary")
    _require(not any(output.glob("work-*")), "Temporary VM directory remains")
    return summary


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=_cli_path)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--tool", type=_cli_path, required=True)
    parser.add_argument("--sha256", required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--node", type=_cli_path)
    action.add_argument("--check-inputs", action="store_true")
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0,
             "Use Python 3.12 -ISB as an ordinary user")
    _require(args.sha256 == TOOL and args.tool.resolve(strict=True) == args.tool
             and args.media.is_dir() and args.media.resolve(strict=True) == args.media
             and not args.output.is_relative_to(args.media) and args.output.resolve() == args.output,
             "Check the approved tool, original media and separate output directory")
    runner = transport(args.tool)
    if args.check_inputs:
        print(sha256(runner.manifest(args.media)).hexdigest())
        return
    if args.node:
        _require(sys.platform == "darwin" and os.uname().machine == "arm64", "Apple Silicon required")
        runner.rehearse(args.media, args.output, args.node)
    with redirect_stdout(sys.stderr):
        result = verify(runner, args.media, args.output)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    os.umask(0o077)
    main()
