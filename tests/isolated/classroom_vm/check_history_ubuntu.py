"""Rehearse the portal on Ubuntu ARM64 or verify the five portable records without booting a VM."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import history_ubuntu as inputs
from check_field_trial import _private_module
from scripts.qa_files import _cli_path


def arm64():
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = inputs
    return host.arm64()


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "output"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    args = cli.parse_args()
    print(json.dumps(arm64().run(args.media, args.output, node=args.node, resume=args.resume, check=args.verify),
                     sort_keys=True))
