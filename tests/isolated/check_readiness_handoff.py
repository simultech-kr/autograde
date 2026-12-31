"""Verify the readiness intake page and rehearse isolated review orders with temporary keys."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_gradebook_handoff as previous
from scripts import build_readiness_delivery as publisher
from scripts.build_gradebook_delivery import _private
from scripts.qa_files import _cli_path, _require

# Both harness and supplier profiles stay local to this version. The original
# fixture pins the signature checks, cleanup, Bash commands and edition guards.
trial = _private(previous, "9ebf28e80452d48756e40b32f2ee1d1880ef16e38ae30aec1c5a6a4d1df53a38")
trial.publisher = publisher


def guest():
    client = previous.guest()
    before = previous.publisher.kit.LABEL.encode()
    _require(client.count(before) == 3, trial.ERROR)
    adapted = client.replace(before, publisher.kit.LABEL.encode())
    compile(adapted, "trial.py", "exec")
    return adapted


trial.guest = guest


def check(media, desk, arch):
    data = trial.check(media, desk, arch)
    _require(data["intake_release"] == publisher.kit.LABEL and data["production_approved"] is False, trial.ERROR)
    if arch == "guide":
        _require(data["layouts"] == 64 and data["print_selection"] and data["keyboard"]
                 and not data["external_requests"] and not data["images"], trial.ERROR)
    else:
        _require(data["temporary_removed"] and data["synthetic"] and data["installed"] is False
                 and data["publisher_verified"] is False and data["institutional_approval"] is False, trial.ERROR)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "desk"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    cli.add_argument("--arch", required=True, choices=("guide", "macos", "arm64", "amd64"))
    args = cli.parse_args()
    if args.arch != "guide":
        publisher.intake.environment()
    elif not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
              and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB for the guide.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    print(json.dumps(check(**vars(args)), sort_keys=True, indent=2))
