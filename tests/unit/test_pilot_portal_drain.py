"""Exercise the CLI's shutdown path without opening sockets or signalling the test process."""
import json
import signal
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from autograde import pilot_portal_cli as portal


def _events(capsys):
    entries = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    for entry in entries:
        assert set(entry) == {"component", "event", "level"}
        assert entry["component"] == "portal"
    return [entry["event"] for entry in entries]


@pytest.mark.parametrize("transport,signum", [
    ("uvicorn-asgi", signal.SIGTERM),
    ("uvicorn-asgi", signal.SIGINT),
    ("builtin-pilot", signal.SIGTERM),
])
def test_signal_during_wait_only_sets_flag_and_drain_stages_are_private(
        monkeypatch, tmp_path, capsys, transport, signum):
    handlers = {signal.SIGTERM: object(), signal.SIGINT: object()}
    original = dict(handlers)

    def register(sig, handler):
        previous, handlers[sig] = handlers[sig], handler
        return previous

    monkeypatch.setattr(portal, "signal", SimpleNamespace(signal=register, SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT))
    closing = threading.Event()
    calls = []

    class Stop:
        in_wait = False

        def wait(self, interval):
            assert interval == 0.25 and not calls
            self.in_wait = True
            # Model signal delivery while wait owns its condition lock. Calling
            # set() from the handler could deadlock instead of returning here.
            handlers[signum](signum, None)
            handlers[signum](signum, None)
            assert not closing.is_set()
            self.in_wait = False
            calls.append("signal")
            return False

        def set(self):
            assert not self.in_wait
            closing.set()

        def is_set(self):
            return closing.is_set()

    class ListenerThread:
        def __init__(self, **kwargs):
            self.running = False

        def start(self):
            self.running = True

        def is_alive(self):
            return self.running

        def join(self, timeout):
            self.running = False

    monkeypatch.setattr(portal, "threading", SimpleNamespace(
        Event=Stop, Thread=ListenerThread, current_thread=threading.current_thread,
        main_thread=threading.main_thread, BoundedSemaphore=threading.BoundedSemaphore))
    worker = Mock()
    worker.stop.side_effect = lambda timeout: calls.append("worker") or True
    monkeypatch.setattr(portal, "SharedCourseWorker", lambda *_args, **_kwargs: worker)

    def listener(address, _facade, **_kwargs):
        name = "api" if address[1] == 18080 else "web"
        server = Mock()

        def request_shutdown():
            assert closing.is_set()
            calls.append(name + "_requested")

        server.request_shutdown.side_effect = request_shutdown
        server.shutdown.side_effect = lambda: calls.append(name + "_stopped")
        server.server_close.side_effect = lambda: calls.append(name + "_closed")
        return server

    monkeypatch.setattr(portal, "_validate_mode", lambda *_args, **_kwargs: listener)
    config = SimpleNamespace(values=dict(
        data_root=str(tmp_path / "private-class"), seed_pilot_courses=False, roster_bootstrap_mode="web",
        public_base_url="https://api.example.edu", web_public_base_url="https://web.example.edu",
        port=18080, web_port=18081, listen="127.0.0.1", bundle_worker_count=4,
        http_server=transport, grading_runtime="docker"))
    portal.run(config, isolated=True)
    assert handlers == original and closing.is_set()
    assert calls[-2:] == ["web_closed", "api_closed"]
    events = _events(capsys)
    if transport == "uvicorn-asgi":
        assert calls[:6] == ["signal", "api_requested", "web_requested", "worker", "api_stopped", "web_stopped"]
        assert events == [
            "portal_drain_started", "portal_drain_listeners_signalled", "portal_drain_workers_signalled",
            "portal_drain_api_stopped", "portal_drain_web_stopped", "portal_drain_workers_stopped",
            "portal_drain_complete",
        ]
    else:
        assert not events


def test_stalled_worker_cleanup_logs_no_grader_or_request_details(capsys):
    worker, grader = Mock(), Mock(name="DO_NOT_LOG_COURSE")
    worker.stop.return_value = False
    with pytest.raises(RuntimeError, match="worker failed to shut down"):
        portal._drain_workers([worker], [grader], use_asgi=True)
    grader.close.assert_called_once_with()
    assert _events(capsys) == ["portal_drain_grader_cleanup"]
