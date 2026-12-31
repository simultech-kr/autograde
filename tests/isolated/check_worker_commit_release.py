"""Run the crash drill once against the identical pinned wheel inside six .57 deliveries."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tarfile import open as tar_open
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DRILL = HERE / "test_worker_commit_recovery.py"
sys.path.insert(0, str(HERE.parents[1]))
from scripts.portal_update import session_release as release
from scripts.qa_files import _cli_path, _read, _require


def reviewed_wheel(media):
    directory = media / f"Autograde-Server-{release.VERSION}"
    checked = []
    for edition in ("standard", "google"):
        for machine in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64"):
            suffix = f"{edition}-{machine}.zip"
            name = f"{directory.name}-{suffix}"
            raw = _read(directory / name, 128 << 20)
            _require(sha256(raw).hexdigest() == release.DELIVERIES[name], "Unrecognized server ZIP")
            with ZipFile(BytesIO(raw)) as z:
                compact = z.read("Autograde-Compact-" + suffix)
            with ZipFile(BytesIO(compact)) as z:
                server = z.read("server.tar.gz")
            _require(sha256(server).hexdigest() == release.ARCHIVES[edition], "Wrong server archive")
            with tar_open(mode="r:gz", fileobj=BytesIO(server)) as tar:
                [entry] = [item for item in tar if item.name.endswith(".whl")]
                _require(entry.isfile(), "Server wheel missing")
                with tar.extractfile(entry) as stream:
                    wheel = stream.read()
            _require(sha256(wheel).hexdigest() == release.WHEEL, "Mismatched server wheel")
            checked.append(name)
    return wheel, checked


def run(media):
    _require(os.name == "posix" and __debug__, "Run on a POSIX host with assertions enabled")
    wheel, checked = reviewed_wheel(media)
    with TemporaryDirectory(prefix="autograde-commit-") as tmp:
        scratch = Path(tmp).resolve()
        modules = scratch / "modules"
        with ZipFile(BytesIO(wheel)) as archive:
            archive.extractall(modules)
        report = scratch / "tests.xml"
        env = dict(os.environ, PYTHONPATH=str(modules), AUTOGRADE_WORKER_TEST_ROOT=str(modules),
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="", PYTHONNOUSERSITE="1")
        subprocess.run([sys.executable, "-P", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                        "--basetemp", str(scratch / "data"), "--junitxml", str(report), str(DRILL)],
                       check=True, cwd=scratch, env=env, stdout=sys.stderr, timeout=180)
        # Read only the JUnit file emitted by this local subprocess. Do not
        # include absolute paths, tracebacks, session details or IDs in the report.
        cases = ElementTree.parse(report).findall(".//testcase")
        expected = {f"test_restart_before_and_after_sqlite_commit[{boundary}]" for boundary in (
            "before-graded-running", "after-graded-graded", "before-published-graded", "after-published-published")}
        expected.update(f"test_restart_while_authorizing_retry[{phase}]" for phase in ("before", "after"))
        _require(len(cases) == 6 and all(len(case) == 0 for case in cases)
                 and {row.attrib["name"] for row in cases} == expected,
                 "All six worker recovery scenarios must pass without skips")
        return dict(release=release.VERSION, deliveries=checked, wheel_sha256=release.WHEEL,
                    drill_sha256=sha256(DRILL.read_bytes()).hexdigest(),
                    host=platform.system(), machine=platform.machine(), python=platform.python_version(),
                    sqlite=sqlite3.sqlite_version, passed=sorted(row.attrib["name"] for row in cases),
                    synthetic_grader=True, public_network=False, physical_seats=False,
                    oci_execution=False, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    print(json.dumps(run(parser.parse_args().media), indent=2, sort_keys=True))
