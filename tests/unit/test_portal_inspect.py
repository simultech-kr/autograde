"""Read-only interruption checks. No VM, network, npm, or actual service is required."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Requires a POSIX installation owner.", allow_module_level=True)

import fcntl

from scripts import build_portal_inspect as kit
from scripts.deploy.installation_profile import validate_profile

PRIVATE = "secret-fixture-5831"


@pytest.fixture(scope="module")
def tool():
    with TemporaryDirectory(prefix="ag-check-") as temp:
        folder = Path(temp).resolve() / kit.FOLDER
        assert kit.build(folder) == kit.build(folder, check=True)
        yield folder / kit.COMMAND
    assert not os.path.lexists(temp)


def test_package_integrity_and_repeatability(tmp_path, tool):
    with ZipFile(tool) as archive:
        assert all("deploy.py" not in item for item in archive.namelist())
        assert b"def install(" not in archive.read("_policy.py")
    output = tmp_path.resolve() / kit.FOLDER
    kit.build(output)
    cli = output / kit.COMMAND
    assert cli.read_bytes() == tool.read_bytes()
    with pytest.raises((ValueError, OSError)):
        kit.build(output)
    cli.write_bytes(cli.read_bytes() + b"changed")
    with pytest.raises(ValueError):
        kit.build(output, check=True)
    assert cli.read_bytes().endswith(b"changed")


@pytest.fixture
def case(tool):
    with TemporaryDirectory(prefix="ag-") as temp:
        home = Path(temp).resolve()
        source, root = home / "source", home / "i"
        source.mkdir()
        root.mkdir(mode=0o700)
        (root / "run").mkdir()
        (root / "source/web").mkdir(parents=True)
        (root / "data").mkdir()
        profile = source / "../classroom.local"
        raw = json.loads((kit.ROOT / "config/deployment/institution-ubuntu.example.json").read_bytes())
        raw.update(install_dir=str(root), runner_image="host.example.edu/grader@sha256:" + "2" * 64,
                   instructor_assignment_languages="python", http_server="uvicorn-asgi",
                   web_url=f"https://{PRIVATE}.example.edu")
        profile.write_text(json.dumps(raw))
        (root / "deployment.json").write_text(json.dumps(validate_profile(raw)))
        (root / "installation.json").write_text('{"status":"failed"}')

        def inspect(code):
            cmd = [sys.executable, "-ISB", tool, "inspect", "--source", source, "--profile", profile,
                   "--release", kit.current.VERSION, "--expect", "standard", "--json"]
            run = subprocess.run(cmd, cwd=source, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
            assert not run.stderr and run.returncode == 1
            assert PRIVATE.encode() not in run.stdout and os.fsencode(home) not in run.stdout
            data = json.loads(run.stdout)
            assert data["code"] == code
            assert all(data[k] is False for k in ("ok", "modified", "started", "production_approved"))

        yield root, profile, inspect
    assert not os.path.lexists(temp)


@pytest.mark.parametrize("name,code", [
    ("run/upgrade.json", "upgrade"), ("run/control.sock", "service"), ("run/supervisor.lock", "service"),
    ("run/nginx.pid", "service"), ("data/student.db", "data"), ("source/web/.env.local", "paths"),
    ("source/web/.npmrc", "paths"), ("source/web/node_modules", "paths"),
])
def test_preexisting_or_changed_work_stops_early(case, name, code):
    root, _, inspect = case
    target = root / name
    target.write_text(PRIVATE)
    inspect(code)
    assert target.read_text() == PRIVATE


def test_lock_is_respected_and_never_left_behind(case):
    root, _, inspect = case
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inspect("busy")
        fcntl.flock(fd, fcntl.LOCK_UN)
        inspect("record_mismatch")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert not list((root / "run").iterdir())
    finally:
        os.close(fd)


@pytest.mark.parametrize("payload,code", [
    ('{"status":"installed"}', "installed"),
    ('{"status":"restore-pending"}', "restore"),
    ('{"status":"failed","for_restore":true}', "restore"),
    ('{"status":"preparing","for_restore":0}', "state"),
    ('{"status":"failed","status":"installed"}', "state"),
    ('{"status":"preparing","source_manifest":{"../outside":"fake"}}', "record_mismatch"),
    ('{"status":"failed","untrusted":NaN}', "state"),
    ('{"status":"interrupted"}', "state"),
    ("", "state"),
])
def test_incomplete_install_or_unrelated_state(case, payload, code):
    root, _, inspect = case
    state = root / "installation.json"
    state.write_text(payload)
    inspect(code)
    assert state.read_text() == payload


@pytest.mark.parametrize("name,code", [
    ("run", "state"), ("data", "paths"), ("source", "paths"), ("source/web/.next", "paths"),
    ("source/web/.next/a", "paths"), (".venv/bin/python", "paths"), ("installation.json", "state"),
    ("deployment.json", "profile_changed"),
])
def test_never_follows_substituted_paths(case, name, code):
    root, _, inspect = case
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.rename(root.parent / "saved")
    other = root.parent / "other"
    other.mkdir()
    (other / "student").write_text(PRIVATE)
    target.symlink_to(other)
    inspect(code)
    assert target.is_symlink() and (other / "student").read_text() == PRIVATE


def test_private_root_and_regular_files_required(case):
    root, profile, inspect = case
    root.chmod(0o750)
    inspect("root")
    root.chmod(0o700)
    (root / "unrelated").hardlink_to(root / "installation.json")
    inspect("state")
    profile.unlink()
    os.mkfifo(profile)
    inspect("profile")


@pytest.mark.parametrize("message,code,status", [
    ("[deploy] category SIGSEGV\n[deploy] category npm failed\n", "npm_signal", 0),
    ("Next.js build worker exited with code: null and signal: SIGSEGV\n", "web_signal", 0),
    ("", "unknown", 1),
])
def test_summary_has_only_fixed_categories(tool, message, code, status):
    run = subprocess.run([sys.executable, "-ISB", tool, "diagnose", "--json"],
                         input=(PRIVATE + "\n" + message).encode(), capture_output=True, timeout=10)
    assert run.returncode == status and not run.stderr and PRIVATE.encode() not in run.stdout
    data = json.loads(run.stdout)
    assert data["code"] == code and data["ok"] == (status == 0)
    assert data["modified"] is data["started"] is data["production_approved"] is False


def test_bad_arguments_are_not_echoed(tool):
    run = subprocess.run([sys.executable, "-ISB", tool, "inspect", "--release", PRIVATE],
                         capture_output=True, timeout=10)
    assert run.returncode == 2 and PRIVATE.encode() not in run.stdout + run.stderr
