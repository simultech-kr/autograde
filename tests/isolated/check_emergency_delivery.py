"""Verify all saved disaster recovery trials and the exact customer ZIP without a browser or VM."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE), str(HERE.parents[1])]
import check_emergency as trial
from check_guided_records import finished, match
from check_restore_delivery_records import MODULES as BASE
from scripts import build_ubuntu_emergency as kit
from scripts.maintenance import qa_run, stable_run
from scripts.qa_files import _cli_path, _read, _require


MODULES = ["emergency_guest", "emergency_recovery", "emergency_page", "emergency_manual",
           "emergency_kit", "emergency_records", *BASE]


def summary(count):
    _require(type(count) is int and count >= 730, trial.ERROR)
    return dict(passed=True, production_approved=False, tests=count, modules=MODULES, failed=0, skipped=0, errors=0)


def units(media, output):
    with stable_run.attempt(output, media) as (scratch, proof):
        proof.update(summary(qa_run.run_tests(HERE.parents[1], media, scratch, MODULES)))
    match(finished(output), proof, "tests")
    print("Regression checks:", proof["tests"])


def verify(media, records):
    _require(media.resolve(strict=True) == media and records.resolve(strict=True) == records, trial.ERROR)
    servers = records / "servers"
    trial.vm.run(media, servers, check=True)
    outcomes = {ed: finished(servers / ed / "trial") for ed in trial.vm.EDITIONS}
    pins = {ed: row["reports"] for ed, row in outcomes.items()}
    for ed in pins:
        _require(pins[ed]["verify"] == pins[ed]["restore"] and len(set(pins[ed].values())) == 4, trial.ERROR)
    _require(set(pins["standard"].values()).isdisjoint(pins["google"].values()), trial.ERROR)
    page = kit.render()
    _require(_read(records / "recovery.html", len(page)) == page and
             _read(media / kit.PAGE, len(page)) == page, trial.ERROR)
    match(finished(records / "browser"), dict(
        passed=True, production_approved=False, release=kit.BOARD, synthetic=True, external_requests=0,
        page_sha256=sha256(page).hexdigest(), widths=[320, 375, 768, 1024, 1366], themes=["light", "dark"],
        print_mocked=True, rejected=168, views=20, report_pins=pins), "browser")
    archive = kit.package(media)
    _require(_read(media / (kit.BUNDLE + ".zip"), len(archive)) == archive, trial.ERROR)
    with ZipFile(BytesIO(archive)) as container:
        start = container.read(kit.BUNDLE + "/START.html")
        for name in (kit.PAGE, kit.NAME, kit.preparation.NAME):
            member = container.read(kit.BUNDLE + "/" + name)
            _require(member == _read(media / name, len(member)), trial.ERROR)
    match(finished(records / "manual"), dict(
        passed=True, production_approved=False, release=kit.BOARD, external_requests=0, members=13,
        anchors_checked=48, manual_views=10, local_pages=5, shell_blocks=31,
        manual_sha256=sha256(start).hexdigest(), archive_sha256=sha256(archive).hexdigest()), "manual")
    tests = finished(records / "tests")
    match(tests, summary(tests.get("tests")), "tests")
    print(kit.BOARD, "· emergency recovery · 2 editions · 30 views · tests", tests["tests"])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify", type=_cli_path)
    group.add_argument("--test-output", type=_cli_path)
    options = parser.parse_args()
    if options.verify:
        verify(options.media, options.verify)
    else:
        units(options.media, options.test_output)
