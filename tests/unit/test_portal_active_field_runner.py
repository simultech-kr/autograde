"""Replay web timer decisions inside the actual packaged checker without a VM or network."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import runpy
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import publication_field_runner as runner, ubuntu_prepare_4927 as prep
from scripts.portal_update import lab_release, next_release


ADAPTER = "tests/isolated/portal_active_results.py"
KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", runner.pack.ROOT.parent / "output")).resolve()


def test_separate_checker_preserves_every_other_member_and_dependency_lock(tmp_path):
    output = tmp_path / "QA3.pyz"
    cmd = [sys.executable, "-ISB", runner.__file__, "--portal49", output]
    assert subprocess.check_output(cmd).decode().split() == [runner.LAB_RUNNER, output.name]
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert output.read_bytes() == runner.lab_program()
    assert sha256(output.read_bytes()).hexdigest() == runner.LAB_RUNNER != runner.RUNNER
    with ZipFile(BytesIO(runner.program())) as old, ZipFile(output) as lab:
        assert ADAPTER not in old.namelist()
        assert lab.namelist() == sorted([*old.namelist(), ADAPTER])
        assert lab.read(ADAPTER) == (runner.pack.ROOT / ADAPTER).read_bytes()
        assert [name for name in old.namelist() if old.read(name) != lab.read(name)] == ["tests/isolated/conftest.py"]
        assert sha256(lab.read("qa-requirements.txt")).hexdigest() == prep.offline.LOCK_PINS["qa-requirements.txt"]


def test_adapter_drift_stops_lab_rebuild_only(monkeypatch):
    source = runner.pack._source
    monkeypatch.setattr(runner.pack, "_source",
                        lambda root, name: source(root, name) + (b"\n" if name == ADAPTER else b""))
    with pytest.raises(ValueError, match="R10.49.49"):
        runner.lab_program()
    assert sha256(runner.program()).hexdigest() == runner.RUNNER


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_issued_server_and_new_checker_accept_the_same_offline_locks(edition, tmp_path):
    path = KITS / "Autograde-Portal-R10.49.49" / f"Autograde-Portal-{edition}.zip"
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not path.exists():
        pytest.skip("Supply the .49 operator kits for the fixed dependency check")
    data = path.read_bytes()
    assert sha256(data).hexdigest() == lab_release.OPERATORS[edition]
    with ZipFile(BytesIO(data)) as archive:
        kit = archive.read(edition + ".tar.gz")
    assert sha256(kit).hexdigest() == lab_release.ARCHIVES[edition]
    assert prep.locks(kit, runner.lab_program(), edition) == prep.locks(kit, runner.program(), edition)
    # Also exercise the launcher's path restrictions and the issued wheel in
    # the same source directory where the guest starts its isolated pytest.
    tool, server = tmp_path / "QA3.pyz", tmp_path / "server.tar.gz"
    tool.write_bytes(runner.lab_program())
    server.write_bytes(kit)
    source = runpy.run_path(str(tool))["unpack"](server, tool, tmp_path)
    wheel, = (source / "release").glob("*.whl")
    probe_timer(source, wheel, lab_release.ARCHIVES[edition], web=True, active=True)


# Exercise the packaged pytest configuration and _visible callback. Only the
# HTTPS response and the clock are synthetic. No grading processes are started.
PROBE = """
import sys
from types import SimpleNamespace
sys.path.insert(0, {module_path!r})
import institution_web_capacity as web


def test_python_institution_from_clean_archive(monkeypatch):
    active = {active!r}
    if active:
        import portal_active_results as timer
        assert timer.interval("running", 60) == 15
    else:
        timer = web
    assert web._visible.__module__ == timer.__name__
    states = iter(["queued", "running", "graded", "published"])
    sleeps = []
    monkeypatch.setattr(timer, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=sleeps.append))

    def overview(*args):
        state = next(states)
        done = state == "published"
        info = dict(state=state, assignment_id="one", submission_id="receipt",
                    previous_best_id=None, previous_best_score=None, code_version="revision",
                    published_at="now" if done else None, score=100 if done else None, max_score=100)
        return dict(latest=[info], history=[info] if done else []), None, "R1"

    monkeypatch.setattr(web, "_overview", overview)
    seat = SimpleNamespace(portal=None, scope="", revision="R1")
    trial = SimpleNamespace(course="lab", assignment="one")
    assert web._visible(seat, trial, "student", ("receipt", 100, "revision", 0), None) == "now"
    assert sleeps == [3, 1 if active else 3, 3]
"""


@pytest.mark.parametrize("builder,release,edition,web,active", [
    (runner.lab_program, lab_release, "standard", True, True),
    (runner.lab_program, lab_release, "google", True, True),
    (runner.lab_program, lab_release, "standard", False, False),
    (runner.lab_program, next_release, "standard", True, False),
    (runner.program, next_release, "standard", True, False),
])
def test_only_49_web_uses_active_results(tmp_path, builder, release, edition, web, active):
    with ZipFile(BytesIO(builder())) as kit:
        kit.extractall(tmp_path)
    probe_timer(tmp_path, runner.pack.ROOT / "src", release.ARCHIVES[edition], web=web, active=active)


def probe_timer(root, module_path, pin, *, web, active):
    probe = "tests/isolated/test_probe.py"
    (root / probe).write_text(PROBE.format(module_path=str(module_path), active=active))
    cmd = [sys.executable, "-IB", "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
           probe + "::test_python_institution_from_clean_archive",
           "--candidate-sha256", pin, "--institution-workers", "4",
           "--institution-web-class-size" if web else "--institution-class-size", "20"]
    output = subprocess.check_output(cmd, cwd=root, timeout=30)
    assert output.count(b"RESULT_POLL_METRICS ") == int(active)
