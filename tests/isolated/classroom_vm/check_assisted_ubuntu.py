"""Rehearse the assisted tool or verify its records on Ubuntu 24.04 ARM64 or emulated AMD64."""
from argparse import ArgumentParser
from functools import partial
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import assisted_update_inputs as inputs
from check_field_trial import _private_module
from scripts.qa_files import _cli_path, _require


def arm64():
    host = _private_module("check_ubuntu_connection_update")
    host.vm = inputs.base.vm
    host.trial = inputs.base.trial
    host.vm.manifest = host.manifest = inputs.manifest
    host.vm._check_report = host.validate = inputs.validate
    return host


def amd64():
    host = _private_module("check_connection_x86")
    host.seat = host.host.seat = SimpleNamespace(
        MAC=inputs.MAC, EDITIONS=inputs.EDITIONS, CHECKER=inputs.CHECKER, IMAGE=inputs.IMAGE,
        validate=partial(inputs.validate, cpu="amd64"))
    host.inputs = partial(inputs.manifest, cpu="amd64")
    host.SCHEMA = "ubuntu-assisted-x86-v1"
    # The host receipt contains Korean diagnostics. Use exactly the bytes
    # stable_run records. Leave the guest's own report encoder untouched.
    host.encode = host.stable_run._encoded
    key = host.retry_key

    def failure_compatible(edition, work, pins, files):
        # Only the exact failure-only log patch is compatible for retirement
        # of the two earlier Google scratch copies. Receipt pins stay exact.
        if (edition == "google" and pins.get("seat_update_guest.py") ==
                "c3f47cef1b87e44de10eed3a19ac7ce8c347bd812a0bfe8280ec81d90bc54826"):
            pins = {**pins, "seat_update_guest.py": inputs.EARLY_AMD_GUEST}
        return key(edition, work, pins, files)

    host.retry_key = failure_compatible
    return host


def main(args):
    if args.cpu == "arm64":
        _require(args.work is None, "ARM64 uses --node or --resume.")
        return arm64().run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify)
    _require(not args.resume and (args.verify == (args.work is None)), "AMD64 needs --work and --node or --verify.")
    host = amd64()
    host.pair(args.media, args.output, args.work, args.node, verify=args.verify)
    return dict(passed=True, architecture="x86_64", emulated=True, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--cpu", required=True, choices=("arm64", "amd64"))
    for key in ("media", "output", "work"):
        cli.add_argument("--" + key, type=_cli_path, required=key != "work")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    options = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(main(options), sort_keys=True))
