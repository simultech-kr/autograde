"""ASGI 3 transport for the portal and IDE's shared synchronous request policy.

The listener admits a bounded number of requests. Each admitted request owns
one worker while it uses synchronous SQLite, file and course services. Only
the event loop touches receive/send. An upload is read on demand *after*
the route's media type and byte limits have been checked. Each response
write waits for the transport, so downloads and SSE don't queue up in RAM.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
from http.client import HTTPMessage
import re
import secrets
import threading
import time

from .platform_http import PlatformHTTPError, PlatformRequest, _MAX_TARGET_BYTES
from .request_lifetime import forced_drain

_MAX_HEADER_BYTES = 32 * 1024
_HEADER_TOKEN = re.compile(rb"[!#$%&'*+\-.^_\x60|~0-9A-Za-z]+")
_SINGLETON = {
    "host", "content-length", "content-type", "authorization", "origin", "cookie",
    "sec-fetch-site", "x-autograde-lan-proxy", "x-real-ip", "x-forwarded-proto",
}
_HOP_BY_HOP = {"connection", "transfer-encoding", "keep-alive", "upgrade", "trailer"}


def _invalid():
    return PlatformHTTPError(400, "invalid_request", "Invalid HTTP request")


def _target(scope):
    # ASGI path is already decoded. Preserve raw escapes for the same checks
    # on encoded separators, invalid UTF-8, duplicate fields and byte budgets.
    path, query = scope.get("raw_path"), scope.get("query_string", b"")
    if not isinstance(path, bytes) or not isinstance(query, bytes):
        raise _invalid()
    if len(path) + len(query) + bool(query) > _MAX_TARGET_BYTES:
        raise PlatformHTTPError(414, "uri_too_long", "Request target is too long")
    raw = path + (b"?" + query if query else b"")
    if (not path.startswith(b"/") or path.startswith(b"//") or b"?" in path or b"#" in raw
            or not re.fullmatch(rb"[\x21-\x7e]+", raw)):
        raise _invalid()
    return raw.decode("ascii")


def _headers(items):
    fields = HTTPMessage()
    total = 0
    for index, (key, value) in enumerate(items):
        total += len(key) + len(value) + 4
        if total > _MAX_HEADER_BYTES or index >= 100:
            raise PlatformHTTPError(431, "headers_too_large", "Request headers are too large")
        if not _HEADER_TOKEN.fullmatch(key) or re.search(rb"[\x00-\x08\x0a-\x1f\x7f]", value):
            raise _invalid()
        name = key.decode("ascii").lower()
        if name in _SINGLETON and name in fields:
            raise _invalid()
        fields.set_raw(name, value.decode("latin-1"))
    if "expect" in fields:
        raise PlatformHTTPError(417, "expectation_failed", "Expect is not supported")
    return fields


class _Exchange(PlatformRequest):
    """Per-request state. Never replay HTTP text into a second HTTP parser."""

    def __init__(self, server, scope, receive, send):
        self.server = server
        self.loop = asyncio.get_running_loop()
        self.scope = scope
        self.receive = receive
        self.send = send
        self.command = scope["method"]
        self.client_address = scope.get("client") or ("", 0)
        self.path = "/"
        self.rfile = self.wfile = self
        self.closed = threading.Event()
        self.abandon_waits = threading.Event()
        self.peer_disconnected = self.closed
        self.pending = None
        self.monitor = None
        self.status = None
        self.outgoing = []
        self.started = False
        self.streaming = False
        self.remaining = None
        self.chunk = memoryview(b"")
        self.read_deadline = None

    def _wait(self, coro, timeout):
        if self.closed.is_set() or self.loop.is_closed():
            coro.close()
            raise ConnectionAbortedError
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        self.pending = future
        try:
            if self.closed.is_set():
                future.cancel()
            return future.result(timeout=max(0, timeout))
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise TimeoutError from None
        except concurrent.futures.CancelledError:
            raise ConnectionAbortedError from None
        finally:
            self.pending = None

    async def _read_chunk(self):
        while True:
            event = await self.receive()
            if event["type"] == "http.disconnect":
                self.closed.set()
                raise ConnectionAbortedError
            if event["type"] != "http.request":
                raise _invalid()
            data = event.get("body", b"")
            self.remaining -= len(data)
            if self.remaining < 0 or (not event.get("more_body") and self.remaining):
                raise _invalid()
            if self.remaining == 0:
                # h11 can send the end-of-message in a separate empty frame.
                while event.get("more_body"):
                    event = await self.receive()
                    if event["type"] != "http.request" or event.get("body"):
                        raise _invalid()
                return memoryview(data)
            if data:
                return memoryview(data)

    def read(self, count):
        if self.remaining is None:
            self.remaining = self._content_length(required=True)
            # Authorization has finished and the route has checked its limit.
            # Allow a large classroom archive to make steady progress while
            # bounding total worker time even if the sender trickles bytes.
            slack = min(180, self.remaining / (512 * 1024))
            self.read_deadline = time.monotonic() + self.server.request_timeout_seconds + slack
        if not 0 <= count <= self.remaining + len(self.chunk):
            raise _invalid()
        result = bytearray()
        while len(result) < count:
            if not self.chunk:
                try:
                    budget = min(self.server.request_timeout_seconds, self.read_deadline - time.monotonic())
                    if budget <= 0:
                        raise TimeoutError
                    self.chunk = self._wait(self._read_chunk(), budget)
                except TimeoutError:
                    raise PlatformHTTPError(408, "request_timeout", "Request body timed out") from None
            size = min(count - len(result), len(self.chunk))
            result.extend(self.chunk[:size])
            self.chunk = self.chunk[size:]
        return bytes(result)

    def send_response(self, status):
        if self.started:
            raise ConnectionAbortedError
        self.status = status
        self.outgoing = []

    def send_header(self, name, value):
        key = name.lower()
        if key not in _HOP_BY_HOP:
            if key == "content-type" and value.startswith("text/event-stream"):
                self.streaming = True
            self.outgoing.append((key.encode("ascii"), value.encode("latin-1")))

    async def _watch_reader(self):
        # SSE is a bodyless GET, so no other coroutine can be reading here.
        while not self.closed.is_set():
            if (await self.receive())["type"] == "http.disconnect":
                self.closed.set()
                return

    async def _emit(self, event):
        if self.closed.is_set():
            raise ConnectionAbortedError
        await self.send(event)
        if event["type"] == "http.response.start" and self.streaming:
            self.monitor = asyncio.create_task(self._watch_reader())

    def _write_event(self, event):
        timeout = self.server.request_timeout_seconds
        if hasattr(self, "_attachment_deadline"):
            timeout = min(timeout, self._attachment_deadline - time.monotonic())
        try:
            if timeout <= 0:
                raise TimeoutError
            self._wait(self._emit(event), timeout)
        except OSError:
            self.closed.set()
            if hasattr(self, "_attachment_size"):
                raise  # Preserve the reason for the private attachment event.
            raise ConnectionAbortedError from None
        except RuntimeError:
            self.closed.set()
            raise ConnectionAbortedError from None

    def end_headers(self):
        self.started = True
        self._write_event({"type": "http.response.start", "status": self.status, "headers": self.outgoing})

    def write(self, data):
        if self.command != "HEAD" and self.status not in {204, 304}:
            self._write_event({"type": "http.response.body", "body": data, "more_body": True})
        return len(data)

    def flush(self):
        # Every write already waits for ASGI send.
        pass

    def _write_attachment_chunk(self, chunk, *, final):
        # A peer can close as soon as it has read Content-Length bytes.
        # Finish with those bytes so a later empty send cannot report a
        # disconnect after the whole attachment has already been written.
        body = b"" if self.command == "HEAD" or self.status in {204, 304} else chunk
        self._write_event({"type": "http.response.body", "body": body, "more_body": not final})
        return len(chunk)

    def run(self):
        token = forced_drain.set(self.abandon_waits)
        try:
            self.operation_request_id = secrets.token_hex(16)
            try:
                self.path = _target(self.scope)
                self.headers = _headers(self.scope["headers"])
            except PlatformHTTPError as error:
                self._send_error_result(error)
            else:
                self._dispatch(self.command)
            if self.started and not self.closed.is_set() and not hasattr(self, "_attachment_size"):
                self._write_event({"type": "http.response.body", "body": b"", "more_body": False})
        except ConnectionAbortedError:
            # The peer left, or writing the response timed out. Never send a
            # second response after headers, or retry an accepted submission.
            self.closed.set()
        finally:
            forced_drain.reset(token)


class PlatformASGI:
    """HTTP-only application. The server owns startup, admission and drain."""

    def __init__(self, server):
        self.server = server

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            raise RuntimeError("Only HTTP requests are supported")
        exchange = _Exchange(self.server, scope, receive, send)
        try:
            await exchange.loop.run_in_executor(None, exchange.run)
        except asyncio.CancelledError:
            if self.server._closing:
                exchange.abandon_waits.set()
            raise
        finally:
            exchange.closed.set()
            pending = exchange.pending
            if pending is not None:
                pending.cancel()
            if exchange.monitor is not None:
                exchange.monitor.cancel()
                await asyncio.gather(exchange.monitor, return_exceptions=True)
