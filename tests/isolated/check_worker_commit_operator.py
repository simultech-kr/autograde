"""Run the six SQLite interruption cases against the wheel in both operator ZIPs.

The older release checker expects six OS-specific outer archives. These kits
ship a single portable ZIP per edition. Keep that checker and its pins intact.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import stat
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_worker_commit_release import DRILL
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read, _require


RELEASE = "9c946deca27903c5a3622fab594e492ad7f8022fa70976640498ed05fd8b82eb"
REPLACEMENT = "51d0c401fa30ef1bcb2d9fbb81c5f2eb9a7d32c5c81489bc9fd042eea85dabe2"
START = "c703d34c5c7d9fb54e59504ec62c3f04fc82db489a332e8f0d3da8080af84059"
WHEEL = "7761ef1882fb46e810c4099c79d7a117a4c40a48d331cc0ecdde8ceafbfda8e1"
ADMISSION = "e9b6eb61eb647801f9cec1db2f2618dc6bfb3a93764b515dcf34e9efd7098619"
ADMISSION_WHEEL = "167e581d8eafc8b37ca253d70d90b4b8fb6242b8d409a0b4a908e9c1d64b4a85"
GUIDES = {REPLACEMENT: START, ADMISSION: "5b626a0fcbe488139384277fd07a4b2f63699ee71c0aea6a1231659fea009db1"}
CASES = sorted([
    *(f"test_restart_before_and_after_sqlite_commit[{key}]" for key in
      ("before-graded-running", "after-graded-graded", "before-published-graded", "after-published-published")),
    *(f"test_restart_while_authorizing_retry[{phase}]" for phase in ("before", "after")),
])


def reviewed_wheel(media):
    raw = _read(media / "release.json", 8192)
    pin = sha256(raw).hexdigest()
    _require(pin == RELEASE or pin in GUIDES, "Unexpected release manifest")
    expected = ADMISSION_WHEEL if pin == ADMISSION else WHEEL
    if pin in GUIDES:
        _require(sha256(_read(media / "START.html", 128 << 10)).hexdigest() == GUIDES[pin], "Installer guide changed")
    release = json.loads(raw)
    wheels, archives = {}, {}
    for edition in ("standard", "google"):
        info = release["editions"][edition]
        package = _read(media / info["file"], 34 << 20)
        archives[edition] = sha256(package).hexdigest()
        _require(archives[edition] == info["zip_sha256"], "Operator ZIP mismatch")
        files = verified_server(BytesIO(package), edition, info["server_sha256"])
        inner = json.loads(files["RELEASE.json"])
        _require(inner["source_commit"] == release["source_commit"] and
                 sha256(files["source/.autograde-source-manifest.json"]).hexdigest()
                 == inner["manifest_sha256"] == info["manifest_sha256"], "Server source mismatch")
        [wheel] = [data for name, data in files.items() if name.endswith(".whl")]
        _require(sha256(wheel).hexdigest() == info["wheel_sha256"] == inner["wheel_sha256"] == expected,
                 "Unexpected grading wheel")
        wheels[edition] = wheel
    _require(wheels["standard"] == wheels["google"], "Operator editions require separate drills")
    return wheels["standard"], dict(source_commit=release["source_commit"], release_sha256=pin,
                                     zip_sha256=archives, wheel_sha256=expected)


def run(media, output):
    _require(os.name == "posix" and os.getuid() != 0 and __debug__, "Use a regular POSIX account with assertions")
    wheel, pins = reviewed_wheel(media)
    with qa_run.attempt(output, media) as (scratch, result):
        modules, xml = scratch / "modules", scratch / "tests.xml"
        with ZipFile(BytesIO(wheel)) as archive:
            archive.extractall(modules)
        # The drill checks both parent and multiprocessing child import paths.
        # No editable checkout, student directory or host pytest plugin is used.
        env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL") if k in os.environ}
        env.update(PYTHONPATH=str(modules), AUTOGRADE_WORKER_TEST_ROOT=str(modules),
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
                   HOME=str(scratch), TMPDIR=str(scratch))
        fixtures = (DRILL, HERE / "test_fixed_stdio_capacity.py", HERE / "test_fixed_stdio_acceptance.py")
        digests = {f.name: sha256(_read(f, 256 << 10)).hexdigest() for f in fixtures}
        with (scratch / "tests.log").open("xb") as log:
            subprocess.run([sys.executable, "-P", "-B", "-m", "pytest", "-q", "--noconftest",
                            "-p", "no:cacheprovider", "--basetemp", scratch / "data", "--junitxml", xml, DRILL],
                           cwd=scratch, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=180, check=True)
        count = qa_run.verified_cases(xml, [DRILL])
        cases = ElementTree.parse(xml).findall(".//testcase")
        _require(count == len(CASES) and sorted(c.attrib["name"] for c in cases) == CASES
                 and all(len(c) == 0 for c in cases), "Missing or skipped commit boundary")
        _require(reviewed_wheel(media) == (wheel, pins) and all(
            sha256(_read(f, 256 << 10)).hexdigest() == digests[f.name] for f in fixtures),
            "Delivery or drill changed while testing")
        result.update(pins, host=platform.system(), machine=platform.machine(), python=platform.python_version(),
                      sqlite=sqlite3.sqlite_version, cases=CASES, tests=count, fixture_sha256=digests,
                      synthetic_grader=True, public_network=False, oci_execution=False, physical_seats=False,
                      google_login_tested=False, wheel_runs=1, passed=True, production_approved=False,
                      temporary_file_bytes=sum(s.st_size for p in scratch.rglob("*")
                                               if stat.S_ISREG((s := p.lstat()).st_mode)))
    _require(json.loads(_read(output / "summary.json", 8192)) == dict(result, scratch_removed=True),
             "Recovery report mismatch")
    return count


def _verify_replacement(proof):
    originals = proof["original"]
    _require(originals["students"] == proof["student_sessions_denied"] == proof["foreign_source_denials"] == 40
             and originals["receipts"] == originals["published"] == originals["archives"] == proof["source_downloads"] == 80
             and originals["source_bytes"] > 0 and re.fullmatch(r"[a-f0-9]{64}", originals["sha256"])
             and proof["ide_tokens_denied"] == 20 and proof["exports"] == ["latest", "best"]
             and (proof["resubmission_score"], proof["previous_best"]) == (60, 100)
             and proof["replacement_backup_receipts"] == 81 and proof["separate_physical_host"] is False
             and all(proof[key] is True for key in (
                 "original_and_restored_match", "instructor_session_denied", "blocked_bad_digest",
                 "protected_setup", "direct_launch_denied", "report_checked", "restored_stopped",
                 "after_deadline", "separate_database")), "Incomplete replacement drill")


def verify_records(media, records):
    """Recheck the existing release and results with no scratch tree or running portal."""
    _, pins = reviewed_wheel(media)
    for edition, pin in pins["zip_sha256"].items():
        report = json.loads(_read(records / f"{edition}.json", 128 << 10))
        _require(report["archive_sha256"] == pin and report["operator_zip"] == edition
                 and report["source_commit"] == pins["source_commit"] and report["wheel_sha256"] == pins["wheel_sha256"]
                 and report["passed"] is True and report["production_approved"] is False
                 and report["synthetic"] is True and report["scratch_removed"] is True
                 and report["admission_check_passed"] is True and report["rejected_upload_persisted"] is False,
                 "Installation evidence does not match the release")
        _require(report["students"] == 40 and report["web"] == report["ide"] == 20
                 and report["submissions"] == report["published"] == report["receipt_lookups"]
                 == report["verified_backup_receipts"] == 80 and report["replays"] == 8
                 and report["lookup_after_deadline"] is True and report["exports"] == ["latest", "best"]
                 and 0 < report["unpublished_on_restart"] <= report["unpublished_on_stop"] <= 40
                 and 0 <= report["second"]["min_remaining_seconds"] <= report["second"]["max_remaining_seconds"] <= 25.1
                 and report["timing"]["submissions"] == 40 and report["worker_count"] == 2,
                 "Classroom exercise incomplete")
        replacement = pins["release_sha256"] in GUIDES
        if replacement:
            _verify_replacement(report["replacement"])
        _require(len(report["routes"]) == (3 if replacement else 2) and all(
            len(checks[key]) >= 8 and all(value is True for value in checks[key].values())
            for checks in report["routes"] for key in ("internal", "https")), "Route checks incomplete")
    worker = json.loads(_read(records / "worker.json", 128 << 10))
    _require(all(worker[k] == v for k, v in pins.items()) and worker["passed"] is True
             and worker["scratch_removed"] is True and worker["cases"] == CASES
             and worker["tests"] == len(CASES) and worker["production_approved"] is False,
             "Worker evidence incomplete")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path, help="Folder containing release.json and both ZIPs")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, help="Run worker drill in a new evidence folder outside the delivery")
    mode.add_argument("--verify-records", type=_cli_path, help="Read existing classroom and worker records only")
    args = parser.parse_args()
    if args.verify_records:
        try:
            verify_records(args.media, args.verify_records)
        except (KeyError, TypeError, ValueError, OSError):
            parser.error("설치 ZIP 두 개와 해당 버전의 수업·복구 시험 기록을 확인하세요.")
        print(json.dumps(dict(records_verified=True, rerun=False, production_approved=False)))
    else:
        os.umask(0o077)
        print(json.dumps(dict(tests=run(args.media, args.output), passed=True, production_approved=False)))
