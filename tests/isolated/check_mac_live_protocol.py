"""Exercise a disposable installed Mac live classroom using the native launcher's pipes."""
from __future__ import annotations

import argparse
from contextlib import suppress
import json
import os
from pathlib import Path
import plistlib
import selectors
import signal
import subprocess
from tempfile import TemporaryDirectory
import time


class CheckFailure(Exception):
    """Only fixed, non-sensitive diagnostics may reach the terminal."""


def require(condition, message):
    if not condition:
        raise CheckFailure(message)


def await_event(process, event, timeout):
    deadline = time.monotonic() + timeout
    buffer = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            require(remaining > 0 and selector.select(remaining), f"{event} timeout")
            block = os.read(process.stdout.fileno(), 4096)
            require(block, f"Child closed before {event}")
            buffer.extend(block)
            require(len(buffer) < 16384, "Unexpected launcher output")
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                if line.startswith(b"PROGRESS "):
                    continue
                require(line == event.encode("ascii") and not buffer, f"Unexpected event before {event}")
                return


def cleanup(process):
    # The child interprets EOF and SIGTERM as graceful requests. The only
    # fallback target is the isolated process group created by this check.
    with suppress(OSError):
        process.stdin.close()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
    finally:
        process.stdout.close()


def run(root, *, eof):
    local = root / ".local"
    resources = root / "Autograde Python.app/Contents/Resources"
    entry = resources / "live_entry.py"
    python = local / "venv/bin/python"
    require(python.resolve(strict=True) == local / "python/bin/python3.12"
            and entry.resolve(strict=True) == entry and entry.is_file(), "Unexpected installation layout")
    info = plistlib.loads((resources.parent / "Info.plist").read_bytes())
    require(info.get("CFBundleShortVersionString") == "10.49.14", "Expected the 10.49.14 live trial")
    allowed = ("HOME", "USER", "LOGNAME", "LANG", "LC_CTYPE", "__CF_USER_TEXT_ENCODING")
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["PATH"] = ":".join((str(local / "nginx/commands"), str(local / "bin"), "/usr/local/bin",
                             "/Applications/Docker.app/Contents/Resources/bin", "/usr/bin", "/bin",
                             "/usr/sbin", "/sbin"))
    events = []
    with TemporaryDirectory(prefix="ag-pipe-", dir="/private/tmp") as sandbox:
        env["TMPDIR"] = sandbox + "/"
        temp = Path(sandbox)
        child = subprocess.Popen([python, "-IB", entry], cwd=resources, env=env, start_new_session=True,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 bufsize=0)
        try:
            await_event(child, "READY", 90)
            events.append("READY")
            for prefix in ("faculty-", "autograde-static-"):
                require(len([p for p in temp.glob(prefix + "*") if p.is_dir()]) == 1,
                        "Expected a private session and a loopback server during the trial")
            if eof:
                child.stdin.close()
                events.append("EOF")
            else:
                child.stdin.write(b"show-guide\n")
                events.append("show-guide")
                # No protocol ACK exists for focusing the controller. Allow a
                # separate event loop iteration before the confirmation request.
                time.sleep(.5)
                child.stdin.write(b"review-exit\n")
                events.append("review-exit")
                await_event(child, "EXIT_REVIEW", 6)
                events.append("EXIT_REVIEW")
                child.stdin.write(b"finish\n")
                events.append("finish")
            await_event(child, "STOPPED", 45)
            events.append("STOPPED")
            require(child.wait(timeout=10) == 0, "Nonzero child exit")
            # Check before removing our own sandbox. Include Chromium and
            # Playwright temporary profiles as well as the server and DB.
            require(not any(p.is_dir() for p in temp.iterdir()), "Temporary folders survived shutdown")
        finally:
            cleanup(child)
    return {"events": events, "exit_code": 0, "temporary_folders_removed": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installation", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        root = args.installation.resolve(strict=True)
        require(not os.path.lexists(args.output) and args.output.parent.is_dir(), "Choose a new results file")
        result = {"version": "10.49.14", "synthetic": True,
                  "finish": run(root, eof=False), "parent_eof": run(root, eof=True)}
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    except CheckFailure as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, subprocess.SubprocessError, ValueError, plistlib.InvalidFileException):
        raise SystemExit("Check the installation, subprocess state and result destination.") from None
    print("Live protocol passed: exit review, finish and parent EOF.")


if __name__ == "__main__":
    main()
