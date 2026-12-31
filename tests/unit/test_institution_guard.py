"""Use only ephemeral loopback ports. No installation, server, or Docker is required."""
from contextlib import ExitStack
import errno
import importlib
from pathlib import Path
import runpy
import select
import socket
import subprocess
import sys
from types import SimpleNamespace

import pytest


SUITE = Path(__file__).resolve().parents[1] / "isolated"
pytestmark = pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="institution test hosts")


@pytest.fixture
def guard(monkeypatch):
    monkeypatch.syspath_prepend(str(SUITE))
    module = importlib.import_module("institution_guard")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        monkeypatch.setattr(module, "_LEASE_PORT", probe.getsockname()[1])
    monkeypatch.setattr(module, "_TCP_PORTS", ())
    return module


_COMPETITOR = """
import os, sys
sys.path.insert(0, sys.argv[1])
import institution_guard as guard
guard._LEASE_PORT = int(sys.argv[2])
guard._TCP_PORTS = ()
print('ready', flush=True)
if sys.stdin.readline():
    try:
        with guard.exclusive_rehearsal():
            print('entered', flush=True)
            if sys.stdin.readline().strip() == 'abrupt':
                os._exit(0)
    except guard.GuardError as exc:
        print(exc.code, flush=True)
"""


def _read(child):
    assert select.select([child.stdout], [], [], 10)[0], "test process did not signal in time"
    return child.stdout.readline().strip()


def _assert_accepting(server):
    server.settimeout(2)
    with socket.create_connection(server.getsockname(), timeout=2) as client:
        accepted, remote = server.accept()
        with accepted:
            assert remote == client.getsockname()


@pytest.mark.parametrize("exit_mode", ["normal", "abrupt"])
def test_only_one_process_can_enter_and_exit_releases_lease(guard, tmp_path, exit_mode):
    with ExitStack() as stack:
        children = []
        for name in ("upgrade", "fresh"):
            work = tmp_path / name
            work.mkdir()
            child = stack.enter_context(subprocess.Popen(
                [sys.executable, "-ISB", "-c", _COMPETITOR, str(SUITE), str(guard._LEASE_PORT)],
                cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            ))
            stack.callback(child.stdin.close)
            children.append(child)
        assert [_read(child) for child in children] == ["ready", "ready"]
        for child in children:
            print("start", file=child.stdin, flush=True)
        entries = [_read(child) for child in children]
        assert sorted(entries) == ["entered", "rehearsal_busy"]
        winner = children[entries.index("entered")]
        with pytest.raises(guard.GuardError, match="진행 중") as busy:
            with guard.exclusive_rehearsal():
                pytest.fail("overlapping rehearsal entered")
        assert busy.value.code == "rehearsal_busy"
        print(exit_mode, file=winner.stdin, flush=True)
        assert all(child.wait(timeout=10) == 0 for child in children)
    with guard.exclusive_rehearsal():
        pass


def test_preexisting_tcp_service_survives_and_does_not_leak_lease(guard, monkeypatch):
    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen()
        monkeypatch.setattr(guard, "_TCP_PORTS", (server.getsockname()[1],))
        for _ in range(2):
            with pytest.raises(guard.GuardError, match="운영 서비스를 중지하지") as error:
                with guard.exclusive_rehearsal():
                    pytest.fail("occupied port was not detected")
            assert error.value.code == "ports"
            _assert_accepting(server)
    with guard.exclusive_rehearsal():
        pass


def test_late_listener_is_detected_and_lease_does_not_block_tcp(guard, monkeypatch):
    with guard.exclusive_rehearsal(), socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        monkeypatch.setattr(guard, "_TCP_PORTS", (server.getsockname()[1],))
        with pytest.raises(guard.GuardError) as error:
            guard.check_ports()
        assert error.value.code == "ports"
        _assert_accepting(server)


def test_udp_already_owned_and_unrelated_exceptions_propagate(guard, monkeypatch):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        other.bind(("127.0.0.1", 0))
        monkeypatch.setattr(guard, "_LEASE_PORT", other.getsockname()[1])
        with pytest.raises(guard.GuardError) as error:
            with guard.exclusive_rehearsal():
                pytest.fail("an occupied UDP socket was reused")
        assert error.value.code == "rehearsal_busy"
        assert other.getsockname()[1] == guard._LEASE_PORT
    with pytest.raises(OSError, match="exercise fail"):
        with guard.exclusive_rehearsal():
            raise OSError(errno.EADDRINUSE, "exercise fail")
    with guard.exclusive_rehearsal():
        pass


@pytest.mark.parametrize("operation", ["exclusive_rehearsal", "check_ports"])
def test_unavailable_sockets_fail_closed_without_printing_os_details(guard, monkeypatch, operation):
    def denied(*args):
        raise OSError(errno.EACCES, "private-machine-detail")

    monkeypatch.setattr(guard, "_TCP_PORTS", (0,))
    monkeypatch.setattr(guard.socket, "socket", denied)
    with pytest.raises(guard.GuardError) as error:
        if operation == "exclusive_rehearsal":
            with guard.exclusive_rehearsal():
                pytest.fail("lease error ignored")
        else:
            guard.check_ports()
    assert error.value.code == "guard_unavailable"
    assert "private-machine-detail" not in str(error.value)


def test_direct_upgrade_checks_eligibility_then_locks_before_staging(guard, monkeypatch, tmp_path):
    upgrade = runpy.run_path(str(SUITE / "test_python_dashboard_upgrade.py"))["test_python_dashboard_forward_release"]
    env = upgrade.__globals__
    monkeypatch.setitem(env, "sys", SimpleNamespace(platform="darwin", version_info=(3, 12)))
    monkeypatch.setitem(env, "os", SimpleNamespace(geteuid=lambda: 501))
    monkeypatch.setitem(env, "_transition", lambda *args: (env["COHORT"], "standard"))
    options = {"--isolated-grading-runtime": "docker"}
    request = SimpleNamespace(config=SimpleNamespace(getoption=options.get))
    stages = []

    def record(name):
        with pytest.raises(guard.GuardError) as error:
            with guard.exclusive_rehearsal():
                pytest.fail("upgrade ran without the shared lease")
        assert error.value.code == "rehearsal_busy"
        stages.append(name)

    original_directory = env["TemporaryDirectory"]

    def stage(**kwargs):
        record("staging")
        return original_directory(dir=tmp_path)

    monkeypatch.setitem(env, "TemporaryDirectory", stage)
    monkeypatch.setitem(env, "_extract_release", lambda path, *args: record(path.name))
    monkeypatch.setitem(env, "_exercise", lambda *args: record("exercise"))
    with guard.exclusive_rehearsal():
        with pytest.raises(pytest.skip.Exception):
            upgrade(request, "image")
        options.update({"--upgrade-from-archive": "before", "--candidate-archive": "after"})
        with pytest.raises(pytest.fail.Exception, match="rehearsal_busy"):
            upgrade(request, "image")
    assert stages == []
    upgrade(request, "image")
    assert stages == ["staging", "before", "after", "exercise"]
    assert not list(tmp_path.iterdir())
