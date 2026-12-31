"""Exercise a real graded return in one isolated portal build with automatic scratch retirement."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
import check_portal_layout as layout
from scripts import portal_source_bundle
from scripts.maintenance import stable_run
from scripts.qa_files import _read, _require


def helpers(with_classroom=False, with_interruption=False):
    names = [HERE / f"{name}.py" for name in (
        "check_graded_lesson", "graded_lesson", "board_seat_enrollment", "check_first_course",
        "first_course_server", "classroom_https", "check_portal_layout")]
    if with_interruption:
        names.append(HERE / "graded_interruption.py")
    if with_classroom:
        names.extend(HERE / f"{name}.py" for name in (
            "graded_classroom", "board_load_lesson", "board_load_clients", "check_board_classroom",
            "institution_capacity", "institution_capacity_export", "python_class_load"))
    names.extend(ROOT / "scripts" / f"{name}.py" for name in (
        "demo_python_class", "faculty_live", "deploy/deployment_config", "deploy/deploy", "deploy/supervisor",
        "maintenance/stable_run", "portal_source_bundle"))
    names.extend(ROOT / "config" / ("nginx-autograde-" + part + ".conf.example")
                 for part in ("portal", "next.locations"))
    return {str(p.relative_to(ROOT)): sha256(_read(p, 2 << 20)).hexdigest() for p in names}


def run(output, lab, with_classroom=False, with_interruption=False):
    from graded_lesson import verify
    from autograde.python_lab_browser import read_template, PACKAGE_SHA256

    _require(output.resolve() == output and output.is_relative_to(ROOT / "build")
             and output != ROOT / "build" and output.parent.is_dir()
             and not output.is_relative_to((ROOT.parent / "output").resolve())
             and not lab.resolve().is_relative_to(output), "Use a dedicated directory under build.")
    read_template(lab, packaged=True)
    inputs, files = portal_source_bundle.inspect(ROOT)
    tools = helpers(with_classroom, with_interruption)
    variant = b"graded-lesson-class-v1" if with_classroom else b"graded-lesson-v1"
    key = sha256(variant + (b"-interruption" if with_interruption else b"")).hexdigest()
    with stable_run.attempt(output, ROOT / "web", retry_key=key) as (stage, record):
        if stage is None:
            return
        layout.prepare(stage, files, {})
        env = dict(os.environ, CI="1", NEXT_TELEMETRY_DISABLED="1")
        for command in (["node_modules/typescript/bin/tsc", "--noEmit", "--incremental", "false"],
                        ["node_modules/next/dist/bin/next", "build", "--webpack"]):
            subprocess.run(["node", *command], cwd=stage / "web", check=True, timeout=420, env=env)
        data = verify(stage / "web", lab, with_interruption=with_interruption)
        if with_interruption:
            assert data["recovery"]["same_receipt"] and data["recovery"]["official_after"] == 4
        if with_classroom:
            from graded_classroom import verify_classroom
            data["classroom"] = verify_classroom(stage / "web", lab)
        assert inputs == portal_source_bundle.inspect(ROOT)[0] and tools == helpers(with_classroom, with_interruption)
        assert data["official"] == 3 and data["instructor_reloads"] == 0
        record.update(data, synthetic=True, passed=True, production_approved=False, inputs_sha256=inputs["inputs_sha256"],
                      tools_sha256=sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest(),
                      lab_sha256=PACKAGE_SHA256, private_data_removed=True,
                      scratch_bytes=sum(p.stat().st_size for p in stage.rglob("*") if not p.is_symlink() and p.is_file()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--with-classroom", action="store_true",
                        help="Reuse this build for a fresh 40-student, two-round class on loopback")
    parser.add_argument("--with-interruption", action="store_true",
                        help="Interrupt a fourth submission in this disposable server, restart and verify recovery")
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.name == "posix" and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as a regular user")
    os.umask(0o077)
    try:
        run(args.output.absolute(), args.lab.absolute(), args.with_classroom, args.with_interruption)
    except Exception as exc:
        # Playwright includes credentials and student identifiers in failed assertions.
        for frame in traceback.extract_tb(exc.__traceback__):
            if Path(frame.filename).is_relative_to(ROOT):
                print("FAILED", Path(frame.filename).name, frame.lineno, type(exc).__name__, flush=True)
        sys.exit(1)
