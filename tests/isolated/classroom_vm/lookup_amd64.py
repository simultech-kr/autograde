"""Ubuntu amd64 .62 → .63 → .62, one edition on a retained TCG builder.

Use python3.12 -ISB --media ORIGINALS --edition standard|google and either
--check-inputs, --output NEW --work BUILDER3 --node NODE_24_18_LINUX_X64_TGZ,
or --output RUN --verify. Neither preflight nor verification uses Docker.
The private builder pair is checked before and after the isolated guest.
"""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

VM = Path(__file__).resolve().parent
ROOT = VM.parents[2]


def _private(module):
    """Leave archived trial modules and their distinct evidence contracts intact."""
    spec = spec_from_file_location("_lookup_" + module, VM / (module + ".py"))
    result = module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


_paths = sys.path[:]
sys.path[:0] = [str(VM), str(ROOT)]
try:
    import fresh_node24 as runtime
    import lookup_verify
    from scripts import build_classroom62
    from scripts.portal_update import lookup_release as current, receipt_install as prior
    from scripts.qa_files import _cli_path, _read, _require
    transport = _private("receipt_amd64")
    verifier = _private("fresh_node24")
finally:
    sys.path[:] = _paths

PINS = {
    "standard": "55214202a1e34ca6c7f2948c1af4b51b6d0677921d8eba6f79da7ad400aac4d5",
    "google": "fe642b11953532f0fff88af70ebd4601e83e605f6796df1af3d344bb2fb875e2",
}
host, x86 = transport.host, transport.x86
profile = runtime.profile
run = SimpleNamespace(**vars(transport.run))
run.x86_host = runtime.private_engine
run.boot_x86 = profile.boot
diagnostics = transport.diagnostics


def guest(edition):
    source = transport.guest(edition).decode()
    # Keep the tested CPU capability checks, with no dependency on a classroom ZIP.
    reference = profile.driver().decode()
    cpu = reference[reference.index("uname -smr"):reference.index("unzip -q")]
    _require(cpu.count(profile.MARK) == 1 and cpu.endswith("\n"), "Review x86 CPU witness")
    name = f"Autograde-Compact-{edition}-{x86.TARGET}.zip"
    for old, new in (
        ("uname -smr\n", cpu),
        ("base=Autograde-Server-R10.49.61", "base=Autograde-Compact-R10.49.62"),
        (f'unzip -p "media/$base/$base-{edition}-{x86.TARGET}.zip" {name} > qa.zip', f'qa="media/$base/{name}"'),
        ("unzip -p qa.zip server.tar.gz", 'unzip -p "$qa" server.tar.gz'),
        ("receipt_vm_update.py", "lookup_vm_update.py"),
    ):
        _require(source.count(old) == 1, "Review amd64 guest bootstrap")
        source = source.replace(old, new)
    return source.encode()


def inventory(media, edition):
    _require(edition in run.EDITION and prior.VERSION == "R10.49.62"
             and current.VERSION == "R10.49.63", "Wrong upgrade pair")
    field = {}
    x86.field_inputs(media, field.__setitem__)
    yield from field.items()
    field.clear()
    index = "docs/testing/assets/compact62/SHA256SUMS"
    listing = host.accounts.checked(ROOT / index, prior.SUMS_PIN, 4096)
    yield index, listing
    folder = f"media/Autograde-Compact-{prior.VERSION}/"
    yield folder + "SHA256SUMS", listing
    kit = f"Autograde-Compact-{edition}-{x86.TARGET}.zip"
    raw = build_classroom62.server_files(media, x86.TARGET, edition)[kit]
    _require(sha256(raw).hexdigest() == host.base._compact(prior)[kit], "Unexpected .62 Compact")
    yield folder + kit, raw
    del raw
    update = f"{Path(current.UPDATE).stem}/{current.UPDATE}"
    yield "media/" + update, host.accounts.checked(media / update, current.DELIVERIES[current.UPDATE], 24 << 20)
    for name, blob in host.accounts.qa_sources(61, arm64=True, mode="update"):
        if name.endswith("/check_ubuntu_ide_release.py"):
            continue
        if name.endswith("/ide_update_payload.py"):
            blob = host.adapt(name, blob)
        if name.endswith("/check_fast_classroom_upgrade.py"):
            blob = diagnostics(blob)
        yield name, blob
    for name in ("tests/isolated/receipt_installed_files.py", "tests/isolated/receipt_vm_update.py",
                 "tests/isolated/receipt_amd64_probe.py", "scripts/portal_update/receipt_release.py",
                 "scripts/portal_update/receipt_install.py", "scripts/portal_update/lookup_release.py",
                 "tests/isolated/lookup_vm_update.py"):
        yield name, _read(ROOT / name, 64 << 10)
    yield "fast_update_trial", guest(edition)


def expected(edition):
    result = lookup_verify.expected(edition)
    kit = f"Autograde-Compact-{edition}-{x86.TARGET}.zip"
    result.update(target=x86.TARGET, tcg=True, interruption_recovery=False, missing_css_recovery=False,
                  offline_sha256=host.base._compact(prior)[kit],
                  grader=f"docker.io/library/autograde-kit-python-312-{x86.GRADER[:16]}@sha256:{x86.GRADER}")
    return result


def collect(home, listing, edition):
    result = verifier.collect_node24(home, listing, edition)
    lines = _read(home / "guest.log", 256 << 10).decode().splitlines()
    _require([v for v in lines if re.fullmatch(r"v\d+\.\d+\.\d+", v)] == ["v24.18.0"]
             and lines.count(profile.MARK) == 1 and lines.index(profile.MARK) < lines.index(f"START {edition}"),
             "Check CPU and runtime witnesses")
    info = json.loads(result["verified.json"])
    info.update(node="24.18.0", node_archive_sha256=runtime.NODE_PIN, tcg_thread="multi", vcpu=2,
                cpu_model=profile.CPU, x86_64_v2_verified=True, assembler_sha256=profile.ASSEMBLER,
                init_sha256=profile.INIT)
    result["verified.json"] = (json.dumps(info, indent=2, sort_keys=True) + "\n").encode()
    return result


# Bind only the private copies. The public runtime still checks the archived
# TCG profile and the original .62 pins. This trial pins its own inputs.
verifier.PINS, verifier.current, verifier.expected = PINS, current, expected
transport.PINS, transport.run = PINS, run
transport.inventory, transport.collect = inventory, collect
manifest, confirm = transport.manifest, transport.confirm


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--edition", choices=run.EDITION, required=True)
    parser.add_argument("--output", type=_cli_path)
    parser.add_argument("--work", type=_cli_path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--check-inputs", action="store_true")
    args = parser.parse_args(argv)
    media, home, edition = args.media, args.output, args.edition
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Run with python3.12 -ISB as a regular user")
    if not (media.is_dir() and media.resolve(strict=True) == media and bool(args.node) == bool(args.work)
            and bool(home) != args.check_inputs):
        parser.error("Use physical media, --output except for --check-inputs, and --work only with --node")
    runtime.check_profile()
    listing = manifest(media, edition)
    if args.check_inputs:
        print(json.dumps(dict(inputs_sha256=PINS[edition], guest_started=False, production_approved=False)))
        return
    _require(home.resolve() == home and home.parent.resolve(strict=True) == home.parent
             and not home.is_relative_to(media), "Use a separate physical trial directory")
    if args.node:
        _require(not os.path.lexists(home) and not home.is_relative_to(args.work.parent)
                 and not media.is_relative_to(args.work) and not args.work.is_relative_to(media),
                 "Use a new output outside previous runs")
        runtime.check_runtime(args.node)
        identity = profile.trusted(args.work)
        transport.rehearse(home, media, edition, args.work, args.node)
        _require(profile.trusted(args.work) == identity, "Builder changed")
    confirm(home, listing, edition)
    print(f"Verified Ubuntu amd64 .62 → .63 → .62 for {edition}")


if __name__ == "__main__":
    os.umask(0o077)
    main()
