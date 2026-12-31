"""Validate retained recovery evidence in memory. No Docker, VM, build or setup writes."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_install_assist as arm
import check_install_assist_x86 as x86
from scripts.delivery_signature.verify import _unique
from scripts.portal_installer.install_diagnosis import Diagnosis
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import COURSE

ERROR = "설치 도구 또는 시험 결과와 임시 파일 정리 기록이 일치하지 않습니다."


def record(path):
    return json.loads(_read(path, 96 << 10), object_pairs_hook=_unique)


def finished(folder):
    checked = record(folder / "verified.json")
    _require(checked["passed"] is True and checked["production_approved"] is False
             and record(folder / "summary.json") == dict(checked, scratch_removed=True)
             and not list(folder.glob("work-*")), ERROR)
    return checked


def verify(media, proof, program):
    machine = proof / "arm64"
    path = machine / "update.json"
    transport = arm.protocol(media, program).transport(media, release=COURSE)
    guest = transport.verify(media, "both", path)
    x86.exercise(media, program, verify=proof / "x86.json")
    pin = sha256(_read(program, 4 << 20)).hexdigest()
    handouts = record(proof / "x86.json")
    _require(guest["assist_sha256"] == handouts["inputs_sha256"][program.name] == pin, ERROR)
    base, vm = finished(machine), finished(machine / "vm")
    _require(base["receipt_sha256"] == vm["receipt_sha256"] == sha256(_read(path, 96 << 10)).hexdigest()
             and base["release"] == COURSE and base["base_disks_removed"] is True
             and base["temporary_file_bytes"] > vm["temporary_file_bytes"] > 0, ERROR)
    tests = finished(proof / "verified-tests")
    earlier = record(proof / "local-tests.json")
    _require(tests["failed"] == tests["errors"] == tests["skipped"] == 0
             and tests["unit_tests"] == earlier["tests"] and earlier["earlier_fixture_cleanup"] is True
             and sha256(_read(proof / "verified-tests/summary.json", 4096)).hexdigest()
             == earlier["final_summary_sha256"], ERROR)
    failure = record(proof / "diagnosis.json")
    check = Diagnosis()
    check.feed(b"Next.js build worker exited with code: null and signal: SIGSEGV")
    _require(failure["diagnosis"] == check.finish() and failure["cause_confirmed"] is False
             and failure["release"] == COURSE, ERROR)
    return dict(release=COURSE, assist_sha256=pin, production_approved=False,
                rejected_config_edit=True, arm64_https_lessons=sorted(guest["editions"]),
                amd64_build_only=True, original_signal_explained=False,
                unit_tests=tests["unit_tests"], scratch_removed=True,
                amd64_container_removed=handouts["temporary_container_removed"],
                arm64_vm_temporary_logical_bytes=base["temporary_file_bytes"],
                physical_space_recovered_measured=False)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    for name in ("media", "evidence", "assist"):
        cli.add_argument("--" + name, type=_cli_path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use python3.12 -ISB as the local verification account.")
    print(json.dumps(verify(args.media, args.evidence, args.assist), sort_keys=True, indent=2))
