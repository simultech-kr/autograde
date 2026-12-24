"""Run actual Uvicorn listeners against controlled ASGI applications."""
import asyncio
import contextlib
import http.client
import io
import logging
import socket
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest

pytest.importorskip("uvicorn", minversion="0.54.0")
from autograde import asgi_server, classroom_stream, platform_asgi

REAL_APP = platform_asgi.PlatformASGI


ORIGIN = "https://campus.example:20010"
LOOPBACK = ("127.0.0.1", 0)


async def ok(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"receipt"})


@pytest.fixture(autouse=True)
def test_application(monkeypatch):
    # Server tests do not intercept any Uvicorn networking or ASGI lifecycle.
    monkeypatch.setattr(platform_asgi, "PlatformASGI", lambda server: server.facade)
    return platform_asgi


@contextlib.contextmanager
def running(app=ok, **options):
    with asgi_server.create_asgi_server(LOOPBACK, app, public_base_url=ORIGIN, **options) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        assert server.wait_started()
        try:
            yield server
        finally:
            server.request_shutdown()
            thread.join(4)
            assert not thread.is_alive()
    assert server.socket.fileno() == -1


def query(server, path="/readyz", headers=None):
    with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as client:
        client.request("GET", path, headers=headers or {})
        response = client.getresponse()
        return response.status, response.headers, response.read()


def until(predicate):
    end = time.monotonic() + 2
    while not predicate():
        assert time.monotonic() < end
        time.sleep(.01)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "localhost.example", "10.0.0.1", "127.0.0.1%1"])
def test_listener_requires_loopback(host):
    with pytest.raises(ValueError, match="loopback"):
        asgi_server.create_asgi_server((host, 0), ok, public_base_url=ORIGIN)


@pytest.mark.parametrize("origin", [
    "http://localhost", "https://user@campus.example", "https://campus.example:0",
    "https://campus.example/path", "https://campus.example?foo", "https://campus.example#bar",
    "https://campus.example \n",
])
def test_origin_requires_https(origin):
    with pytest.raises(ValueError):
        asgi_server.create_asgi_server(LOOPBACK, ok, public_base_url=origin)


def test_prebinding_is_atomic_per_listener_and_unused_ports_are_returned():
    with pytest.raises(ValueError, match="insecure"):
        asgi_server.create_asgi_server(LOOPBACK, ok, public_base_url=ORIGIN, external_access_mode="insecure-http")
    with pytest.raises(ValueError, match="max_pending_requests"):
        asgi_server.create_asgi_server(LOOPBACK, ok, max_concurrent_requests=1, max_pending_requests=2)
    with asgi_server.create_asgi_server(("localhost", 0), None) as first:
        assert first.server_address == ("127.0.0.1", first.server_port)
        assert first.server_port > 0
        with pytest.raises(OSError):
            asgi_server.create_asgi_server(first.server_address, None)
    first.shutdown()
    first.server_close()
    assert not first.wait_started(.1)
    with asgi_server.create_asgi_server(first.server_address, None) as retry:
        with pytest.raises(ValueError, match="HTTPS"):
            retry.serve_forever()
        assert not retry.wait_started(.1)


def test_constructor_failure_releases_socket_and_wakes_startup_waiter(test_application):
    def fail(_server):
        raise RuntimeError("failed to initialize")
    test_application.PlatformASGI = fail
    with asgi_server.create_asgi_server(LOOPBACK, ok, public_base_url=ORIGIN) as server:
        with pytest.raises(RuntimeError, match="initialize"):
            server.serve_forever()
        assert not server.wait_started()
        assert server.socket.fileno() == -1


def test_independent_listeners_and_late_https_configuration():
    with asgi_server.create_asgi_server(LOOPBACK, None) as web:
        web.public_base_url = ORIGIN
        web.facade = ok
        thread = threading.Thread(target=web.serve_forever)
        thread.start()
        assert web.wait_started()
        with running() as api:
            assert web.server_port != api.server_port
            assert query(web)[2] == query(api)[2] == b"receipt"
            api.shutdown()
            assert query(web)[0] == 200
        web.shutdown()
        thread.join(2)
        assert not thread.is_alive()
        assert not web.wait_started(.1)


def test_no_forwarding_websocket_or_sensitive_logs_even_with_trace(caplog, capsys):
    seen = []

    async def record(scope, receive, send):
        seen.append((scope["client"][0], scope["scheme"], scope["type"]))
        if scope["path"] == "/failure":
            raise RuntimeError("private-account-555")
        await ok(scope, receive, send)

    with caplog.at_level(5):
        logger = logging.getLogger("uvicorn.access")
        handlers = list(logger.handlers)
        with running(record) as server:
            result, headers, data = query(server, "/?code=private-query-555", {
                "Authorization": "Bearer private-token-555", "X-Forwarded-For": "192.0.2.7",
                "X-Forwarded-Proto": "https", "Cookie": "sid=private-cookie-555",
                "Upgrade": "websocket", "Connection": "Upgrade",
            })
            assert result == 200 and data == b"receipt"
            assert headers["Connection"] == "close" and "Server" not in headers
            assert seen == [("127.0.0.1", "http", "http")]
            code, _, error = query(server, "/failure")
            assert code == 500 and b"private-" not in error
            assert query(server)[0] == 200
        assert logger.handlers == handlers
    logs = caplog.text + "".join(capsys.readouterr())
    assert "asgi_dispatch_failed" in logs and "RuntimeError" in logs
    assert "private-" not in logs


def test_pending_fifo_overload_timeout_and_recovery(monkeypatch):
    release = threading.Event()
    started = []

    async def slow(scope, receive, send):
        started.append(scope["path"])
        await asyncio.to_thread(release.wait, 3)
        await ok(scope, receive, send)

    monkeypatch.setattr(asgi_server.http, "_PENDING_TIMEOUT_SECONDS", .45)
    with running(slow, max_concurrent_requests=1, max_pending_requests=1) as server:
        try:
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as first:
                with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as second:
                    first.request("GET", "/first")
                    until(lambda: started == ["/first"])
                    second.request("GET", "/second")
                    until(lambda: server._requests == 2)
                    status, headers, data = query(server, "/over-capacity")
                    assert status == 503 and headers["Retry-After"] == "1"
                    load = server.http_activity.snapshot()
                    assert load["active"] == load["waiting"] == load["rejected"] == 1
                    assert headers["Connection"] == "close" and b"temporarily_unavailable" in data
                    assert second.getresponse().status == 503
                    assert server.http_activity.snapshot()["rejected"] == 2
                    assert started == ["/first"]
                    second.request("GET", "/accepted")
                    until(lambda: server._requests == 2)
                    release.set()
                    assert first.getresponse().read() == second.getresponse().read() == b"receipt"
                    assert started == ["/first", "/accepted"]
        finally:
            release.set()
        assert query(server)[0] == 200


def test_idle_headers_expire_and_do_not_consume_a_handler():
    with running(request_timeout_seconds=.3, max_concurrent_requests=1) as server:
        with socket.create_connection(server.server_address, timeout=2) as idle:
            idle.sendall(b"GET /readyz HTTP/1.1\r\n")
            assert query(server)[0] == 200
            assert idle.recv(1) == b""
            assert query(server)[0] == 200


def test_pre_header_socket_cap_is_independent_from_dispatch():
    with running(max_concurrent_requests=1) as server:
        connections = server._runner.server_state.connections
        with contextlib.ExitStack() as stack:
            for _ in range(server.connection_limit):
                stack.enter_context(socket.create_connection(server.server_address, timeout=2))
            until(lambda: len(connections) == server.connection_limit)
            assert server._requests == 0
            with socket.create_connection(server.server_address, timeout=2) as extra:
                assert extra.recv(64).startswith(b"HTTP/1.1 503 ")
        until(lambda: not connections)
        assert query(server)[0] == 200


def test_abandoned_waiter_cannot_submit_after_slot_opens():
    release = threading.Event()
    calls = []

    async def record(scope, receive, send):
        calls.append(scope["path"])
        await asyncio.to_thread(release.wait, 3)
        await ok(scope, receive, send)

    with running(record, max_concurrent_requests=1, max_pending_requests=1) as server:
        with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as active:
            active.request("GET", "/first")
            until(lambda: calls == ["/first"])
            try:
                with socket.create_connection(server.server_address, timeout=2) as waiting:
                    waiting.sendall(b"POST /submit HTTP/1.1\r\nHost: local\r\nContent-Length: 0\r\n\r\n")
                    until(lambda: server._requests == 2)
                until(lambda: len(server._runner.server_state.connections) == 1)
            finally:
                release.set()
            assert active.getresponse().read() == b"receipt"
        until(lambda: server._requests == 0)
        assert calls == ["/first"]
        assert query(server)[0] == 200


def test_shutdown_interrupts_partial_upload_but_finishes_receipt():
    finished, processing, reading = (threading.Event() for _ in range(3))

    async def upload(scope, receive, send):
        if scope["method"] == "POST":
            reading.set()
            while (await receive())["type"] != "http.disconnect":
                pass
            return
        processing.set()
        await asyncio.to_thread(finished.wait, 3)
        await ok(scope, receive, send)

    with running(upload, max_concurrent_requests=2) as server:
        with socket.create_connection(server.server_address, timeout=3) as partial:
            partial.sendall(b"POST / HTTP/1.1\r\nHost: local\r\nContent-Length: 200\r\n\r\nabc")
            assert reading.wait(2)
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=3)) as client:
                client.request("GET", "/receipt")
                assert processing.wait(2)
                server.request_shutdown()
                try:
                    assert partial.recv(1) == b""
                finally:
                    finished.set()
                assert client.getresponse().read() == b"receipt"
        server.shutdown()
        assert server._requests == 0


def test_drain_deadline_aborts_unfinished_async_requests(monkeypatch):
    started, cancelled = threading.Event(), threading.Event()

    async def stalled(scope, receive, send):
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(asgi_server, "_DRAIN_SECONDS", .1)
    with running(stalled) as server:
        with socket.create_connection(server.server_address, timeout=2) as client:
            client.sendall(b"GET / HTTP/1.1\r\nHost: local\r\n\r\n")
            assert started.wait(2)
            server.request_shutdown()
            assert cancelled.wait(2)
            assert client.recv(1) == b""
        server.shutdown()
        assert server._requests == 0


def test_assignment_import_allows_a_full_zip_plus_form_fields_only_on_the_authorized_route(test_application):
    """Exercise Uvicorn, body framing and the multipart parser, with a stub draft controller."""
    from autograde.platform_http import PlatformHTTPError

    test_application.PlatformASGI = REAL_APP
    base = "/courses/py_101-a/instructor"
    route = base + "/assignments/import"
    limit = 25 * 1024 * 1024

    def archive(data):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as bundle:
            bundle.writestr("synthetic.txt", data)
        return stream.getvalue()

    payload = archive(b"A" * (limit - len(archive(b""))))
    assert len(payload) == limit
    fields = {"csrf": "synthetic", "creation_key": "one", "no_deadline": "yes",
              "q": "python", "visibility": "draft", "page": "2"}
    prefix = "".join(
        f'--test\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
        for key, value in fields.items()
    ).encode() + (b'--test\r\nContent-Disposition: form-data; name="file"; filename="lesson.zip"\r\n'
                  b'Content-Type: application/zip\r\n\r\n')
    suffix = b"\r\n--test--\r\n"
    accepted = []

    def authorize(path, cookies, origin, auth):
        if origin != ORIGIN or cookies.get("teacher") != "synthetic":
            raise PlatformHTTPError(403, "forbidden", "Instructor required")

    def import_draft(method, path, form, cookies, origin, auth):
        accepted.append((method, path, form.pop("file") == payload, form))
        return {"ok": True}

    portal = SimpleNamespace(instructor=SimpleNamespace(matches=lambda _: True, authorize_upload=authorize),
                             admin_upload_slots=threading.BoundedSemaphore(1), portal_request=import_draft)
    with running(portal) as server:
        def send(path, length, chunks=None, *, authenticated=True):
            headers = {"Content-Type": "multipart/form-data; boundary=test", "Content-Length": str(length),
                       "Origin": ORIGIN}
            if authenticated:
                headers["Cookie"] = "teacher=synthetic"
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=10)) as client:
                client.request("POST", path, body=chunks, headers=headers)
                with client.getresponse() as response:
                    response.read()
                    return response.status

        length = len(prefix) + len(payload) + len(suffix)
        # Header-only rejections must not make the server wait for the declared body.
        assert send(route, length, authenticated=False) == 403
        assert send(route, limit + 64 * 1024 + 1) == 413
        assert send(base + "/gradebook/import", length) == 413
        # The multipart allowance must not extend the file limit itself.
        assert send(route, length + 1, [prefix, payload, b"A", suffix]) == 400
        assert send(route, length, [prefix, payload, suffix]) == 200
    assert accepted == [("POST", route, True, fields)]


def test_closed_teacher_tab_immediately_releases_stream_and_worker(test_application, monkeypatch):
    test_application.PlatformASGI = REAL_APP
    # Disconnect must interrupt the wait, not wait for the next poll or send.
    monkeypatch.setattr(classroom_stream, "POLL_SECONDS", 10)
    reads = []
    def snapshot(method, path, query, cookies, origin, auth):
        reads.append(path)
        return {"version": "a" * 64, "server_time": "tick"}

    path = "/instructor/api/v1/courses/py101/classroom/events"
    portal = SimpleNamespace(instructor=SimpleNamespace(matches=lambda path: True), portal_request=snapshot)
    with running(portal, max_concurrent_requests=4, readiness_check=lambda: True) as server:
        for _ in range(2):
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=2)) as client:
                client.request("GET", path, headers={"Origin": ORIGIN})
                with client.getresponse() as response:
                    assert response.status == 200
                    assert response.headers["Content-Type"].startswith("text/event-stream")
                    assert response.readline() == b"retry: 3000\n"
                    assert response.readline() == b"\n"
                    assert response.readline().startswith(b"id: ")
                    assert response.readline() == b"event: snapshot\n"
                    assert query(server, path)[0] == 429
                    assert query(server, "/readyz")[0] == 200
            until(lambda: server._requests == 0)
        assert reads == [path.removesuffix("/events")] * 2


def test_readyz_and_auth_rejection_use_same_dispatch_after_restart(test_application):
    test_application.PlatformASGI = REAL_APP
    ready = threading.Event()
    portal = SimpleNamespace(get_me=lambda token: {})
    with running(portal, readiness_check=ready.is_set) as server:
        assert query(server)[0] == 503
        ready.set()
        assert query(server)[0] == 200
        assert query(server, "/v1/me")[0] == 401
    with asgi_server.create_asgi_server(server.server_address, portal, public_base_url=ORIGIN,
                                        readiness_check=ready.is_set) as replacement:
        thread = threading.Thread(target=replacement.serve_forever, daemon=True)
        thread.start()
        assert replacement.wait_started()
        assert query(replacement)[0] == 200
        assert query(replacement, "/v1/me")[0] == 401
    thread.join(2)
    assert not thread.is_alive()


def test_uvicorn_silent_disconnect_stops_pinned_download_after_one_chunk(tmp_path):
    path = tmp_path / "bundle"
    path.write_bytes(b"x" * 4 * 1024 * 1024)
    cycle = SimpleNamespace(disconnected=False)
    writes = []

    async def silent_sender(event):
        # Uvicorn may return successfully after the peer left during drain().
        if event["type"] == "http.response.body":
            writes.append(len(event["body"]))
            cycle.disconnected = True

    scope = {"type": "http", "method": "GET", "raw_path": b"/v1/assignments/lab/starter",
             "headers": [(b"authorization", b"Bearer synthetic-token-test")]}
    facade = SimpleNamespace(get_bundle_starter=lambda *_: asgi_server.http.HTTPFileResult(200, path))
    with asgi_server.create_asgi_server(LOOPBACK, facade, public_base_url=ORIGIN) as listener:
        protocol = SimpleNamespace(listener=listener, config=SimpleNamespace(app=REAL_APP(listener)), cycle=cycle)
        asyncio.run(asgi_server._ProxyHTTP._dispatch(protocol, scope, None, silent_sender))
        assert writes == [1024 * 1024]
        assert listener.http_activity.snapshot()["active"] == 0


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason="POSIX learning worker")
def test_sync_broker_wait_ends_when_server_drains_real_worker(monkeypatch):
    import tempfile
    from pathlib import Path
    from autograde.learning_runtime import rpc, RuntimeFault

    monkeypatch.setattr(platform_asgi, "PlatformASGI", REAL_APP)
    monkeypatch.setattr(asgi_server, "_DRAIN_SECONDS", .15)
    ended = threading.Event()
    with tempfile.TemporaryDirectory(prefix="ag-rpc-") as directory, socket.socket(socket.AF_UNIX) as broker:
        path = Path(directory) / "s"
        broker.bind(str(path))
        path.chmod(0o600)
        broker.listen()
        broker.settimeout(4)

        def readiness():
            try:
                rpc(path, {"operation": "overview"})
            except RuntimeFault:
                ended.set()
            return False

        with running(object(), readiness_check=readiness) as server:
            with contextlib.closing(http.client.HTTPConnection(*server.server_address, timeout=4)) as client:
                client.request("GET", "/readyz")
                with broker.accept()[0] as connection:
                    assert b"overview" in connection.recv(1024)
                    server.request_shutdown()
                    assert ended.wait(3)
                    assert server._stopped.wait(3)
                    assert connection.recv(1) == b""
