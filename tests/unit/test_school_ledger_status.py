"""Only throwaway OpenSSH keys and synthetic dispatch hashes are used here."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

import pytest

from scripts.school_ledger import status

DISPATCH = sha256(b"test-only dispatch").hexdigest()
START = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    def advance(seconds):
        monkeypatch.setattr(status, "_now", lambda: START + timedelta(seconds=seconds))
    advance(0)
    return advance


@pytest.fixture(scope="module")
def sign():
    with tempfile.TemporaryDirectory(prefix="test-only-status-") as root:
        def ssh(*args, raw=b""):
            return subprocess.run(
                ["/usr/bin/ssh-keygen", *args], cwd=root, env={"HOME": root, "LC_ALL": "C"},
                input=raw, capture_output=True, check=True, timeout=15,
            ).stdout

        ssh("-q", "-t", "ed25519", "-C", "synthetic", "-N", "", "-f", "signer")
        public = (Path(root) / "signer.pub").read_bytes()
        pin = ssh("-lf", "signer.pub", "-E", "sha256").decode().split()[1]

        def proof(query, reply, namespace=status.NAMESPACE):
            signature = ssh("-Y", "sign", "-n", namespace, "-f", "signer", raw=reply)
            return dict(request_raw=query, response_raw=reply, public_key=public,
                        fingerprint=pin, signature=signature, dispatch_sha256=DISPATCH)
        yield proof


def change(raw, **fields):
    return (json.dumps(json.loads(raw) | fields, sort_keys=True, separators=(",", ":")) + "\n").encode()


def fails(code, function, *args, **kwargs):
    with pytest.raises(ValueError) as caught:
        function(*args, **kwargs)
    assert str(caught.value) == status.ADVICE["status_" + code]


@pytest.mark.parametrize("state", ["active", "cancelled", "replaced"])
def test_signed_snapshot_is_bound_to_one_request(sign, state):
    raw = status.request(DISPATCH)
    query = status.read_request(raw)
    assert query == dict(schema="autograde.dispatch-status-request.v1", dispatch_sha256=DISPATCH,
                         nonce=query["nonce"], requested_at="2026-01-01T12:00:00Z")
    assert len(bytes.fromhex(query["nonce"])) == 32
    reply = status.response(raw, state)
    proof = sign(raw, reply)
    assert status.verify(**proof) == dict(schema="autograde.dispatch-status.v1", dispatch_sha256=DISPATCH,
                                          request_sha256=sha256(raw).hexdigest(), state=state,
                                          issued_at="2026-01-01T12:00:00Z")
    fails("mismatch", status.verify, **(proof | dict(request_raw=status.request(DISPATCH))))
    fails("mismatch", status.verify, **(proof | dict(dispatch_sha256="a" * 64)))
    fails("mismatch", status.verify, **sign(raw, change(reply, dispatch_sha256="a" * 64)))


def test_signature_covers_exact_state_and_is_pinned(sign):
    raw = status.request(DISPATCH)
    reply = status.response(raw, "cancelled")
    proof = sign(raw, reply)
    fails("signature", status.verify, **sign(raw, reply, "unrelated-test"))
    for override in (dict(fingerprint="SHA256:" + "a" * 43), dict(signature=b""),
                     dict(public_key=b"bad"), dict(response_raw=change(reply, state="active"))):
        fails("signature", status.verify, **(proof | override))


def test_request_deadline_cannot_be_extended_by_fresh_response(sign, clock):
    raw = status.request(DISPATCH)
    clock(86400)
    proof = sign(raw, status.response(raw, "active"))
    assert status.verify(**proof)["state"] == "active"
    clock(86401)
    fails("expired", status.read_request, raw)
    fails("expired", status.response, raw, "active")
    fails("expired", status.verify, **proof)


def test_clock_tolerance_and_response_order(sign, clock):
    raw = status.request(DISPATCH)
    clock(-301)
    fails("clock", status.read_request, raw)
    clock(-300)
    reply = status.response(raw, "active")
    clock(0)
    assert status.verify(**sign(raw, reply))["state"] == "active"
    for stamp in ("2026-01-01T11:54:59Z", "2026-01-01T12:05:01Z"):
        fails("clock", status.verify, **sign(raw, change(reply, issued_at=stamp)))


def test_only_canonical_bounded_documents_and_declared_fields(sign):
    raw = status.request(DISPATCH)
    for digest in (None, "ABC", "A" * 64, "a" * 63, "a" * 64 + "\n"):
        fails("request", status.request, digest)
    for malformed in (raw[:-1], b" " + raw, b"[]" * 700, b"\xff", b"null", change(raw, nonce=[]),
                      change(raw, nonce=""), change(raw, schema="other"), change(raw, order_id="test"),
                      change(raw, requested_at="2026-02-30T12:00:00Z"), b'{"nonce":"a",' + raw[1:]):
        fails("request", status.read_request, malformed)
    fails("response", status.response, raw, "unknown")
    reply = status.response(raw, "active")
    for malformed in (reply.rstrip(), change(reply, state="unknown"), change(reply, recipient="test"),
                      change(reply, issued_at="2026-01-01T12:00:00+00:00")):
        fails("response", status.verify, **sign(raw, malformed))
