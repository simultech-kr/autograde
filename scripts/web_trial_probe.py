"""Private, transient Node entry for a synthetic Station test. Never install into a system PATH."""
import os
from pathlib import Path
import signal
import subprocess
import sys


def main(node):
    home = Path(__file__).parent
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(str(node.parent) if item == str(home) else item
                                 for item in env["PATH"].split(os.pathsep))
    argv = sys.argv[1:]
    command = [str(node), *argv]
    if not (argv and argv[0].endswith("/source/web/node_modules/next/dist/bin/next")
            and argv[1:] == ["start", "--hostname", "127.0.0.1", "--port", "18082"]):
        # npm, build tools and version checks run directly, without a monitor.
        os.execve(node, command, env)

    stopped = False

    def stop(*_):
        nonlocal stopped
        stopped = True

    # Guard already delivers TERM to the entire owned process group, including Node.
    # Never repeat the signal or touch another process group.
    signal.signal(signal.SIGTERM, stop)
    for n in (1, 2, 3):
        try:
            (home / f"{n}.started").touch(mode=0o600, exist_ok=False)
            break
        except FileExistsError:
            continue
    if n == 3:
        return 125
    with subprocess.Popen(command, env=env, close_fds=True) as app:
        code = app.wait()
    # No command line, log text, paths or process identifiers in an event.
    with (home / f"{n}.result").open("x", encoding="ascii") as event:
        event.write(f"{code} {int(stopped)}\n")
        event.flush()
        os.fsync(event.fileno())
    return code if code >= 0 else 128 - code
