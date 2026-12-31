"""Bounded Uvicorn HTTP/1.1 listeners for the loopback side of the TLS proxy.

Each listener owns a loop and a bounded pool. The portal process owns signal
handling, grading workers, storage and authentication. No Uvicorn reload,
worker spawning, forwarded-header trust or access logging is used.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import logging
import socket
import threading
from urllib.parse import urlsplit

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

from . import platform_http as http
from .platform_events import emit_operator_event


_DRAIN_SECONDS = 20
# Keep the same FIFO and slot limits while absorbing one short classroom burst.
# This budget only covers admission. The application still checks the deadline.
_SUBMISSION_PENDING_SECONDS = 5.0
_MAX_HEADER_BYTES = 32 * 1024
# Suppress Uvicorn's raw exception formatting on individual connections.
# The shared dispatcher emits allowlisted events with correlation IDs.
_QUIET = logging.Logger("autograde.private.transport", level=logging.CRITICAL + 1)


class _Config(uvicorn.Config):
    def configure_logging(self):
        # Even access_log=False normally clears process-wide logger handlers.
        # Do not change the host application's logging from either thread.
        pass


def _submission_request(facade, scope):
    path = scope.get("path", "")
    return (scope["method"] == "POST" and path.endswith("/submissions")
            and not scope.get("query_string") and callable(getattr(facade, "portal_request", None))
            and http._STUDENT_CODE_FORM.fullmatch(path) is not None
            and scope.get("raw_path") == path.encode("ascii"))


class _ProxyHTTP(H11Protocol):
    """Bound idle sockets before a request exists, then admit one request."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.logger = _QUIET
        self.access_log = False
        # Always invoke the explicitly configured ASGI3 callable. With a host
        # logger at TRACE Uvicorn can otherwise insert a message dump middleware.
        self.app = self._dispatch
        self.listener = self.config.listener
        self._header_deadline = None

    def connection_made(self, transport):
        super().connection_made(transport)
        if self.listener._closing or len(self.connections) > self.listener.connection_limit:
            self.listener.http_activity.admission(rejected=1)
            transport.write(http._OVERLOAD_RESPONSE)
            transport.close()
            return
        self._header_deadline = self.loop.call_later(self.listener.request_timeout_seconds, transport.abort)

    def data_received(self, data):
        super().data_received(data)
        if self.cycle is not None and self._header_deadline is not None:
            self._header_deadline.cancel()
            self._header_deadline = None

    def connection_lost(self, exc):
        if self._header_deadline is not None:
            self._header_deadline.cancel()
        super().connection_lost(exc)

    def shutdown(self):
        # Do not wait out a body timeout on an incomplete upload. Finished
        # requests can still commit and deliver their receipt while draining.
        if self.cycle is None or self.cycle.more_body:
            self.transport.abort()
        else:
            super().shutdown()

    async def _dispatch(self, scope, receive, send):
        listener = self.listener
        cycle = self.cycle
        submission = _submission_request(listener.facade, scope)

        async def send_if_connected(message):
            # Uvicorn may silently ignore a send after connection_lost, even
            # if it was waiting on backpressure. Stop a large file at the
            # current chunk and release the pinned file/transfer slot.
            if cycle.disconnected:
                raise ConnectionAbortedError
            if submission and message["type"] == "http.response.start" and message["status"] == 503:
                listener.http_activity.submission_event("busy")
            await send(message)
            if cycle.disconnected:
                raise ConnectionAbortedError

        if not await listener._admit(submission=submission):
            listener.http_activity.admission(rejected=1)
            if http.is_student_login(listener.facade, scope["method"], scope.get("path")):
                listener.http_activity.student_login_response(503)
            await _unavailable(send)
            return
        try:
            if not cycle.disconnected:
                await self.config.app(scope, receive, send_if_connected)
        except Exception as exc:
            emit_operator_event("asgi_dispatch_failed", component="http", exception=exc)
            # Uvicorn sends 500 before headers or closes a partial response.
            raise
        finally:
            listener._release()


async def _unavailable(send):
    headers = [(k.lower().encode("ascii"), v.encode("ascii")) for k, v in http._SECURITY_HEADERS.items()]
    headers.extend([(b"content-type", b"application/json; charset=utf-8"), (b"retry-after", b"1"),
                    (b"content-length", str(len(http._OVERLOAD_BODY)).encode("ascii"))])
    await send({"type": "http.response.start", "status": 503, "headers": headers})
    await send({"type": "http.response.body", "body": http._OVERLOAD_BODY})


class _Runner(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            self.config.listener._started.set()
            self.config.listener._startup_done.set()


def _validate_https(origin):
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("", "/") or parsed.port == 0
            or parsed.netloc.endswith(":") or "?" in origin or "#" in origin
            or any(ord(c) <= 32 for c in origin)):
        raise ValueError("uvicorn-asgi requires a public HTTPS origin")


class ASGIServer:
    """Single-use, prebound server with the portal's synchronous lifecycle."""

    def __init__(self, address, facade, **options):
        host, port = address
        if not isinstance(host, str) or "%" in host or not http._is_loopback_host(host):
            raise ValueError("uvicorn-asgi only listens on loopback")
        if options.get("external_access_mode", "disabled") != "disabled":
            raise ValueError("uvicorn-asgi does not permit insecure external access")
        if options.get("public_base_url") is not None:
            _validate_https(options["public_base_url"])
        # Never resolve localhost via a potentially misconfigured resolver.
        literal = ipaddress.ip_address("127.0.0.1" if host.lower() == "localhost" else host)
        self.server_address = (str(literal), port)
        http.configure_http_application(self, facade, **options)
        self._lifecycle = threading.Lock()
        self._startup_done = threading.Event()
        self._started = threading.Event()
        self._stopped = threading.Event()
        self._closing = False
        self._thread = self._runner = None
        self._requests = 0
        self._slots = asyncio.Semaphore(self.max_concurrent_requests)
        self._capacity = self.max_concurrent_requests + self.max_pending_requests
        # Include a bounded allowance for sockets still sending headers.
        self.connection_limit = self._capacity + self.max_concurrent_requests
        self.socket = socket.create_server(self.server_address,
                                           family=socket.AF_INET6 if literal.version == 6 else socket.AF_INET,
                                           backlog=min(self.connection_limit, socket.SOMAXCONN))
        self.server_address = self.socket.getsockname()[:2]
        self.server_port = self.server_address[1]

    async def _admit(self, *, submission=False):
        # Owned by this listener's event loop. One bounded FIFO wave can wait
        # for a handler without allocating another worker or reading an upload.
        if self._closing:
            return False
        if self._requests >= self._capacity:
            if submission:
                self.http_activity.submission_event("full")
            return False
        self._requests += 1
        waiting = self._slots.locked()
        try:
            if waiting:
                self.http_activity.admission(waiting=1)
                if submission:
                    self.http_activity.submission_event("waited")
                timeout = _SUBMISSION_PENDING_SECONDS if submission else http._PENDING_TIMEOUT_SECONDS
                await asyncio.wait_for(self._slots.acquire(), timeout=timeout)
            else:
                await self._slots.acquire()
        except asyncio.TimeoutError:
            self._requests -= 1
            if submission:
                self.http_activity.submission_event("expired")
            return False
        except BaseException:
            self._requests -= 1
            raise
        finally:
            if waiting:
                self.http_activity.admission(waiting=-1)
        self.http_activity.admission(active=1)
        if self._closing:
            self._release()
            return False
        return True

    def _release(self):
        self._requests -= 1
        self.http_activity.admission(active=-1)
        self._slots.release()

    async def _serve(self):
        from .platform_asgi import PlatformASGI

        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _loop, info: emit_operator_event(
            "asgi_transport_failed", component="http", exception=info.get("exception")))
        # asyncio.run drains the default executor before the listener exits.
        loop.set_default_executor(ThreadPoolExecutor(max_workers=self.max_concurrent_requests,
                                                    thread_name_prefix="autograde-asgi"))
        config = _Config(
            PlatformASGI(self), http=_ProxyHTTP, ws="none", lifespan="off", interface="asgi3",
            workers=1, proxy_headers=False, forwarded_allow_ips="", log_config=None, access_log=False,
            server_header=False, headers=[("connection", "close")], backlog=self.connection_limit,
            h11_max_incomplete_event_size=_MAX_HEADER_BYTES, timeout_graceful_shutdown=_DRAIN_SECONDS,
        )
        config.listener = self
        self._runner = _Runner(config)
        if self._closing:
            return
        try:
            await self._runner.serve(sockets=[self.socket])
        finally:
            for connection in list(self._runner.server_state.connections):
                connection.transport.abort()

    def serve_forever(self):
        with self._lifecycle:
            if self._closing:
                return
            if self._thread is not None:
                raise RuntimeError("ASGI listener already running")
            self._thread = threading.current_thread()
        try:
            _validate_https(self.public_base_url)
            asyncio.run(self._serve(), debug=False)
        finally:
            self._closing = True
            self.socket.close()
            self._startup_done.set()
            self._stopped.set()

    def wait_started(self, timeout=5):
        """Return false on timeout, bind/start failure or shutdown."""
        return self._startup_done.wait(timeout) and self._started.is_set() and not self._closing

    def request_shutdown(self):
        """Tell both listeners to drain before waiting on either of them."""
        with self._lifecycle:
            self._closing = True
            if self._runner is not None:
                self._runner.should_exit = True
            if self._thread is None:
                self.socket.close()
                self._startup_done.set()
                self._stopped.set()

    def shutdown(self):
        self.request_shutdown()
        if self._thread is not threading.current_thread():
            self._stopped.wait()

    def server_close(self):
        self.shutdown()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.server_close()


def create_asgi_server(address, facade, **options):
    return ASGIServer(address, facade, **options)
