"""Run the readiness field guide's Mac Bash instructions in an isolated rehearsal."""
from argparse import ArgumentParser
from hashlib import sha256
from importlib.util import module_from_spec
import os
from pathlib import Path
import platform
import sys
import traceback
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import check_gradebook_site_install as install
import check_gradebook_site_update as change
import check_course_readiness_install as fresh
import gradebook_site_trial as trials
from scripts import build_readiness_site as site, build_readiness_update as tool
from scripts.maintenance import stable_run
from scripts.qa_files import _cli_path, _read, _require

PAIR = tool.release


def _isolated(module):
    instance = module_from_spec(module.__spec__)
    module.__spec__.loader.exec_module(instance)
    return instance


def _check(media):
    _, proof = fresh.checked(media)
    assert proof["source_commit"] == PAIR.COMMITS[2]
    editions = {key: {"installer_sha256": value["zip_sha256"]} for key, value in proof["editions"].items()}
    for edition, info in editions.items():
        assert info["installer_sha256"] == PAIR.INSTALLERS[edition, 2]
    return dict(previous=PAIR.COMMITS[1], source_commit=PAIR.COMMITS[2], editions=editions)


def location(media, version=2):
    return media / ("Autograde-Portal-Review-" + PAIR.COMMITS[version][:12]) / "candidate"


def current():
    """Run both modes without changing what earlier versions of the verifier accept."""
    clean, upgrade, trial = map(_isolated, (install, change, trials))
    source = SimpleNamespace(check=_check, location=location, snapshot=SimpleNamespace(REVIEW=1))
    for command in (clean, upgrade):
        command.site, command.release, command.trial = site, source, trial
    upgrade.run_command, upgrade.gradebook_release, upgrade.tool = clean.run_command, PAIR, tool
    trial.site, trial.release = site, PAIR
    original = trial._inputs

    def inputs(args, mode):
        # Retain all previous cache, paths and harness checks. Include the new
        # wrapper and pin the actual readiness tool in the expected receipt.
        fields = original(args, mode)
        if mode == "update":
            fields["updater_sha256"] = tool.PIN
        actual = dict(expected=fields, adapter=sha256(_read(Path(__file__).resolve(), 32768)).hexdigest(),
                      release=site.VERSION, current=site.build(args.media / site.FOLDER, check=True))
        stamp = sha256(stable_run._encoded(actual)).hexdigest()
        return dict(fields, trial_sha256=stamp)

    trial._inputs = inputs
    return clean, upgrade


def main(args):
    _require(args.mode in ("install", "update") and args.operator in ("standard", "google"), "판을 확인하세요.")
    clean, upgrade = current()
    (clean if args.mode == "install" else upgrade).run(args)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "offline", "output"):
        parser.add_argument("--" + key, type=_cli_path, required=True)
    parser.add_argument("--mode", choices=("install", "update"), required=True)
    parser.add_argument("--operator", choices=("standard", "google"), required=True)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -IB on an Apple Silicon test Mac.")
    os.umask(0o077)
    try:
        main(parser.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__)[-8:]:
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        raise SystemExit(1) from None
