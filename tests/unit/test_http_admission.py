"""Exercise bounded burst handling over loopback, with no grading or student data."""

from __future__ import annotations

import http.client
import socket
import threading
import time
from contextlib import ExitStack
from queue import Queue

import pytest

from autograde import platform_http
from autograde.platform_http import create_server

_HEADER = b"GET /healthz HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n"
_REQUEST = _HEADER + b"\r\n"


@pytest.fixture
def clients():
    # Use synchronous acceptance for deterministic arrival order. Request
    # processing and queue dispatch still run on the real server threads.
    with ExitStack() as stack:
        def connect(server, payload=_REQUEST):
            client = stack.enter_context(socket.create_connection(server.server_address, timeout=2))
            client.sendall(payload)
            server.handle_request()
            return client

        yield connect


def _expect(client, status=200):
    with http.client.HTTPResponse(client) as response:
        response.begin()
        assert response.status == status
        if status == 503:
            assert response.getheader("Retry-After") == "1"
            assert b"temporarily_unavailable" in response.read()


def _expect_closed(client):
    try:
        assert client.recv(1) == b""
    except ConnectionResetError:
        pass


def _expect_idle(server, slots):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        with server._pending:
            if not server._active_requests and server._dispatcher is None:
                assert not server._pending_requests
                # shutdown_request() unregisters each socket immediately
                # before its worker releases the corresponding slot.
                available = sum(server._request_slots.acquire(blocking=False) for _ in range(slots))
                for _ in range(available):
                    server._request_slots.release()
                if available == slots:
                    return
        time.sleep(0.005)
    pytest.fail("HTTP requests or the burst dispatcher did not finish")


@pytest.mark.parametrize("capacity", [-1, 3, 1.5, True])
def test_pending_capacity_is_limited_to_one_burst(capacity):
    with pytest.raises(ValueError, match="max_pending_requests"):
        create_server(("127.0.0.1", 0), object(), max_concurrent_requests=2, max_pending_requests=capacity)


def test_short_burst_waits_unread_in_fifo_order_and_excess_gets_503(clients, monkeypatch):
    with create_server(("127.0.0.1", 0), object(), max_concurrent_requests=2, max_pending_requests=2) as server:
        first = clients(server, _HEADER)
        second = clients(server, _HEADER)
        started = Queue()
        handler = server.process_request_thread

        def track(request, address):
            started.put(address)
            handler(request, address)

        monkeypatch.setattr(server, "process_request_thread", track)
        third = clients(server, _HEADER)
        fourth = clients(server)
        with server._pending:
            assert len(server._pending_requests) == 2
            assert server._pending_requests[1][1].recv(3, socket.MSG_PEEK) == b"GET"
        _expect(clients(server), 503)
        assert server.http_activity.snapshot() == {
            "active": 2, "limit": 2, "waiting": 2, "wait_limit": 2, "rejected": 1,
            "slow": 0, "timeouts": 0, "completed": 0,
        }
        assert started.empty()
        first.sendall(b"\r\n")
        _expect(first)
        # The fourth request is already complete. Its only available slot
        # belongs to the third client until that client finishes sending.
        assert started.get(timeout=1) == third.getsockname()
        assert started.empty()
        third.sendall(b"\r\n")
        _expect(third)
        assert started.get(timeout=1) == fourth.getsockname()
        _expect(fourth)
        second.sendall(b"\r\n")
        _expect(second)
        _expect_idle(server, 2)
        stats = server.http_activity.snapshot()
        assert stats["active"] == stats["waiting"] == 0 and stats["completed"] == 4


def test_deadline_rejects_and_dispatcher_exits_while_handler_is_still_busy(clients, monkeypatch):
    monkeypatch.setattr(platform_http, "_PENDING_TIMEOUT_SECONDS", 0.1)
    with create_server(("127.0.0.1", 0), object(), max_concurrent_requests=1, max_pending_requests=1) as server:
        active = clients(server, _HEADER)
        start = time.monotonic()
        waiting = clients(server)
        dispatcher = server._dispatcher
        _expect(waiting, 503)
        assert time.monotonic() - start >= 0.09
        dispatcher.join(1)
        assert not dispatcher.is_alive()
        assert server._dispatcher is None
        active.sendall(b"\r\n")
        _expect(active)
        _expect_idle(server, 1)


def test_shutdown_discards_unread_queue_without_waiting_for_a_slot(clients):
    with create_server(("127.0.0.1", 0), object(), max_concurrent_requests=1, max_pending_requests=1) as server:
        clients(server, _HEADER)
        waiting = clients(server)
        dispatcher = server._dispatcher
        serving = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
        serving.start()
        stop = threading.Thread(target=server.shutdown, daemon=True)
        stop.start()
        stop.join(1)
        assert not stop.is_alive()
        dispatcher.join(1)
        assert not dispatcher.is_alive()
        _expect_closed(waiting)
    _expect_idle(server, 1)


def test_failed_dispatcher_start_rejects_without_leaving_a_stranded_socket(clients, monkeypatch):
    def fail(_thread):
        raise RuntimeError("thread limit")

    with create_server(("127.0.0.1", 0), object(), max_concurrent_requests=1, max_pending_requests=1) as server:
        active = clients(server, _HEADER)
        with monkeypatch.context() as patch:
            patch.setattr(threading.Thread, "start", fail)
            _expect(clients(server), 503)
        assert server._dispatcher is None
        assert not server._pending_requests
        waiting = clients(server)
        active.sendall(b"\r\n")
        _expect(active)
        _expect(waiting)
        _expect_idle(server, 1)


def test_failed_pending_handler_start_returns_slot_and_continues_fifo(clients, monkeypatch):
    start = threading.Thread.start
    failed = False

    def fail_once(thread):
        nonlocal failed
        if not failed:
            failed = True
            raise RuntimeError("thread limit")
        start(thread)

    with create_server(("127.0.0.1", 0), object(), max_concurrent_requests=2, max_pending_requests=2) as server:
        first = clients(server, _HEADER)
        second = clients(server, _HEADER)
        waiting = clients(server)
        last = clients(server)
        monkeypatch.setattr(threading.Thread, "start", fail_once)
        first.sendall(b"\r\n")
        _expect(first)
        _expect_closed(waiting)
        _expect(last)
        second.sendall(b"\r\n")
        _expect(second)
        _expect_idle(server, 2)
