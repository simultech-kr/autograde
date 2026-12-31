"""Reconcile the two offline x86-64 lessons, preflight and previous ARM64 review without a VM."""
from argparse import ArgumentParser
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "classroom_vm"), str(HERE.parents[1])]
import check_course_x86 as vm
import check_publication_records as publication
from scripts import ubuntu_course_review as review
from scripts.maintenance import publication_regression as regression
from scripts.qa_files import _cli_path, _read, _require

MODULES = regression.MODULES + ("ubuntu_course_preflight", "ubuntu_course_review", "course_x86")
ERROR = "설치판·점검 도구·시험과 임시 파일 정리 기록을 확인하세요."


def same(actual, expected):
    _require(vm.canonical(actual) == vm.canonical(expected), ERROR)


def check(media, evidence, previous):
    catalog = media / vm.PROFILE.catalog
    prior = publication.confirm(catalog, previous, release=vm.COURSE)
    same(prior, publication.read(previous / "storage.json"))
    arm = publication.read(previous / "arm64/update.json")["guest_result"]["editions"]
    app = review.render(catalog)
    program = _read(review.PROGRAM, 32768)
    pin = sha256(program).hexdigest()
    _require(_read(media / f"Autograde-Ubuntu-Readiness-{vm.COURSE}.html", 65536)
             == _read(evidence / "readiness.html", 65536) == app and
             _read(media / f"Autograde-Ubuntu-Preflight-{vm.COURSE}.py", 32768) == program, ERROR)
    same(publication.passed(evidence / "review"), dict(
        copy_mocked=True, print_mocked=True, download_checked=True, selection_fallback=True, external_requests=0,
        themes=["light", "dark"], widths=[320, 375, 768, 1024, 1280], options=5, invalid_cases_per_screen=9,
        passed=True, production_approved=False, synthetic=True, release=vm.COURSE, scratch_removed=True,
        page_sha256=sha256(app).hexdigest(), tool_sha256=pin))
    rows = vm.catalog(media)
    same(publication.read(evidence / "blockers.json"), dict(
        passed=True, production_approved=False, release=vm.COURSE, ubuntu="24.04", arch="amd64",
        isolated_container=True, network="none", host_docker_socket=False, temporary_container_removed=True,
        archive_sha256=rows["standard"]["sha256"], tool_sha256=pin, original=["node", "npm", "docker", "port_18082"],
        hardlink=["archive", "node", "npm", "docker"], one_byte_changed=["archive", "node", "npm", "docker"]))
    tests = publication.passed(evidence / "regression")
    _require(type(tests["unit_tests"]) is int and tests["unit_tests"] >= 640, ERROR)
    same(tests, dict(passed=True, production_approved=False, unit_tests=tests["unit_tests"],
                     modules=list(MODULES),
                     failed=0, errors=0, skipped=0, scratch_removed=True))
    # A successful repeat must not make a retained failed first attempt disappear.
    first = evidence / "google-first.json"
    previous_failure = first.exists()
    if previous_failure:
        _require(sha256(_read(first, 4096)).hexdigest() ==
                 "a05413f0eaf1eaad1d5c6d4b5e62bd3f2c3cc342356d4e574c2b8950834437ce", ERROR)
    sizes = {}
    current_probe = []
    for ed in rows:
        folder = evidence / ed
        with redirect_stdout(StringIO()):
            vm.execute(media, ed, folder, verify=True)
        result = publication.passed(folder)
        installed = result["report"]["editions"][ed]
        for key in ("lesson", "rehearsal", "checks", "https", "installer_sha256", "archive_sha256",
                    "source_manifest_sha256", "release_id", "python_probe"):
            same(installed[key], arm[ed][key])
        if result["inputs"]["ubuntu_course_preflight.py"] == pin:
            current_probe.append(ed)
        sizes[ed] = result["temporary_bytes"]
    _require("google" in current_probe, ERROR)
    return dict(release=vm.COURSE, x86_emulated=True, physical_server=False, production_approved=False,
                actual_google_signin=False, synthetic=True, passed=True, arm_results_match=True,
                automated_tests=tests["unit_tests"], current_host_probe_vm=current_probe,
                google_prior_build_signal="SIGSEGV" if previous_failure else None,
                host_temporary_bytes_removed=sum(sizes.values()), host_largest_trial_bytes=max(sizes.values()),
                retained_host_scratch_bytes=0, html_bytes=len(app), python_bytes=len(program))


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--evidence", type=_cli_path)
    mode.add_argument("--regression", type=_cli_path, help="Run the scoped regression in a new private folder.")
    cli.add_argument("--previous", type=_cli_path)
    args = cli.parse_args()
    if bool(args.evidence) != bool(args.previous):
        cli.error("Supply --evidence with --previous, or --regression alone.")
    if args.regression:
        # Extend the frozen prior runner only for the duration of this dedicated process.
        regression.MODULES = MODULES
        outcome = regression.exercise(args.media, args.regression)
        if list(args.regression.glob("work-*")):
            cli.exit(2, "점유 중인 자료를 보존했습니다. summary.json을 확인하세요.\n")
        print(outcome["unit_tests"], "tests passed. Verified scratch removed.")
    else:
        print(json.dumps(check(args.media, args.evidence, args.previous), indent=2, sort_keys=True))
