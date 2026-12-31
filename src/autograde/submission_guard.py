"""Wire format shared by the guarded IDE submission and a credential-free route check.

The marker is deliberately outside the legacy key alphabet. The digest binds a
confirmation to its baseline across proxies. It is not an authentication token.
The stored request and a later receipt lookup still use the original key.
"""
from __future__ import annotations

from hashlib import sha256
import re
import secrets


GUARD_PATH = "/v1/assignments/AutogradeReadiness/submissions"
BASELINE_HEADER = "Autograde-Expected-Latest"
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,127}\Z")
_BASELINE = re.compile(r"none|bsub_[A-Za-z0-9_-]{1,123}")
_WIRE = re.compile(r"ag1~([A-Za-z0-9][A-Za-z0-9._:-]{7,127})~([0-9a-f]{64})")


def _digest(text: str) -> str:
    return sha256(text.encode("ascii")).hexdigest()


def parse_submission(headers, *, probe=False) -> tuple[str, str | None]:
    """Reject a broken guard before reading the archive or entering admission."""
    keys = headers.get_all("Idempotency-Key") or []
    if len(keys) != 1:
        raise ValueError("invalid_idempotency_key")
    protected = _WIRE.fullmatch(keys[0])
    if not protected and (probe or not KEY.fullmatch(keys[0])):
        raise ValueError("invalid_idempotency_key")
    values = headers.get_all(BASELINE_HEADER)
    if values is None and not protected:
        return keys[0], None
    if not values or len(values) != 1 or not _BASELINE.fullmatch(values[0]):
        raise ValueError("invalid_expected_latest")
    if protected and protected[2] != _digest(values[0]):
        raise ValueError("invalid_expected_latest")
    return (protected[1] if protected else keys[0]), values[0]


def _challenge(key: str, baseline: str) -> str:
    return _digest("submission-check-v1:" + key + "~" + baseline)


def probe_headers(*, initial=False) -> tuple[dict[str, str], str]:
    """Fresh synthetic values only. Never send credentials, student IDs or files."""
    key = secrets.token_hex(16)
    baseline = "none" if initial else "bsub_" + secrets.token_hex(12)
    return {
        "Content-Type": "application/gzip",
        "Idempotency-Key": f"ag1~{key}~{_digest(baseline)}",
        BASELINE_HEADER: baseline,
    }, _challenge(key, baseline)


def probe_result(key: str, baseline: str | None) -> dict[str, str]:
    if (not re.fullmatch("[a-f0-9]{32}", key)
            or not re.fullmatch("none|bsub_[a-f0-9]{24}", baseline or "")):
        raise ValueError("invalid_expected_latest")
    return {"submission_guard": "ag1", "challenge": _challenge(key, baseline)}
