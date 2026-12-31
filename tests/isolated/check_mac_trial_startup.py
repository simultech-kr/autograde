"""Check the installed Python entry point and Finder's stdio protocol in isolated processes."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import plistlib
import os
from pathlib import Path
import platform
import queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time

# Only change window visibility. Child arguments, stdin, event names, application
# entry point, tool path and disposable contexts match the installed launcher.
RUN = """
from playwright.sync_api import BrowserType
import runpy, sys
launch = BrowserType.launch
def hidden(self, *args, **kwargs):
    return launch(self, *args, **dict(kwargs, headless=True))
BrowserType.launch = hidden
del sys.argv[0]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
DOCKER = """#!/bin/sh
printf '%s\\n' "$1" >> "$TMPDIR/docker.calls"
case "$1 $2" in
    "context show") echo desktop-linux ;;
    "context inspect") echo 'unix:///private/tmp/synthetic-engine.sock' ;;
    *) echo 'fake-private-detail' >&2; exit 3 ;;
esac
"""


def run(resources, env, target, entry="trial.py"):
    args = [sys.executable, "-IB", "-c", RUN, str(resources / entry)]
    if target == "PRACTICE":
        args.append("--offline")
    lines = []
    events = queue.Queue()
    with subprocess.Popen(args, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          cwd=resources, env=env) as child:
        def capture():
            for line in child.stdout:
                events.put(line.rstrip())
            events.put(None)

        thread = Thread(target=capture, daemon=True)
        thread.start()
        try:
            until = time.monotonic() + 150
            while True:
                line = events.get(timeout=max(0, until - time.monotonic()))
                if line is None:
                    break
                lines.append(line)
                if line in ("PRACTICE", "READY"):
                    child.stdin.write("show-guide\nfinish\n" if entry == "live_entry.py" else "show\nfinish\n")
                    child.stdin.flush()
            code = child.wait(timeout=10)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=10)
            thread.join(timeout=3)
    assert not thread.is_alive()
    assert lines and lines[0].startswith("PROGRESS ")
    assert not any("fake-private-detail" in x or "http" in x or "/Users/" in x for x in lines)
    if target == "failure":
        # stdin remained open throughout. A blocked input reader must not
        # leave a crashed interpreter or turn an error into a second launch.
        assert code == 1 and lines[-2] == "ISSUE docker_engine" and lines[-1].startswith("ERROR Docker")
        assert not set(lines).intersection({"READY", "PRACTICE", "STOPPED"})
    elif target == "grading_files":
        assert code == 1 and lines[-2] == "ISSUE grading_files"
        assert lines[-1].startswith("ERROR ") and "임시 폴더" in lines[-1] and "오프라인 실습" in lines[-1]
        assert not set(lines).intersection({"READY", "PRACTICE", "STOPPED"})
    else:
        assert code == 0 and lines[-2:] == [target, "STOPPED"]
        assert all(x.startswith("PROGRESS ") for x in lines[:-2])
    print("Verified", target, "and process exit", code, flush=True)


def check_private_runtime(prepared):
    """Probe from the installed venv, after the setup program and its temporary Python are gone."""
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    import _ssl
    import ssl
    import cryptography
    from cryptography.hazmat.bindings import _rust
    import defusedxml
    import openpyxl
    import playwright.sync_api
    import pyjevsim
    import python_multipart
    import uvicorn

    local = prepared / ".local"
    base, venv = local / "python", local / "venv"
    binary = base / "bin/python3.12"
    assert sys.flags.isolated and sys.implementation.name == "cpython"
    assert sys.version_info[:3] == (3, 12, 16) and platform.machine() == "arm64"
    assert Path(sys.base_prefix) == base == base.resolve(strict=True)
    assert Path(sys.prefix) == venv == venv.resolve(strict=True)
    assert Path(sys.executable) == venv / "bin/python"
    assert Path(sys.executable).resolve(strict=True) == binary == binary.resolve(strict=True)
    assert Path(sys._base_executable).resolve(strict=True) == binary
    assert all(Path(p).resolve().is_relative_to(local) for p in sys.path)
    assert Path(ssl.__file__).resolve(strict=True).is_relative_to(base)
    # python-build-standalone can link _ssl into the interpreter.
    assert "_ssl" in sys.builtin_module_names or Path(_ssl.__file__).resolve(strict=True).is_relative_to(base)
    for module in (cryptography, _rust, defusedxml, openpyxl, playwright.sync_api,
                   pyjevsim, python_multipart, uvicorn):
        assert Path(module.__file__).resolve(strict=True).is_relative_to(venv), module.__name__
    print("Verified private CPython 3.12.16, TLS and installed package origins.", flush=True)


def check(prepared, evidence, unshared_tmp=None):
    resources = prepared / "Autograde Python.app/Contents/Resources"
    version = plistlib.loads((resources.parent / "Info.plist").read_bytes())["CFBundleShortVersionString"]
    entry = "live_entry.py" if version == "10.49.14" else "trial.py"
    assert (resources / entry).is_file()
    cfg = json.loads((resources / "settings.json").read_bytes())
    portable = cfg.get("layout") == "portable-v1"
    if portable:
        assert set(cfg) == {"layout", "web"}
        check_private_runtime(prepared)
        cfg["python"] = str(prepared / ".local/venv/bin/python")
        cfg["path"] = (f"{prepared}/.local/nginx/commands:{prepared}/.local/bin:/usr/local/bin:"
                       "/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    assert cfg["python"] == sys.executable and resources.resolve() == resources
    evidence.mkdir(mode=0o700)
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "LC_CTYPE", "__CF_USER_TEXT_ENCODING")
           if k in os.environ}
    with TemporaryDirectory(prefix="trial-protocol-") as tmp:
        scratch = Path(tmp).resolve()
        env.update(TMPDIR=str(scratch), PATH=cfg["path"])
        fake = scratch / "docker"
        fake.write_text(DOCKER)
        fake.chmod(0o700)
        unavailable = dict(env, PATH=str(scratch) + os.pathsep + env["PATH"])
        run(resources, unavailable, "failure", entry)
        calls = scratch / "docker.calls"
        assert calls.read_text().splitlines() == ["context", "context", "info"]
        calls.unlink()
        run(resources, unavailable, "PRACTICE")
        assert not calls.exists() and not list(scratch.glob("autograde-practice-*"))
        if unshared_tmp is not None:
            # Use a separate host path deliberately not shared with the isolated test engine.
            with TemporaryDirectory(dir=unshared_tmp) as denied:
                run(resources, dict(env, TMPDIR=denied), "grading_files", entry)
                assert not list(Path(denied).glob("autograde-trial-*"))
        run(resources, env, "READY", entry)
        assert not calls.exists() and not list(scratch.glob("autograde-trial-*"))
        assert not list(scratch.glob("faculty-*")) and not list(scratch.glob("autograde-static-*"))
    assert not scratch.exists()
    report = dict(passed=True, synthetic=True, local=True, production_approved=False, release="R" + version,
                  private_python_verified=portable,
                  simulated_engine_offline=True, error_then_exit=True, practice_without_docker=True,
                  denied_mount_checked=unshared_tmp is not None,
                  live_grader_ready=True, commands=["show-guide" if entry == "live_entry.py" else "show", "finish"],
                  temporary_cleanup=True, application_sha256=sha256((resources / entry).read_bytes()).hexdigest())
    (evidence / "startup.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--prepared", type=Path, required=True)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--unshared-tmp", type=Path, help="Private host directory outside test VM mounts")
    args = cli.parse_args()
    if not __debug__:
        raise RuntimeError("Run with assertions enabled.")
    check(args.prepared.resolve(), args.evidence.resolve(),
          args.unshared_tmp.resolve(strict=True) if args.unshared_tmp else None)
