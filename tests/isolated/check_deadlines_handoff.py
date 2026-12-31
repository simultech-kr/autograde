"""Rehearse the student deadline release's signed intake with disposable test orders only."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_gradebook_handoff as base
from scripts import build_deadlines_delivery as publisher
from scripts.build_gradebook_delivery import _private
from scripts.qa_files import _cli_path, _require


def _guest():
    # The original harness independently inventories every extracted file,
    # rather than trusting a count reported by the CLI.
    trial = base.template("assisted_intake_guest").decode()
    template = "499 if edition == \"standard\" else 500"
    _require(trial.count("6927bcf50145") == 3 and trial.count(template) == 1, base.ERROR)
    trial = trial.replace("6927bcf50145", publisher.kit.LABEL)
    trial = trial.replace(template, '503 if edition == "standard" else 504')
    compile(trial, "trial.py", "exec")
    return trial.encode()


def check(media, arch):
    trial = _private(base, "9ebf28e80452d48756e40b32f2ee1d1880ef16e38ae30aec1c5a6a4d1df53a38")
    trial.publisher, trial.guest = publisher, _guest
    desk = media / publisher.FOLDER
    data = trial.check(media, desk, arch)
    _require(data["intake_release"] == publisher.kit.LABEL and data["production_approved"] is False, base.ERROR)
    if arch == "guide":
        _require(data["layouts"] == 64 and data["print_selection"] and data["keyboard"]
                 and not data["external_requests"] and not data["images"], base.ERROR)
    else:
        _require(data["temporary_removed"] and data["synthetic"] and not data["installed"]
                 and not data["publisher_verified"] and not data["institutional_approval"], base.ERROR)
        for edition, count in (("standard", 503), ("google", 504)):
            row = data["editions"][edition]
            _require(row["initial_files"] == count and row["prepared_files"] == 5
                     and row["original_unchanged"] and row["wrong_fingerprint_refused"]
                     and row["overwrite_refused"] and row["guide_commands"], base.ERROR)
    return data


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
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
