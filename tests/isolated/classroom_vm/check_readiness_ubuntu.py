"""Rehearse or verify both Ubuntu editions with fresh and in-place installations."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import readiness_ubuntu as inputs
from check_field_trial import _private_module
from scripts.qa_files import _cli_path, _require


def arm64():
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = inputs
    return host.arm64()


def amd64():
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = inputs
    runner = host.amd64()
    runner.SCHEMA = "ubuntu-readiness-x86-v1"
    return runner


def main(args):
    if args.cpu == "arm64":
        _require(args.work is None, "ARM64 uses --node or --resume.")
        return arm64().run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify)
    _require(not args.resume and args.verify == (args.work is None), "AMD64 needs --work and --node or --verify.")
    amd64().pair(args.media, args.output, args.work, args.node, verify=args.verify)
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
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    print(json.dumps(main(cli.parse_args()), sort_keys=True))
