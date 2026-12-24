"""Exercise the real runtime client's wait/pipe contract, without Docker."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from autograde import platform_grader
from autograde.platform_grader import ProcessResult, SubprocessExecutor


def _client(script):
    return SubprocessExecutor().run(
        (sys.executable, "-I", "-S", "-c", script),
        timeout_seconds=5,
        max_stdout_bytes=4,
        max_stderr_bytes=3,
    )


def test_short_client_drains_both_pipes_and_preserves_exact_limit():
    result = _client(r"""
import os, sys
assert not sys.stdin.buffer.read()
os.write(1, b'\x00abc')
sys.stderr.buffer.write(b'err' + b'x' * 262144)
sys.exit(17)
""")
    assert result == ProcessResult(17, stdout=b"\x00abc", stderr=b"err", stderr_truncated=True)


@pytest.mark.parametrize("first", [1, 2])
def test_pipe_eof_does_not_signal_client_exit(first):
    result = _client(f"""
import os, time
os.write({first}, b'a')
os.close({first})
time.sleep(.04)
os.write({3 - first}, b'b')
os.close({3 - first})
time.sleep(.04)
os._exit(13)
""")
    stdout, stderr = (b"a", b"b") if first == 1 else (b"b", b"a")
    assert result == ProcessResult(13, stdout=stdout, stderr=stderr)


@pytest.mark.skipif(os.name != "posix", reason="POSIX process group and inherited pipes")
def test_delayed_inherited_pipes_are_drained_after_client_exit():
    result = _client("""
import os, time
if os.fork():
    os._exit(19)
time.sleep(.04)
os.write(2, b'end')
os.write(1, b'tail')
os._exit(0)
""")
    assert result == ProcessResult(19, stdout=b"tail", stderr=b"end")


# Use an isolated Python harness so an actual interrupt cannot reach pytest.
# The client and its child retain the same file lock after both pipes close.
# Reaping only the client would leave the lock held by the surviving child.
_GROUP_CLIENT = """
import fcntl, os, signal, sys, time
lock = open(sys.argv[1], "w")
fcntl.flock(lock, fcntl.LOCK_EX)
if os.fork():
    lock.write(str(os.getpid()))
    lock.flush()
    os.close(1)
    os.close(2)
    if sys.argv[2] == 'interrupt':
        # Allow the harness to start its readers before interrupting the wait.
        time.sleep(.1)
        assert os.getppid() == int(sys.argv[3])
        os.kill(int(sys.argv[3]), signal.SIGINT)
else:
    os.close(1)
    os.close(2)
time.sleep(8)
"""

_HARNESS = """
import fcntl, os, signal, sys, time
source, client, lock_path, mode = sys.argv[1:]
sys.path.insert(0, source)
from autograde.platform_grader import SubprocessExecutor
try:
    result = SubprocessExecutor().run(
        [sys.executable, '-I', '-S', '-c', client, lock_path, mode, str(os.getpid())],
        timeout_seconds=5 if mode == 'interrupt' else 1,
        max_stdout_bytes=4, max_stderr_bytes=4,
    )
except KeyboardInterrupt:
    assert mode == 'interrupt'
else:
    assert mode == 'timeout'
    assert result.timed_out and result.returncode == -signal.SIGKILL
    assert not result.stdout_truncated and not result.stderr_truncated

with open(lock_path) as lock:
    pid = int(lock.read())
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        pass
    else:
        raise AssertionError('runtime client was not reaped')
    deadline = time.monotonic() + 2
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise AssertionError('a runtime descendant still owns the lock')
            time.sleep(.01)
"""


@pytest.mark.skipif(os.name != "posix", reason="POSIX signals, process groups and file locks")
@pytest.mark.parametrize("mode", ["timeout", "interrupt"])
def test_closed_pipes_do_not_prevent_group_cleanup_and_client_reaping(tmp_path, mode):
    source = Path(platform_grader.__file__).resolve().parents[1]
    probe = subprocess.run(
        [sys.executable, "-I", "-c", _HARNESS, str(source), _GROUP_CLIENT, str(tmp_path / "lock"), mode],
        start_new_session=True, capture_output=True, text=True, timeout=15,
    )
    assert probe.returncode == 0, probe.stderr
