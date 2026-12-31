"""Synthetic, local-only receipt fault scenarios for the installed classroom."""
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler
import json
import re
from socketserver import UnixStreamServer
from threading import Thread


class Link:
    """Relay only this trial's submission and receipt routes. Never persist request data."""

    def __init__(self):
        self.failed = False
        self.mode = "idle"
        self.events = []
        self._seen = set()

    def start(self, mode):
        assert mode in ("direct", "lost", "missed", "lookup")
        self.mode = mode
        self.events = []
        self.uploads = 0
        self.receipt = self.key = self.content = None

    def _handle(self, req, verb):
        route = "submissions" if verb == "POST" else "submission-receipt"
        assert re.fullmatch("/v1/assignments/[A-Za-z0-9][A-Za-z0-9._:-]*/"+route, req.path)
        size = int(req.headers.get("Content-Length", "0"))
        assert 0 < size <= 256 * 1024 if verb == "POST" else size == 0
        raw = req.rfile.read(size)
        assert len(raw) == size
        fields = {k: req.headers[k] for k in ("Host", "Idempotency-Key", "Authorization",
                  "Content-Type", "Accept", "X-Forwarded-Proto", "Cache-Control") if k in req.headers}
        key = fields["Idempotency-Key"]
        assert fields["X-Forwarded-Proto"] == "https" and self.mode != "idle"
        if self.key is None:
            assert verb == "POST" and key not in self._seen
            self._seen.add(key)
            self.key, self.content = key, sha256(raw).digest()
        assert key == self.key
        if verb == "POST":
            assert fields["Content-Type"] == "application/gzip" and sha256(raw).digest() == self.content
            self.uploads += 1
            if self.mode == "missed" and self.uploads <= 3:
                return self.fail("before")
        elif self.mode == "lost" and "unavailable" not in self.events:
            return self.fail("unavailable")
        server = HTTPConnection("127.0.0.1", 18080, timeout=15)
        try:
            server.request(verb, req.path, raw if size else None, fields)
            response = server.getresponse()
            body = response.read(65537)
            assert len(body) <= 65536
            result = json.loads(body)
            assert response.status == (202 if verb == "POST" else 200), response.status
            submission = result["submission"]
            if verb == "POST":
                assert result["replayed"] is (self.receipt is not None)
                self.events.append("replay" if self.receipt else "new")
                self.receipt = self.receipt or submission["submission_id"]
                assert self.receipt == submission["submission_id"]
                if self.mode in ("lost", "lookup"):
                    return self.fail("hidden")
            else:
                assert result["lookup"] == "bundle-receipt-v1"
                assert result["key_sha256"] == sha256(key.encode()).hexdigest()
                if self.receipt is None:
                    assert submission is None and result["latest_submission_id"] is None
                    self.events.append("missing")
                else:
                    assert result["latest_submission_id"] == submission["submission_id"] == self.receipt
                    self.events.append("found")
            return response.status, body
        finally:
            server.close()

    def fail(self, event):
        self.events.append(event)
        return 503, b'{"error":{"code":"service_unavailable","message":"synthetic interruption"}}'

    def check(self, mode):
        assert not self.failed and self.mode == mode
        expected = {
            "direct": ["new"],
            "lost": ["new","hidden","replay","hidden","replay","hidden","unavailable","found"],
            "missed": ["before"]*3 + ["missing","missing","new"],
            "lookup": ["new","hidden","replay","hidden","replay","hidden","found"],
        }[mode]
        assert self.events == expected
        self.mode = "idle"
        return dict(scenario=mode, events=list(self.events), uploads=self.uploads)

    @staticmethod
    def config(local, root):
        """Only a separate test config points at the private UNIX socket."""
        assert re.fullmatch(r"/private/tmp/aglab\.[a-zA-Z0-9]{8}/(?:test|standard|google)/work-[a-zA-Z0-9_-]+/server", str(root))
        assert root.resolve() == root and len(str(root)) < 81
        prefix = "    location ~ ^/v1/assignments/[A-Za-z0-9][A-Za-z0-9._:-]*/"
        upload = prefix + "(?:submissions|learning-checkpoints)$ {"
        default = "    location / {\n        limit_req zone=portal_api burst=200 nodelay;"
        upstream = "proxy_pass http://127.0.0.1:18080;"
        assert local.count(upload) == local.count(default) == 1
        locations = []
        for start, action in ((upload, "submissions"), (default, "submission-receipt")):
            body = local[local.index(start):].split("\n    }", 1)[0].split(" {\n", 1)[1]
            assert body.count(upstream) == 1 and "access_log off;" in body
            body = body.replace(upstream, f"proxy_pass http://unix:{root}/run/r.sock:;")
            locations.append(prefix + action + "$ {\n" + body + "\n    }\n")
        return local.replace(upload, "".join(locations) + upload)

    @contextmanager
    def observe(self, root):
        sock = root/"run/r.sock"
        with UnixStreamServer(str(sock), _Request) as srv:
            srv.link = self
            worker = Thread(target=srv.serve_forever, args=(.05,), daemon=True)
            worker.start()
            try:
                yield
            finally:
                srv.shutdown()
                worker.join(timeout=5)
                sock.unlink()
        assert not self.failed


class _Request(BaseHTTPRequestHandler):
    timeout = 16

    def log_message(self, *args):
        pass

    def reply(self):
        link = self.server.link
        try:
            status, raw = link._handle(self, self.command)
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if status == 503:
                self.send_header("Retry-After", "0")
            self.end_headers()
            self.wfile.write(raw)
        except Exception as error:  # noqa: BLE001 - relay logs must never contain request credentials
            link.failed = True
            trace = error.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            print("relay error", type(error).__name__, trace.tb_lineno, flush=True)

    do_GET = do_POST = reply
