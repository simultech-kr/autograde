"""Offline field check for trusted trial and R10.49.59 wheels on both editions.

Run with Python 3.12 on Apple Silicon, uv, Chrome and a QA venv containing pytest
and Playwright. Pass the media root and a new output directory. Recover the
two pinned tarballs from the .60 update. The tests use installed
application code. Loopback HTTP and synthetic readiness probes need no school host.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.build_classroom55 import checked
from scripts import build_portal_trial as trial
from scripts.maintenance.qa_run import attempt, verified_cases
from scripts.portal_update import field_release, refresh_release as prior
from scripts.qa_files import _cli_path


WHEEL_NAME = "school_autograde-0.1.0-py3-none-any.whl"
UNIT = ("restore_students", "restore_students_publications", "restore_lab_reports",
        "restore_submission_history", "backup_health", "recovery_report")
HTTP = ("student_browser_sessions", "student_shared_browser")
ADMIN = ("operations_browser", "operations_readiness_http")
BOOT = """
from pathlib import Path
import json, sys
import autograde
prefix = Path(sys.prefix).resolve()
def installed():
    names = [name for name, m in sys.modules.items()
             if (name == 'autograde' or name.startswith('autograde.'))
             and getattr(m, '__file__', None)
             and not Path(m.__file__).resolve().is_relative_to(prefix)]
    assert not names, names
installed()
sys.path.extend(sys.argv[1:4])
del sys.argv[1:4]
"""
RUN_CASES = BOOT + """
import pytest
status = pytest.main(sys.argv[1:])
installed()
sys.exit(status)
"""
RUN_BROWSER = BOOT + """
import check_backup_readiness_ui, check_recovery_report_ui
check_recovery_report_ui.run(Path(sys.argv[1]), Path(sys.argv[2]))
check_backup_readiness_ui.run(Path(sys.argv[3]))
installed()
"""


def digest(data):
    return sha256(data).hexdigest()


def dependencies(media, edition, packages):
    name = f"Autograde-Server-{prior.VERSION}-{edition}-macos-arm64.zip"
    with ZipFile(BytesIO(checked(media / name, prior.DELIVERIES[name], 130 << 20))) as outer:
        inner, = [k for k in outer.namelist() if k.endswith("macos-arm64.zip")]
        with ZipFile(BytesIO(outer.read(inner))) as kit:
            with ZipFile(BytesIO(kit.read("packages.zip"))) as wheels:
                for filename in wheels.namelist():
                    if filename.startswith("wheels/") and filename.endswith(".whl"):
                        with (packages / Path(filename).name).open("xb") as local:
                            local.write(wheels.read(filename))
            archive = kit.read("server.tar.gz")
            assert digest(archive) == prior.ARCHIVES[edition]
            return archive


def install(data, folder, packages, run, *, old):
    folder.mkdir()
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        for name in ("server-requirements.txt", WHEEL_NAME):
            member = archive.getmember("Autograde-Institution-Python/source/release/" + name)
            assert member.isfile() and member.size < 16 << 20
            (folder / name).write_bytes(archive.extractfile(member).read())
    wheel = folder / WHEEL_NAME
    pin = digest(wheel.read_bytes())
    if old:
        assert pin == prior.WHEEL
    else:
        assert pin == field_release.WHEEL
        with ZipFile(wheel) as z:
            for entry in ("backup_health", "restore_students", "backup_reports", "restore_counts",
                          "recovery_report", "backup_integrity", "operations_cli", "operations_web",
                          "operations_live_browser", "operations_live_view", "student_portal_api"):
                source = "autograde/" + entry + ".py"
                assert z.read(source) == (ROOT / "src" / source).read_bytes(), entry
    venv = folder / "venv"
    run("uv", "venv", "--offline", "--python", sys.executable, venv)
    python = venv / "bin/python"
    cmd = ("uv", "pip", "install", "--offline", "--no-index", "--python", python)
    run(*cmd, "--require-hashes", "--find-links", packages, "-r", folder / "server-requirements.txt")
    run(*cmd, "--no-deps", wheel)
    run("uv", "pip", "check", "--offline", "--python", python)
    return python, pin


def check(edition, media, trials, pin, scratch):
    import pytest
    qa = Path(pytest.__file__).resolve().parents[1]
    home = scratch / "home"
    packages = scratch / "packages"
    home.mkdir()
    packages.mkdir()

    def run(*cmd):
        env = dict(PATH=os.environ["PATH"], HOME=str(home), TMPDIR=str(scratch), UV_NO_CONFIG="1",
                   UV_NO_CACHE="1", UV_OFFLINE="1", UV_PYTHON_DOWNLOADS="never",
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        result = subprocess.run(cmd, cwd=scratch, capture_output=True, env=env, timeout=300)
        if result.returncode:
            raise RuntimeError((result.returncode, result.stdout[-1400:], result.stderr[-900:]))
        return result.stdout.decode()

    data = checked(trials / f"Autograde-Operations-{edition}-trial.tar.gz", pin, 16 << 20)
    old = dependencies(media, edition, packages)
    baseline, _ = install(old, scratch / "baseline", packages, run, old=True)
    current, wheel_pin = install(data, scratch / "current", packages, run, old=False)
    print(edition, "both installations passed dependency checks", flush=True)
    tests = ROOT / "tests"
    runner = (current, "-IB", "-c")
    paths = (qa, tests / "isolated", ROOT)
    counts = {}

    def cases(label, *args):
        xml = scratch / (label + ".xml")
        log = run(*runner, RUN_CASES, *paths, "-qs", "--tb=short", "-p", "no:cacheprovider",
                  "--basetemp", scratch / label, "--junitxml", xml, *args)
        counts[label] = verified_cases(xml, [p for p in args if isinstance(p, Path) and p.suffix == ".py"])
        print(edition, label, counts[label], flush=True)
        return log

    output = cases("migration", tests / "isolated/test_installed_recovery.py", "--recovery-python", current,
                   "--recovery-baseline-python", baseline)
    migration, = [json.loads(line) for line in output.splitlines() if line.startswith('{"earlier_backup_compatible"')]
    cases("recovery", *(tests / "unit" / f"test_{name}.py" for name in UNIT))
    cases("portal", *(tests / "integration" / f"test_{name}.py" for name in HTTP))
    cases("operations", *(tests / "integration" / f"test_{name}.py" for name in ADMIN))
    run(*runner, RUN_BROWSER, *paths, scratch / "recovery", scratch / "report-ui", scratch / "ops-ui")
    return dict(archive_sha256=pin, baseline_archive_sha256=prior.ARCHIVES[edition],
                baseline_wheel_sha256=prior.WHEEL, wheel_sha256=wheel_pin,
                offline_pip_check=True, tests=counts, migration=migration,
                report_ui=json.loads((scratch / "report-ui/checks.json").read_text()),
                operations_ui=json.loads((scratch / "ops-ui/summary.json").read_text()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "output"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    args = parser.parse_args()
    if not __debug__ or sys.version_info[:2] != (3, 12):
        parser.error("Use Python 3.12 without optimization.")
    os.umask(0o077)
    with attempt(args.output, args.media) as (work, results):
        baseline = trial.folder(args.media, "Server", 59)
        update = trial.folder(args.media, "Portal-Update", 60) / field_release.UPDATE
        trial.recover(update, work, number=60)
        results.update(baseline=prior.VERSION, release=field_release.VERSION,
                       synthetic=True, production_approved=False, editions={})
        for edition, pin in field_release.ARCHIVES.items():
            scratch = work / edition
            scratch.mkdir(mode=0o700)
            results["editions"][edition] = check(edition, baseline, work, pin, scratch)
        assert set(results["editions"]) == {"standard", "google"}
        results["passed"] = True


if __name__ == "__main__":
    main()
