"""Private .62 load exercise. A portal user is synthetic, never a physical seat."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "tests/isolated"
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(QA)]

from scripts import station62_trial as station
from scripts.station62_trial import Stop, need, stage


def arguments(argv):
    parser = station.Parser(allow_abbrev=False, add_help=False)
    parser.add_argument("--students", choices=("20", "40"), action="append", required=True)
    counts, rest = parser.parse_known_args(argv)
    opts = station.arguments(rest)
    need(len(counts.students) == 1 and not opts.preflight, "usage")
    opts.students = int(counts.students[0])
    return opts


def require_unloaded():
    need("check_fast_classroom_upgrade" not in sys.modules and "autograde" not in sys.modules, "qa")


def exercise(opts, env):
    # refresh_capacity.exercise pins and imports the authenticated wheel, then
    # calls set_up_modules. Never load the submission client in the parent
    # interpreter or let a preflight import the checkout's autograde package.
    with stage("qa"):
        require_unloaded()
        import check_capacity_release as capacity
        import refresh_capacity as driver

        need(Path(capacity.__file__) == QA / "check_capacity_release.py"
             and Path(driver.__file__) == QA / "refresh_capacity.py", "qa")
        require_unloaded()
        load = capacity.set_up_modules
    armed = False

    def check_engine():
        nonlocal armed
        with stage("qa"):
            wheel = opts.work / "wheel/autograde/__init__.py"
            need(not armed and "check_fast_classroom_upgrade" not in sys.modules
                 and Path(sys.modules["autograde"].__file__) == wheel and wheel.resolve(strict=True) == wheel, "qa")
            load()
            need(Path(sys.modules["check_fast_classroom_upgrade"].__file__) ==
                 QA / "check_fast_classroom_upgrade.py", "qa")
        station.engine(opts.target, env)
        armed = True

    # Only observe the boundary between wheel selection and installation.
    # The two waves, grading timeouts, poll timer and measurements are unchanged.
    with stage("trial"), patch.object(capacity, "set_up_modules", check_engine):
        report = driver.exercise(opts.work, opts)
        need(armed, "qa")
    return report


def publish(opts, report):
    # The parent revalidates all aggregate fields before creating a field report.
    with stage("receipt"):
        need(report["release"] == "R10.49.62" and report["target"] == opts.target
             and report["edition"] == opts.edition and report["students"] == opts.students
             and report["synthetic"] is True and report["physical_seats"] is False
             and report["external_google_account_tested"] is False and report["production_approved"] is False
             and report["clean_stop"] is True and report["metrics"]["previous_verified"] == opts.students
             and report["refresh"]["samples"] == report["metrics"]["portal_results"] == 2 * opts.students, "receipt")
        raw = (json.dumps(report, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
        need(len(raw) <= 1 << 20, "receipt")
        with opts.output.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())


def execute(opts):
    need(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.dont_write_bytecode
         and os.getuid() == os.geteuid() != 0, "python")
    station.host_check(opts.target)
    # Fail before extracting a wheel or installing a server if the trial path is wrong.
    need(opts.work.name == "ag-setup-load", "paths")
    station.paths(opts)
    station.media(opts)
    env = station.tools()
    with stage("qa"):
        from institution_guard import exclusive_rehearsal

    with stage("ports"), exclusive_rehearsal():
        with stage("paths"):
            opts.work.mkdir(mode=0o700)
        report = exercise(opts, env)
        station.engine(opts.target, env)
        publish(opts, report)
    return "passed"


def main(argv):
    try:
        return dict(ok=True, code=execute(arguments(argv)))
    except Stop as exc:
        code = exc.args[0] if exc.args and exc.args[0] in station.ERRORS else "internal"
    except KeyboardInterrupt:
        code = "interrupted"
    except BaseException:
        code = "internal"
    return dict(ok=False, code=code)


if __name__ == "__main__":
    os.umask(0o077)
    response = os.dup(1)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    result = main(sys.argv[1:])
    os.write(response, json.dumps(result, separators=(",", ":")).encode() + b"\n")
    os.close(response)
    raise SystemExit(0 if result["ok"] else 1)
