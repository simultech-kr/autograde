"""Run the installer checks in a single private directory and retire verified test fixtures."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.maintenance import qa_run, verified_builds
from scripts.qa_files import _cli_path, _read, _require

MODULES = (
    "ubuntu_release", "publication_lesson", "publication_amd64", "publication_handoff", "publication_handout", "publication_install", "publication_move",
    "publication_operations", "publication_records", "publication_release", "offline_install", "offline_amd64",
    "offline_inputs", "offline_handout", "ubuntu_handoff", "institution_receiving", "delivery_signature_cli",
    "build_delivery_signature", "qa_run", "verified_builds", "publication_regression",
)


def _snapshot(root):
    """Remember only metadata, without following student aliases or reading their contents."""
    entries = {}
    for base, dirs, files, fd in os.fwalk(root, onerror=qa_run._propagate, follow_symlinks=False):
        entries[base] = verified_builds.stamp(os.fstat(fd))
        for name in (*dirs, *files):
            entries[os.path.join(base, name)] = verified_builds.stamp(
                os.stat(name, dir_fd=fd, follow_symlinks=False))
    return entries


def _retry(output, scratch, identities, snapshot, digest, result):
    # Same process and same private child only. No API for sweeping older work-* trees.
    expected_output, expected_root = identities
    summary = dict(result, scratch_removed=False, busy_scratch=True)
    parent = os.open(output, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        def check():
            _require(qa_run._identity(os.fstat(parent)) == qa_run._identity(output.lstat()) == expected_output
                     and qa_run._identity(scratch.lstat()) == expected_root
                     and output.resolve(strict=True) == output
                     and set(os.listdir(parent)) == {"summary.json", "verified.json", scratch.name}
                     and json.loads(_read(output / "summary.json", 65536)) == summary
                     and json.loads(_read(output / "verified.json", 65536)) == result
                     and sha256(_read(scratch / "results.xml", 8 << 20)).hexdigest() == digest
                     and _snapshot(scratch) == snapshot, "시험 자료나 경로가 변경되어 보존합니다.")

        check()
        try:
            verified_builds.wait_idle(scratch)
            check()
            verified_builds.idle(scratch)
        except verified_builds.StillOpen:
            return
        check()
        qa_run._discard(parent, scratch.name, expected_root)
        qa_run._record(parent, "cleanup.json", dict(summary, scratch_removed=True, busy_scratch=False,
                                                   cleanup_retried=True, results_sha256=digest))
    finally:
        os.close(parent)


def exercise(media, output):
    with qa_run.attempt(output, media, preserve_busy=True) as (scratch, result):
        cases = qa_run.run_tests(ROOT, media, scratch, MODULES)
        report = scratch / "results.xml"
        digest = sha256(_read(report, 8 << 20)).hexdigest()
        identities = qa_run._identity(output.lstat()), qa_run._identity(scratch.lstat())
        snapshot = _snapshot(scratch)
        try:
            # Finder and indexing services may briefly inspect synthetic .app directories.
            verified_builds.wait_idle(scratch)
        except verified_builds.StillOpen:
            # The normal commit checks handles again, recording busy_scratch if still open.
            pass
        _require(sha256(_read(report, 8 << 20)).hexdigest() == digest, "시험 기록이 달라져 원본을 보존합니다.")
        result.update(passed=True, production_approved=False, unit_tests=cases, modules=list(MODULES),
                      failed=0, errors=0, skipped=0)
    if os.path.lexists(scratch):
        _retry(output, scratch, identities, snapshot, digest, result)
    return result


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--output", required=True, type=_cli_path)
    args = cli.parse_args()
    os.umask(0o077)
    report = exercise(args.media, args.output)
    if list(args.output.glob("work-*")):
        cli.exit(2, "시험은 통과했지만 사용 중인 임시 자료를 보존했습니다. summary.json을 확인하세요.\n")
    print(report["unit_tests"], "tests passed. Verified regression scratch removed.")
