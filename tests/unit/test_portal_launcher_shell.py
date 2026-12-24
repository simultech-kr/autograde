"""Exercise the shell wrapper in a disposable checkout without touching a real portal."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import venv

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="portal shell launcher requires POSIX")


@pytest.fixture
def checkout(tmp_path):
    root = tmp_path / "교육용 서버"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(SCRIPTS / "run-portal.sh", scripts)
    (scripts / "run_portal.py").write_text(
        "import json, sys\nprint(json.dumps([sys.prefix, *sys.argv[1:]]))\n",
        encoding="utf-8",
    )
    return root


def run(root, *args):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("PYTHON") and key not in {"VIRTUAL_ENV", "BASH_ENV"}}
    return subprocess.run(["bash", str(root / "scripts/run-portal.sh"), *args], cwd=root.parent,
                          env=env, timeout=10, text=True, capture_output=True)


@pytest.mark.parametrize("config", ["missing", "empty", "directory"])
def test_incomplete_venv_stops_before_running_even_an_executable_python(checkout, config):
    marker = checkout / "python-was-called"
    # Reproduce an executable interpreter link left behind after pyvenv.cfg was lost.
    executable = checkout / "base-python"
    executable.write_text("#!/bin/sh\ntouch " + shlex.quote(str(marker)) + "\n")
    executable.chmod(0o700)
    python = checkout / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(executable)
    cfg = checkout / ".venv/pyvenv.cfg"
    if config == "empty":
        cfg.touch()
    if config == "directory":
        cfg.mkdir()
    result = run(checkout, "--config", "private-path", "--build")
    assert result.returncode == 1 and not result.stdout and not marker.exists()
    assert ".venv/pyvenv.cfg" in result.stderr
    assert "시스템 Python" in result.stderr and "pip install" not in result.stderr
    assert "/path/to/venv/bin/python scripts/run_portal.py" in result.stderr
    assert "--check" in result.stderr and "private-path" not in result.stderr
    assert python.is_symlink() and cfg.exists() == (config != "missing")


def test_broken_interpreter_link_gets_a_distinct_message(checkout):
    python = checkout / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to("missing-base-python")
    (checkout / ".venv/pyvenv.cfg").write_text("home = /missing\n")
    result = run(checkout, "--check")
    assert result.returncode == 1 and not result.stdout
    assert ".venv/bin/python" in result.stderr and "실행할 수 없습니다" in result.stderr


def test_existing_config_does_not_authorize_a_different_python_prefix(checkout):
    python = checkout / ".venv/bin/python"
    python.parent.mkdir(parents=True)
    (checkout / ".venv/pyvenv.cfg").write_text("home = /other\n")
    python.write_text('#!/bin/sh\necho private-path >&2\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
    python.chmod(0o700)
    result = run(checkout, "--check")
    assert result.returncode == 1 and not result.stdout
    assert "가상환경에서 실행되지 않습니다" in result.stderr
    assert "private-path" not in result.stderr


def test_valid_venv_preserves_arguments_and_working_directory_independence(checkout):
    runtime = checkout / ".venv"
    venv.EnvBuilder(symlinks=True, with_pip=False).create(runtime)
    options = ["--config", "pilot/My class.csv", "--check", "--isolated"]
    result = run(checkout, *options)
    assert result.returncode == 0 and not result.stderr
    prefix, *received = json.loads(result.stdout)
    assert Path(prefix).samefile(runtime)
    assert received == options


def test_explicit_other_venv_can_still_run_the_real_python_launcher(checkout):
    runtime = checkout.parent / "separate portal"
    venv.EnvBuilder(symlinks=True, with_pip=False).create(runtime)
    shutil.copy2(SCRIPTS / "run_portal.py", checkout / "scripts")
    result = subprocess.run([runtime / "bin/python", checkout / "scripts/run_portal.py", "--help"],
                            cwd=checkout.parent, timeout=10, text=True, capture_output=True)
    assert result.returncode == 0
    assert "--check" in result.stdout and "--isolated" in result.stdout
    assert not (checkout / ".venv").exists()
