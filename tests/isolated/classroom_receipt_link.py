"""Loopback-only teacher request scenarios for the disposable installed classroom."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
import re
import secrets

from receipt_link import Link as ReceiptLink


_BASELINE = "Autograde-Expected-Latest"
_EVENTS = {
    "direct": ["new"],
    "lost": ["new", "hidden", "replay", "hidden", "replay", "hidden", "found"],
    "race": ["competing", "submission_changed"],
    "stripped": ["guard_rejected"],
}


def _forward(verb, path, fields, raw=None):
    with closing(HTTPConnection("127.0.0.1", 18080, timeout=15)) as server:
        server.request(verb, path, raw, fields)
        with server.getresponse() as reply:
            body = reply.read(65537)
            assert len(body) <= 65536 and "no-store" in reply.getheader("Cache-Control", "")
            return reply.status, body, json.loads(body)


class Link(ReceiptLink):
    """Reuse the private Nginx locations, UNIX socket and response-loss handler."""

    uploads = 0
    receipt = None

    def __init__(self, *, guarded=False):
        super().__init__()
        self.guarded = guarded
        self.checks = []
        self.force_initial = False

    def _probe(self, req):
        assert self.mode == "idle" and req.headers.get("Content-Length") == "0"
        assert "Cookie" not in req.headers and "Authorization" not in req.headers
        fields = {k: req.headers[k] for k in ("Host", "X-Forwarded-Proto", "Idempotency-Key",
                                              "Content-Type", _BASELINE)}
        initial = fields[_BASELINE] == "none"
        if self.force_initial:
            fields[_BASELINE] = "none"
        status, body, result = _forward("POST", req.path, fields, b"")
        assert status == (400 if self.force_initial and not initial else 200)
        self.checks.append((initial, status))
        return status, body

    def start(self, mode, prior_id=None):
        if not __debug__ or self.failed or self.mode != "idle" or mode not in _EVENTS:
            raise ValueError("An idle synthetic classroom relay is required")
        assert prior_id is None or re.fullmatch(r"bsub_[A-Za-z0-9_-]{1,123}", prior_id)
        super().start("direct")
        self.mode = mode
        self.expected = prior_id or "none"

    def _verify_receipt(self, result):
        submission = result["submission"]
        assert submission["assignment_id"] == self.assignment
        assert submission["source_sha256"] == self.content and submission["source_size_bytes"] == self.size
        sid = submission["submission_id"]
        assert re.fullmatch(r"bsub_[A-Za-z0-9_-]{1,123}", sid) and sid != self.expected
        assert self.receipt is None or self.receipt == sid
        self.receipt = sid

    def _handle(self, req, verb):
        if self.guarded and verb == "POST" and req.path == "/v1/assignments/AutogradeReadiness/submissions":
            return self._probe(req)
        assert not self.failed and self.mode in _EVENTS and verb in ("POST", "GET")
        route = "submissions" if verb == "POST" else "submission-receipt"
        match = re.fullmatch(r"/v1/assignments/([A-Za-z0-9][A-Za-z0-9._:-]*)/" + route, req.path)
        assert match
        headers = req.headers
        fields = {k: headers[k] for k in ("Host", "Authorization", "Idempotency-Key", _BASELINE,
                  "Content-Type", "Accept", "X-Forwarded-Proto", "Cache-Control") if k in headers}
        assert fields["X-Forwarded-Proto"] == "https" and fields["Authorization"].startswith("Bearer ")
        key = fields["Idempotency-Key"]
        assert headers.get_all("Idempotency-Key") == [key]
        if self.guarded and verb == "POST":
            marker, key, checksum = key.split("~")
            assert marker == "ag1" and checksum == sha256(self.expected.encode("ascii")).hexdigest()
        assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}", key)
        key_hash = sha256(key.encode("ascii")).hexdigest()
        size = int(headers.get("Content-Length", "0"))
        if verb == "GET":
            assert self.mode == "lost" and self.events == _EVENTS["lost"][:-1]
            assert size == 0 and _BASELINE not in fields and key_hash == self.key and match[1] == self.assignment
            status, body, result = _forward(verb, req.path, fields)
            assert status == 200 and result["lookup"] == "bundle-receipt-v1"
            assert result["key_sha256"] == self.key and result["latest_submission_id"] == self.receipt
            self._verify_receipt(result)
            self.events.append("found")
            return status, body

        assert headers.get_all(_BASELINE) == [self.expected]
        assert fields["Content-Type"] == "application/gzip" and 0 < size <= 256 * 1024
        assert self.uploads < (3 if self.mode == "lost" else 1)
        raw = req.rfile.read(size)
        assert len(raw) == size
        digest = "sha256:" + sha256(raw).hexdigest()
        if not self.uploads:
            assert key_hash not in self._seen
            self._seen.add(key_hash)
            self.key, self.assignment, self.content, self.size = key_hash, match[1], digest, size
        assert (key_hash, match[1], digest, size) == (self.key, self.assignment, self.content, self.size)
        self.uploads += 1
        if self.mode == "stripped":
            assert self.guarded
            del fields[_BASELINE]
            status, body, result = _forward(verb, req.path, fields, raw)
            assert status == 400 and result["error"]["code"] == "invalid_expected_latest"
            self.events.append("guard_rejected")
            return status, body
        if self.mode == "race":
            # Hold the IDE request at the relay while a competing submission
            # commits first. Only its key differs from the reviewed request.
            other = secrets.token_hex(16)
            other_hash = sha256(other.encode("ascii")).hexdigest()
            assert other_hash not in self._seen
            self._seen.add(other_hash)
            if self.guarded:
                other = f"ag1~{other}~{checksum}"
            status, _, winner = _forward(verb, req.path, {**fields, "Idempotency-Key": other}, raw)
            assert status == 202 and winner["replayed"] is False
            self._verify_receipt(winner)
            self.events.append("competing")
            status, body, result = _forward(verb, req.path, fields, raw)
            assert status == 409 and result == {"error": {
                "code": "submission_changed",
                "message": "The latest submission changed. Review it before submitting again.",
            }}
            self.events.append("submission_changed")
            return status, body

        status, body, result = _forward(verb, req.path, fields, raw)
        assert status == 202 and result["replayed"] is (self.uploads > 1)
        self._verify_receipt(result)
        self.events.append("replay" if result["replayed"] else "new")
        if self.mode == "lost":
            return self.fail("hidden")
        return status, body

    def check(self, mode):
        assert not self.failed and self.mode == mode and self.events == _EVENTS[mode]
        assert bool(self.receipt) == (mode != "stripped") and self.uploads == (3 if mode == "lost" else 1)
        self.mode = "idle"
        return dict(scenario=mode, events=list(self.events), uploads=self.uploads)
