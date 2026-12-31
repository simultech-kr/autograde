"""Observe two synthetic IDE requests after TLS, without recording request or response bodies."""
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler
import json
import re
import socketserver
import threading
import time


COMMAND = "/v1/classroom/commands/poll"
SHARE = "/v1/classroom/screen-share"


class Polling:
    """One authenticated IDE at a time. Keep only anonymous counters in the receipt."""

    def __init__(self, mode, *, share_supported=True):
        assert mode in {"legacy", "disabled"}
        self.mode = mode
        # A real WSL2 kernel is required by the WSLg capture bridge. When
        # exercising that bundle on X11, prove *no* share request was made,
        # even when the server does not advertise a policy.
        self.expect_probe = mode == "legacy" and share_supported
        self.lock = threading.Lock()
        self.records = []
        self.failure = None
        self.client = None
        self.started = None

    def scope(self, number, workspace):
        with self.lock:
            if workspace == "starter":
                self.client = None
            self.started = None
            self.records.append(dict(session=number, workspace=workspace, command_ok=0,
                                     disabled_404=0, continued_ms=0))

    def observed(self, path, sent, status, received):
        with self.lock:
            client = sent.get("client_session_id")
            if not self.records or not isinstance(client, str) or not re.fullmatch(r"[\w-]{8,96}", client):
                self.failure = "missing IDE scope"
                return
            if self.client is not None and self.client != client:
                self.failure = "unexpected IDE session switch"
                return
            self.client = client
            row = self.records[-1]
            now = time.monotonic()
            if path == COMMAND and status == 200 and isinstance(received.get("commands"), list):
                if ((self.mode == "legacy" and "screen_share_enabled" in received)
                        or (self.mode == "disabled" and received.get("screen_share_enabled") is not False)):
                    self.failure = "unexpected sharing policy"
                    return
                row["command_ok"] += 1
                if not self.expect_probe and self.started is None:
                    self.started = now
                if self.started is not None:
                    row["continued_ms"] = int((now - self.started) * 1000)
            elif (path == SHARE and self.expect_probe and sent.get("action") == "poll"
                  and status == 404 and received.get("error", {}).get("code") == "screen_share_disabled"):
                row["disabled_404"] += 1
                if row["disabled_404"] > 1:
                    self.failure = "repeated disabled share poll"
                self.started = now
            else:
                route = "commands" if path == COMMAND else "share"
                self.failure = f"unexpected {route} response ({status})"

    def ready(self, *, prolonged=False):
        # Require another successful command response after the old 15 s retry
        # interval. Merely sleeping without a live connection cannot pass.
        with self.lock:
            assert not self.failure, self.failure
            row = self.records[-1]
            return (row["command_ok"] > 0 and row["disabled_404"] == int(self.expect_probe)
                    and (not prolonged or row["continued_ms"] >= 17_000))

    def wait(self, page, *, prolonged=False):
        deadline = time.monotonic() + (32 if prolonged else 12)
        while time.monotonic() < deadline:
            if self.ready(prolonged=prolonged):
                return
            page.wait_for_timeout(100)
        raise AssertionError("IDE polling coverage incomplete")

    @contextmanager
    def observe(self, root):
        # Only the temporary test proxy uses this private socket. The delivered
        # proxy configuration, API port, IDE authority and TLS trust stay intact.
        socket = root / "run/polls.sock"
        assert re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(socket)) and root.resolve() == root
        with socketserver.UnixStreamServer(str(socket), _Relay) as server:
            server.probe = self
            reader = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
            reader.start()
            try:
                yield
            finally:
                server.shutdown()
                reader.join(timeout=6)
                socket.unlink()
        assert not self.failure, self.failure

    @staticmethod
    def config(local, root):
        start = "    location / {\n        limit_req zone=portal_api burst=200 nodelay;\n"
        assert local.count(start) == 1
        block = start + local.split(start, 1)[1].split("\n    }", 1)[0] + "\n    }\n"
        upstream = "proxy_pass http://127.0.0.1:18080;"
        assert block.count(upstream) == 1 and "access_log off;" in block
        template = block.replace(upstream, f"proxy_pass http://unix:{root}/run/polls.sock:;")
        locations = "".join(template.replace("location / {", "location = " + path + " {")
                            for path in (COMMAND, SHARE))
        return local.replace(start, locations + start)


class _Relay(BaseHTTPRequestHandler):
    """No HTTP listener on the host network. Forward only two fixed synthetic POSTs."""
    timeout = 5

    def log_message(self, *args):
        pass

    def do_POST(self):
        upstream = http.client.HTTPConnection("127.0.0.1", 18080, timeout=4)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path not in (COMMAND, SHARE) or not 0 < size <= 1024:
                raise ValueError
            payload = self.rfile.read(size)
            headers = {k: self.headers[k] for k in ("Host", "Authorization", "Content-Type", "X-Forwarded-Proto")}
            upstream.request("POST", self.path, payload, headers)
            response = upstream.getresponse()
            data = response.read(65537)
            if len(data) > 65536:
                raise ValueError
            self.server.probe.observed(self.path, json.loads(payload), response.status, json.loads(data))
            self.send_response_only(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            # No raw request line, identifiers, authentication material or error body.
            self.server.probe.failure = "IDE observation failed"
        finally:
            upstream.close()
