"""Recheck shipped tools, service and timer, backup, live lesson after restoration, and offline UI."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(HERE.parents[1])]
import check_vault as trial
from check_emergency_delivery import MODULES as BASE
from check_guided_records import finished, match
from scripts import build_ubuntu_vault as kit
from scripts.maintenance import qa_run, stable_run
from scripts.qa_files import _read, _require, _cli_path

MODULES = ["vault", "vault_page", "vault_storage", "vault_journal", "vault_guest", "vault_units",
           "vault_kit", *BASE]


def summary(count):
    _require(type(count) is int and count >= 945, kit.ERROR)
    return dict(passed=True, production_approved=False, tests=count, modules=MODULES, failed=0, skipped=0, errors=0)


def regression(media, output):
    with stable_run.attempt(output, media) as (scratch, proof):
        proof.update(summary(qa_run.run_tests(HERE.parents[1], media, scratch, MODULES)))
    match(finished(output), proof, "tests")
    print("Regression checks:", proof["tests"])


def verify(media, records):
    _require(media.resolve(strict=True) == media and records.resolve(strict=True) == records, kit.ERROR)
    servers = records / "servers"
    trial.vm.run(media, servers, check=True)
    cli = kit.publish(media, media / kit.NAME, True)
    archive = media / (kit.BUNDLE + ".zip")
    code = kit.publish(media, archive, True)
    previous = set()
    for ed in trial.vm.EDITIONS:
        outcome = finished(servers / ed / "trial")
        pins = set(outcome["reports"].values())
        _require(len(pins) == 4 and not previous.intersection(pins) and outcome["edition"] == ed
                 and all(outcome[side][kit.NAME] == cli for side in ("source", "target")), kit.ERROR)
        previous.update(pins)
    tests = finished(records / "tests")
    match(tests, summary(tests["tests"]), "tests")
    with ZipFile(BytesIO(_read(archive, 2 << 20))) as z:
        _require(len(z.namelist()) == len(set(z.namelist())) == 17, kit.ERROR)
        start, guide = (z.read(kit.BUNDLE + "/" + f + ".html") for f in ("START", "GUIDE"))
        _require(z.read(kit.BUNDLE + "/" + kit.NAME) == _read(media / kit.NAME, 1 << 20)
                 and start == kit.render() and guide == kit.guide()["GUIDE.html"], kit.ERROR)
    match(finished(records / "browser"), dict(
        passed=True, production_approved=False, release=kit.BOARD, synthetic=True, external_requests=0,
        page_sha256=sha256(start).hexdigest(), widths=[320, 375, 768, 1024, 1366], themes=["light","dark"],
        print_mocked=True, rejected=56, views=20), "browser")
    match(finished(records / "manual"), dict(
        passed=True, production_approved=False, release=kit.BOARD, archive_sha256=code, members=17,
        shell_blocks=10, admin_shell_blocks=2, links=11, external_requests=0, views=10,
        guide_sha256=sha256(guide).hexdigest()), "manual")
    print(kit.BOARD, "· daily timer + missing storage + two recoveries · 30 views · tests", tests["tests"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify", type=_cli_path)
    group.add_argument("--test-output", type=_cli_path)
    args = parser.parse_args()
    _require(__debug__ and os.getuid() == os.geteuid() != 0, kit.ERROR)
    os.umask(0o077)
    if args.verify:
        verify(args.media, args.verify)
    else:
        regression(args.media, args.test_output)
