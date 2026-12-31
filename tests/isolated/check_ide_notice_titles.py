"""Check a trusted packaged server against the local IDE extension, without launching a desktop."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated"))
import check_first_release as release
from scripts.maintenance import qa_run


def catalog_response(work):
    # Only import the application after staging the verified wheel.
    sys.path[:0] = [str(work / "src"), str(ROOT / "tests/integration")]
    import autograde
    from test_course_portal import portal, request
    from test_accepted_assignment_catalog import CATALOG, COURSE, FIRST, accept
    from test_student_portal_ux import add_assignment

    assert Path(autograde.__file__).resolve().is_relative_to(work / "src")
    with contextmanager(portal.__wrapped__)(work, None) as course:
        state = course[2][COURSE].state
        first = state.get_bundle_assignment(FIRST)
        second = add_assignment(state, first, number=2, due_at=first.due_at, title=first.title)
        accept(course)
        current = accept(course, second.assignment_id)
        status, _, body = request(course[1], CATALOG, token=current["access_token"])
        assert status == 200
        return json.dumps(dict(response=json.loads(body), title=first.title,
                               previous=FIRST, current=second.assignment_id)).encode()


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--archive", type=Path, required=True)
    cli.add_argument("--sha256", required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode):
        cli.error("Run with python -IB")
    os.umask(0o077)
    files, receipt = release.read_archive(args.archive, args.sha256)
    source, count = release.packaged_files(files, receipt["wheel_sha256"])
    ext = ROOT / "extensions/vscode"
    with qa_run.attempt(args.output, args.archive.parent, preserve_busy=True) as (work, record):
        release._stage(work, {k: v for k, v in source.items() if k.startswith("src/")})
        body = catalog_response(work)
        out = work / "compiled"
        subprocess.run(["node", "node_modules/typescript/bin/tsc", "-p", ".", "--outDir", out,
                        "--sourceMap", "false", "--incremental", "false", "--noEmitOnError"], cwd=ext, check=True)
        env = dict(os.environ, NODE_PATH=str(ext / "node_modules"))
        env.pop("NODE_OPTIONS", None)
        subprocess.run(["node", "--test", out / "test/acceptedAssignments.test.js"], cwd=work, env=env, check=True)
        subprocess.run(["node", Path(__file__).with_suffix(".cjs"), out], input=body, cwd=work, env=env, check=True)
        record.update(receipt, passed=True, synthetic=True, production_approved=False, wheel_entries=count,
                      numbered_titles=2, current_opened=True, prior_requires_new_code=True, desktop_ui=False)


if __name__ == "__main__":
    main()
