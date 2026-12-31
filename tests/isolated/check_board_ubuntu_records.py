"""Read the classroom board's Ubuntu trial evidence without building or starting a server."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import check_guided_records as intake
from check_guided_records import finished, match, read
from scripts import build_publication_operations as ops, ubuntu_course_review as review, ubuntu_handover as guide
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, resolve


ERROR = "Ubuntu 수업 서버 시험의 판, 파일 지문과 정리 기록을 확인하세요."
PASS = dict(passed=True, production_approved=False)
TRIAL = dict(**PASS, synthetic=True, release=BOARD)


def digest(path):
    return sha256(_read(path, 128 << 10)).hexdigest()


def pair(folder, *, busy=False):
    original = read(folder / "verified.json")
    followup = dict(busy_scratch=True, scratch_removed=False) if busy else dict(scratch_removed=True)
    _require(not {"scratch_removed", "busy_scratch"}.intersection(original), ERROR)
    match(read(folder / "summary.json"), dict(original, **followup), folder.name)
    return original


def pages(media, catalog, records, manifest):
    base = media / resolve(BOARD).catalog
    reader = review.render(base, release=BOARD)
    handover = guide.render(media, catalog)
    match(pair(records / "review"), dict(
        **TRIAL, copy_mocked=True, print_mocked=True, download_checked=True, selection_fallback=True,
        options=5, external_requests=0, invalid_cases_per_screen=9, themes=["light", "dark"],
        widths=[320, 375, 768, 1024, 1280], page_sha256=sha256(reader).hexdigest(),
        tool_sha256=sha256(review.probe_bytes(base, release=BOARD)).hexdigest()), "reader")
    match(finished(records / "handover"), dict(
        **TRIAL, print_mocked=True, cli_sample="standard-arm64", simulated_variants=3, invalid_inputs=22,
        file_changes_rejected=2, manifest_sha256=manifest, external_requests=0, themes=["light", "dark"],
        widths=[320, 375, 768, 1024, 1366], page_sha256=sha256(handover).hexdigest()), "handover")
    match(digest(records / "receive.html"), digest(catalog / "RECEIVE.html"), "receive")
    for name, data in (("Readiness", reader), ("Handover", handover)):
        _require(_read(records / f"{name.lower()}.html", 128 << 10) == data, ERROR)
        _require(_read(media / f"Autograde-Ubuntu-{name}-{BOARD}.html", 128 << 10) == data, ERROR)


def earlier(records):
    # These two attempts were verified before they were idle. Check the later
    # retirement receipt separately and never relabel the original as clean.
    retired = finished(records / "retirement")
    held = records / "held"
    compare = {}
    for group, size in (("units", 49173679), ("delivery", 362147173)):
        row = pair(held / group, busy=True)
        if group == "delivery":
            match(row, finished(records / "delivery/google-arm64"), group)
        else:
            match(row, dict(finished(records / "tests"), tests=616), group)
        compare[group] = dict(logical_bytes=size, original_sha256=digest(held / group / "summary.json"))
    match(retired, dict(**PASS, attempts=compare, prior_tests=616, repeated_tests=628,
                        safety_rechecked=True, same_delivery=True), "retirement")
    match(finished(records / "staging"), dict(**PASS, synthetic=True, files=2, temporary_file_bytes=72106), "staging")
    changed = finished(records / "rejections")
    match(changed, dict(**PASS, rejected=11, fields=[
        "delivery/google-arm64/rejected", "delivery/standard-amd64/scratch_removed",
        "delivery/google-amd64/signature_verified", "delivery/standard-arm64/production_approved",
        "linux/google-amd64/network", "linux/standard-amd64/installed", "tests/modules", "tests/tests",
        "tests/errors", "pages/unexpected_requests", "pages/starts"]), "rejections")


def vm_check(media, script, *options):
    # Both verifiers create private driver modules. Keep their imports independent.
    run = subprocess.run([sys.executable, "-ISB", HERE / "classroom_vm" / script,
                          "--media", media, "--verify", *options], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, timeout=120)
    _require(run.returncode == 0, ERROR)


def arm(media, folder):
    path = folder / "update.json"
    vm_check(media, "check_publication_lesson.py", path, "--release", BOARD)
    pin = digest(path)
    inner = pair(folder / "vm")
    outer = pair(folder, busy=True)
    match(inner, dict(**PASS, receipt_sha256=pin, temporary_file_bytes=17582261750), "arm64/vm")
    match(outer, dict(**TRIAL, receipt_sha256=pin, temporary_file_bytes=34841318380,
                     base_disks_removed=True), "arm64")


def verify(media, records):
    catalog = media / f"Autograde-Ubuntu-Intake-{BOARD}"
    profile = resolve(BOARD)
    _require(ops.publish(media, media / (profile.kit + ".zip"), True, release=BOARD) == profile.operations, ERROR)
    summary = intake.verify(media, catalog, records, release=BOARD)
    pages(media, catalog, records, summary["catalog_sha256"])
    earlier(records)
    support = finished(records / "support")
    match(support, dict(**PASS, modules=["board_pair", "board_ubuntu_records", "board_course_review",
        "ubuntu_course_review", "course_x86", "ubuntu_board_release", "ubuntu_legacy_qa",
        "ubuntu_seat_release", "ubuntu_field_release", "ubuntu_ide_release"],
        tests=148, errors=0, failed=0, skipped=0), "support")
    arm(media, records / "arm64")
    vm_check(media, "check_board_pair.py", "--output", records / "amd64")
    return dict(**TRIAL, new_installations_checked=4, actual_google_signin=False,
                handover_invalid_inputs=22, intake=summary, support_tests=support["tests"], arm64_disks_removed=True,
                arm64_busy_scratch_retained=True, amd64_scratch_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ("media", "records"):
        cli.add_argument("--" + key, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as a regular user")
    print(json.dumps(verify(**vars(args)), sort_keys=True))
