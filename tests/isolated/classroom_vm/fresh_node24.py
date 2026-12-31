"""Repeat the fixed Ubuntu x86-64 profile with the official Node v24.18.0 Linux x64 archive.

Use python3.12 -ISB with --media MEDIA and either --check-inputs,
--output NEW --work RETAINED_BUILDER --node ARCHIVE, or --output RUN --verify.
Only the host's runtime pin and exact version witness differ. Keep the
previous guest scripts, tar bytes, service rules and time limits intact.
"""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
NODE_PIN = "783130984963db7ba9cbd01089eaf2c2efb055c7c1693c943174b967b3050cb8"
NODE_SIZE = 57_224_421
TAR_PIN = "07ed7471256c1250e511f3cc730edcd81f408ded605b4940e483fe866aa60a46"
TAR_SIZE = 174_489_600
LIST_PIN = "d252a7b514a566c70c4b805a0395aff3ac04493ee3903eac83793635ac24673c"
PROFILE_PIN = "bd880d1212374fc68e17a20706039851aa3956e1a2210d6a6b0578fd64db678e"

# The earlier verifier is imported privately. Do not change its engine or
# accept the new runtime in any of the previous trials.
spec = spec_from_file_location("_node24_private_profile", HERE / "fresh_x86_profile.py")
profile = module_from_spec(spec)
spec.loader.exec_module(profile)
transport = profile.transport
host, run, PINS = transport.host, transport.run, transport.PINS
current, x86, expected = transport.current, transport.x86, transport.expected
_read, _require = profile._read, profile._require
original_profile_check = profile.check_profile
original_collect = profile.collect


def check_profile():
    original_profile_check()
    _require(sha256(_read(HERE / "fresh_x86_profile.py", 32768)).hexdigest() == PROFILE_PIN,
             "Review the prior CPU profile")
    _require(PINS == {"standard": LIST_PIN}, "Review the exact guest inputs")


def check_runtime(node):
    archive = _read(node, NODE_SIZE)
    _require(len(archive) == NODE_SIZE and sha256(archive).hexdigest() == NODE_PIN,
             "Use the pinned Node v24.18.0 Linux x64 .tar.gz, including bundled npm")


def boot(work, home, node):
    check_runtime(node)
    staged = _read(home / "input.tar", TAR_SIZE)
    _require(len(staged) == TAR_SIZE and sha256(staged).hexdigest() == TAR_PIN,
             "Guest tar must be byte-identical to the Node 26 trial")
    del staged
    profile.boot(work, home, node)


# Identical to receipt_amd64.collect with a single changed version token.
# The tests compare the two definitions to keep all checks intact.
def collect_node24(home, listing, edition):
    """Reject wrong releases, incomplete shutdown, other architectures and extra payloads."""
    run.x86_host.private(home)
    _require(sha256(listing).hexdigest() == PINS[edition] and _read(home / "staged.sha256", 16384) == listing,
             "Unexpected VM inputs")
    log = _read(home / "guest.log", 256 << 10)
    lines = log.decode().splitlines()
    _require(any(line.startswith('PRETTY_NAME="Ubuntu 24.04') for line in lines)
             and any(re.fullmatch(r"Linux \S+-generic x86_64", line) for line in lines)
             and any(line.startswith("QEMU emulator version ") for line in lines)
             and any(line.startswith("Python 3.12.") for line in lines)
             and any(line.startswith("Docker version ") for line in lines)
             and lines[-1].endswith("reboot: Power down")
             and "FINISHED\n[VM] trial result 0\n0\n[VM] complete\n[VM] stopping engine" in "\n".join(lines),
             "Incomplete x86 guest trial")
    disk = _read(home / "report.raw", run.DISK_SIZE)
    pos = 1 << 20
    raw = disk[pos:pos + run.PAYLOAD_LIMIT].rstrip(b"\0")
    _require(len(disk) == run.DISK_SIZE and re.fullmatch(rb"\d{10}\n", disk[:11]) and not any(disk[11:pos])
             and 0 < len(raw) < run.PAYLOAD_LIMIT and not any(disk[pos + len(raw):]), "Unexpected result disk")
    pin = sha256(raw).hexdigest()
    events = [name + ": OK" for name in host.base._sums(listing)]
    events += ["v24.18.0", host.ARCH_CHECK, f"START {edition}", f"{pin}  {edition}.json", f"CLEAN {edition}",
               "FINISHED", "[VM] trial result 0", "[VM] complete", "[VM] stopping engine"]
    _require(events == [line for line in lines if line in events or line.startswith(("START ", "CLEAN ",
             "[VM] trial result ")) or line.endswith((": OK", "  google.json", "  standard.json"))],
             "Check embedded input and output checksums")
    host.base._exact(host.first.fit._object(raw), expected(edition), edition)
    metadata = dict(ok=True, mode="update", edition=edition, release=current.VERSION, target=x86.TARGET,
                    synthetic=True, virtual_machine=True, tcg=True, native_hardware=False,
                    browser_tested=False, production_approved=False, external_google_account_tested=False,
                    interruption_recovery_tested=False, inputs_sha256=PINS[edition], guest_log_sha256=sha256(log).hexdigest(),
                    grader_sha256=x86.GRADER, receipts={edition + ".json": pin})
    return {edition + ".json": raw, "verified.json": (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()}


def collect(home, listing, edition):
    result = original_collect(home, listing, edition)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    _require([v for v in lines if re.fullmatch(r"v\d+\.\d+\.\d+", v)] == ["v24.18.0"],
             "Unexpected or duplicate Node version")
    info = json.loads(result["verified.json"])
    info.update(node="24.18.0", node_archive_sha256=NODE_PIN, bundled_npm="11.16.0",
                staged_tar_sha256=TAR_PIN, runtime_comparison="official-linux-x64-archive")
    result["verified.json"] = (json.dumps(info, indent=2, sort_keys=True) + "\n").encode()
    return result


private_engine = SimpleNamespace(**vars(profile.engine))
private_engine.NODE = {**profile.engine.NODE, "amd64": NODE_PIN}
profile.engine = run.x86_host = private_engine
profile.check_profile = check_profile
run.boot_x86 = boot
profile.base._read_disk = collect_node24
profile.base.collect = transport.collect = collect


def main(argv=None):
    profile.main(argv)


if __name__ == "__main__":
    os.umask(0o077)
    main()
