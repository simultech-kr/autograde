"""Run deadline and backup tests against each pinned portal wheel. Use the isolated QA Python."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_first_release as release
from scripts import build_portal_candidate as candidate
from scripts.maintenance import qa_run
from scripts.qa_files import _cli_path, _read, _require

MODULES = (
    "unit/test_backup_report_health.py", "unit/test_report_backup_panel.py",
    "unit/test_restore_lab_reports.py", "unit/test_deadline_lifecycle.py",
    "integration/test_archive_extensions.py", "integration/test_archive_extension_receipt.py",
    "integration/test_instructor_student_deadlines.py",
    "integration/test_individual_deadline_submission.py", "integration/test_instructor_assignment_bulk.py",
    "integration/test_instructor_assignment_deletion.py",
)
PROBE = """
from pathlib import Path
import sys
import pytest
tests = Path(sys.argv[1])
src = Path.cwd() / 'src'
sys.path[:0] = [str(src), str(tests/'integration'), str(tests/'unit'), str(tests.parent)]
import autograde
assert Path(autograde.__file__).is_relative_to(src)
status = pytest.main(['-q', '-p', 'no:cacheprovider', '--junitxml=cases.xml',
                      *[str(tests / path) for path in sys.argv[2:]]])
if status:
    raise SystemExit(status)
loaded = {k:v for k,v in sys.modules.items() if k == 'autograde' or k.startswith('autograde.')}
for basename in ('assignment_admin', 'instructor_student_deadlines', 'operations_readiness',
                 'deployment_backup', 'backup_report_health', 'student_deadlines'):
    assert 'autograde.' + basename in loaded
assert all(Path(v.__file__).resolve().is_relative_to(src) for v in loaded.values())
"""


def exercise(work, package):
    work.mkdir(mode=0o700)
    release._stage(work, {k:v for k,v in package.items() if k.startswith("src/autograde/")})
    with (work / "trial.log").open("xb") as log:
        proc = subprocess.run([sys.executable, "-IB", "-c", PROBE, HERE.parent, *MODULES], cwd=work,
                              env=dict(PATH=os.defpath, HOME=str(work), TMPDIR=str(work), LC_ALL="C",
                                       PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1"),
                              stdin=subprocess.DEVNULL, stdout=log, stderr=log, timeout=360)
    _require(proc.returncode == 0, "Inspect the private trial log for " + work.name)
    return qa_run.verified_cases(work / "cases.xml", MODULES)


def check(folder, pin, scratch):
    candidate.verify(folder, pin)
    info = json.loads(_read(folder / "portal/release.json", 8192))
    _require(info["trial"] is True and info["production_approved"] is False
             and set(info["editions"]) == set(candidate.EDITIONS), "Verify both trial editions")
    results = {}
    for edition in candidate.EDITIONS:
        archive = folder / "portal" / f"Autograde-Portal-{edition}.zip"
        manifest = info["editions"][edition]
        files, receipt = release.read_archive(archive, manifest["zip_sha256"])
        _require(receipt["source_commit"] == info["source_commit"]
                 and all(receipt[k] == manifest[k] for k in ("wheel_sha256", "server_sha256")), "Release mismatch")
        package, count = release.packaged_files(files, receipt["wheel_sha256"])
        results[edition] = dict(receipt, wheel_files=count, tests=exercise(scratch / edition, package))
    _require(len({r["tests"] for r in results.values()}) == 1, "Compare test selection")
    candidate.verify(folder, pin)
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", required=True, type=_cli_path)
    parser.add_argument("--candidate-sha256", required=True)
    parser.add_argument("--output", required=True, type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated:
        parser.error("Run with -IB and assertions enabled")
    os.umask(0o077)
    candidate.verify(args.candidate, args.candidate_sha256)
    with qa_run.attempt(args.output, args.candidate, preserve_busy=True) as (scratch, record):
        results = check(args.candidate, args.candidate_sha256, scratch)
        record.update(passed=True, synthetic=True, production_approved=False, actual_google_signin=False,
                      candidate_sha256=args.candidate_sha256, editions=results, modules=MODULES, skipped=0)
    _require(json.loads(_read(args.output / "summary.json", 8192))["scratch_removed"] is True, "Scratch still in use")
    print("Packaged tests passed per edition:", {k:v["tests"] for k,v in results.items()})
