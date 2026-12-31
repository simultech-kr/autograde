"""Rehearse program replacement and two-way recovery on Ubuntu ARM64 or verify the portable records without booting a VM."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classwork_ubuntu as inputs
from check_field_trial import _private_module
from scripts.qa_files import _cli_path


def arm64():
    host = _private_module("check_gradebook_ubuntu")
    host.inputs = inputs
    return host.arm64()


def _record_pins(media, edition):
    """Recreate the expected input list without reading any installer or private disk."""
    if media is not None or edition not in inputs.EDITIONS:
        raise ValueError(inputs.ERROR)
    pins = {"old.zip": inputs.INSTALLERS[edition, 1], "new.zip": inputs.INSTALLERS[edition, 2],
            "update.pyz": inputs.kit.PIN, "checker.pyz": inputs.CHECKER}
    for name, body in inputs.payload("arm64", edition).items():
        if name in pins:
            raise ValueError(inputs.ERROR)
        pins[name] = sha256(body).hexdigest()
    return pins


def verify_records(output, media=None):
    host = arm64()
    if media is None:
        host.manifest = _record_pins
    return dict(host.verify(media, output), media_checked=media is not None, live_installations=0)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, help="Retained delivery directory. Optional with --verify.")
    cli.add_argument("--output", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--node", type=_cli_path)
    mode.add_argument("--resume", metavar="BLANK_SHA256")
    mode.add_argument("--verify", action="store_true")
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user.")
    os.umask(0o077)
    args = cli.parse_args()
    if args.verify:
        report = verify_records(args.output, args.media)
    else:
        if args.media is None:
            cli.error("Booting a new or resumed trial requires --media.")
        report = arm64().run(args.media, args.output, node=args.node, resume=args.resume)
    print(json.dumps(report, sort_keys=True))
