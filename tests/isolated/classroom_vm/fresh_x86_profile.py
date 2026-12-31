"""Ubuntu x86-64 R10.49.62 fixed CPU trial with the retained disposable builder.

Use Python 3.12 -ISB --media PATH --check-inputs, or --output NEW --node TGZ
--work PRIVATE_BUILDER to run, or --output RUN --verify to verify the result.
No image setup or retirement is permitted by this entry point.
"""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
_paths = sys.path[:]
sys.path.insert(0, str(HERE))
try:
    from x86_kernel81 import TRACE, REPORT
    spec = spec_from_file_location("_profile_fresh_amd64", HERE / "fresh_amd64.py")
    base = module_from_spec(spec)
    spec.loader.exec_module(base)
finally:
    sys.path[:] = _paths

_require, _read, change = base._require, base._read, base.fresh._replace
engine = base.host.run.x86_host
transport = base.transport
CPU = "Nehalem-v1"
MARK = "TCG multi · Nehalem-v1 · 2 vCPU · x86-64-v2"
PIN = "d252a7b514a566c70c4b805a0395aff3ac04493ee3903eac83793635ac24673c"
ASSEMBLER = "180569baa23edb349723bc4b5ae3e50ba9c867cc2942ac1c19d9232740d95c8a"
INIT = "0773adde9249fffb3b0c9c5e830d177432c7b143cd3cd60ee78ca9166abce7f8"
REFERENCES = (
    ("retry3-before.json", "5ccc5cc3ac972abc25f78aab663e1fabe1fe5605c3e62d96477c8dc986939270"),
    ("retry4-before.json", "fea1464c9277d47ea6242f291ca63c45faae7d34f7d36d63dae5a9ae3f013670"),
)


def trusted(work):
    observed = base.host.builder_identity(work)
    digest = sha256(repr(observed).encode()).hexdigest()
    for filename, pin in REFERENCES:
        record = _read(work.parent / filename, 4096)
        _require(sha256(record).hexdigest() == pin and json.loads(record)["builder"] == digest,
                 "Builder ownership or original identity changed")
    for arch in ("amd64", "arm64"):
        engine.image(work, engine.Engine(engine.stamp(work), arch))
    return observed


previous = base.driver


def driver():
    check = """grep -qx 0-1 /sys/devices/system/cpu/online
test "$(grep -c '^flags' /proc/cpuinfo)" = 2
for feature in lm cx16 lahf_lm popcnt pni ssse3 sse4_1 sse4_2; do
    test "$(grep '^flags' /proc/cpuinfo | grep -cw "$feature")" = 2
done
if grep '^flags' /proc/cpuinfo | grep -qw avx; then exit 1; fi
echo '""" + MARK + "'"
    return change(previous().decode(), "grep -qx 0 /sys/devices/system/cpu/online\necho '" + MARK + "'", check).encode()


def assemble():
    source = _read(HERE / "x86_assemble", 16384)
    _require(sha256(source).hexdigest() == "b0fe456268d2a38fa677a17cb64053e6a7534742f117b12bd0f935066ea65750",
             "Review x86 VM settings")
    text = change(source.decode(), "truncate -s 12G system.raw", "truncate -s 16G system.raw")
    return change(text, "-cpu max -smp 4", "-cpu " + CPU + " -smp 2").encode()


def init():
    script = engine.init_script().decode()
    script = change(script, "runuser -u ubuntu", TRACE + "\nrunuser -u ubuntu")
    return change(script, "log 'stopping engine'", "log 'stopping engine'\n" + REPORT).encode()


def check_profile():
    verifier = ROOT / "docs/testing/assets/fresh80-amd/verifier.sha256"
    raw = _read(verifier, 4096)
    pins = base.host.base._sums(raw, "f49156d9e829259a2daa09767e4cee332b2ba861e772e705d70566904a609dda")
    for key, pin in pins.items():
        _require(sha256(_read(ROOT / key, 32768)).hexdigest() == pin, "Check the earlier verifier")
    _require(sha256(assemble()).hexdigest() == ASSEMBLER and sha256(init()).hexdigest() == INIT,
             "Review emulator profile")


def boot(work, home, node):
    runtime = _read(node, 96 << 20)
    _require(sha256(runtime).hexdigest() == engine.NODE["amd64"], "Use the reviewed Linux Node archive")
    check_profile()
    files = {"ag-init": init(), "ag-trial": base.host.run.GUEST.encode(),
             "node.tgz": runtime, "assemble": assemble()}
    with TemporaryDirectory(dir=home) as tmp:
        root = Path(tmp)
        for name, data in files.items():
            (root / name).write_bytes(data)
        engine.system(work, home, [*(root / name for name in files), home / "input.tar"])


def collect(home, listing, edition):
    result = base_collect(home, listing, edition)
    info = json.loads(result["verified.json"])
    info.update(tcg_thread="multi", vcpu=2, cpu_model=CPU, x86_64_v2_verified=True,
                assembler_sha256=ASSEMBLER, init_sha256=INIT)
    result["verified.json"] = (json.dumps(info, indent=2, sort_keys=True) + "\n").encode()
    return result


base_collect = base.collect
base.collect = transport.collect = collect
base.SERIAL = MARK
base.driver = driver
transport.PINS = {"standard": PIN}
transport.run.boot_x86 = boot


def main(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output", "work"):
        cli.add_argument("--" + key, required=key == "media", type=base._cli_path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-inputs", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--node", type=base._cli_path)
    args = cli.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    if (bool(args.node) != bool(args.work) or bool(args.output) == args.check_inputs
            or args.media.resolve(strict=True) != args.media or not args.media.is_dir()):
        cli.error("Use physical media, --output outside it, and --work only when booting")
    check_profile()
    listing = transport.manifest(args.media, "standard")
    if args.check_inputs:
        print(PIN)
        return
    home = args.output
    _require(home.resolve() == home and not home.is_relative_to(args.media), "Choose a separate trial directory")
    try:
        if args.node:
            _require(not os.path.lexists(home) and home.parent.resolve(strict=True) == home.parent
                     and not home.is_relative_to(args.work.parent) and not args.media.is_relative_to(args.work),
                     "Use new output outside previous runs")
            identity = trusted(args.work)
            transport.rehearse(home, args.media, "standard", args.work, args.node)
            _require(identity == trusted(args.work), "Builder changed")
        transport.confirm(home, listing, "standard")
    except base.RestoredStartRetried:
        cli.exit(2, "Restored service needed a retry. Preserve the trial.\n")
    print("Verified the isolated x86-64-v2 trial. Production approval is separate.")


if __name__ == "__main__":
    os.umask(0o077)
    main()
