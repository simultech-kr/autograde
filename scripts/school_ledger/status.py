"""Offline school challenge and signed dispatch snapshot, not live revocation."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
import secrets

if __package__:
    from scripts.delivery_signature import verify as trust
else:
    import verifier as trust

NAMESPACE = "autograde-dispatch-status-v1@simultech-kr"
_REQUEST = "autograde.dispatch-status-request.v1"
_RESPONSE = "autograde.dispatch-status.v1"
_STATES = ("active", "cancelled", "replaced")
_WINDOW = timedelta(hours=24)
_SKEW = timedelta(minutes=5)
ADVICE = {
    "status_request": "학교에서 이번 발급 명세로 새 상태 확인 요청을 만들고 원본을 보관하세요.",
    "status_expired": "학교의 확인 요청 후 24시간이 지났습니다. 새 요청을 만들어 다시 확인하세요.",
    "status_clock": "요청과 응답의 시각이 맞지 않습니다. 학교와 공급사의 시계를 확인하세요.",
    "status_response": "유효한 상태 응답이 필요합니다. 공급사에 서명된 응답을 다시 요청하세요.",
    "status_mismatch": "발급 명세나 확인 요청이 다릅니다. 학교가 보관한 요청 원본과 이번 명세를 확인하세요.",
    "status_signature": "상태 응답의 서명과 별도 경로로 확인한 공급사 공개 키 지문을 확인하세요.",
}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _timestamp(value):
    return value.isoformat().replace("+00:00", "Z")


def _parse(value, error):
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    raise ValueError(ADVICE[error])


def _encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def _decode(raw, schema, fields, error):
    if isinstance(raw, bytes) and 0 < len(raw) <= 1024:
        try:
            data = json.loads(raw.decode("ascii"))
            if (isinstance(data, dict) and data.keys() == fields | {"schema", "dispatch_sha256"}
                    and all(isinstance(v, str) for v in data.values()) and data["schema"] == schema
                    and _digest(data["dispatch_sha256"]) and _encode(data) == raw):
                return data
        except (ValueError, RecursionError):
            pass
    raise ValueError(ADVICE[error])


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def request(dispatch_sha256: str) -> bytes:
    """Keep these bytes locally. Forward only a copy to the publisher."""
    if not _digest(dispatch_sha256):
        raise ValueError(ADVICE["status_request"])
    return _encode(dict(schema=_REQUEST, dispatch_sha256=dispatch_sha256,
                        requested_at=_timestamp(_now()), nonce=secrets.token_hex(32)))


def _read(raw, now):
    data = _decode(raw, _REQUEST, {"requested_at", "nonce"}, "status_request")
    if not _digest(data["nonce"]):
        raise ValueError(ADVICE["status_request"])
    requested = _parse(data["requested_at"], "status_request")
    if now - requested > _WINDOW:
        raise ValueError(ADVICE["status_expired"])
    if requested - now > _SKEW:
        raise ValueError(ADVICE["status_clock"])
    return data, requested


def read_request(raw: bytes) -> dict:
    return _read(raw, _now())[0]


def response(raw: bytes, state: str) -> bytes:
    """Prepare exact bytes for the publisher's separate signing step."""
    now = _now()
    data, _ = _read(raw, now)
    if state not in _STATES:
        raise ValueError(ADVICE["status_response"])
    return _encode(dict(schema=_RESPONSE, dispatch_sha256=data["dispatch_sha256"], state=state,
                        request_sha256=sha256(raw).hexdigest(), issued_at=_timestamp(now)))


def verify(*, request_raw: bytes, response_raw: bytes, signature: bytes,
           public_key: bytes, fingerprint: str, dispatch_sha256: str) -> dict:
    """Return the state at issued_at, including authenticated negative states."""
    query, requested = _read(request_raw, _now())
    if query["dispatch_sha256"] != dispatch_sha256:
        raise ValueError(ADVICE["status_mismatch"])
    data = _decode(response_raw, _RESPONSE, {"issued_at", "request_sha256", "state"}, "status_response")
    if data["state"] not in _STATES:
        raise ValueError(ADVICE["status_response"])
    if data["dispatch_sha256"] != dispatch_sha256 or data["request_sha256"] != sha256(request_raw).hexdigest():
        raise ValueError(ADVICE["status_mismatch"])
    issued = _parse(data["issued_at"], "status_response")
    if not all(isinstance(raw, bytes) and 0 < len(raw) <= 4096 for raw in (signature, public_key)):
        raise ValueError(ADVICE["status_signature"])
    try:
        key = trust._public_key(public_key, fingerprint)
        signed = trust._signature(signature, key, NAMESPACE)
        trust._authenticate(response_raw, signed, key, NAMESPACE)
    except (ValueError, OSError):
        raise ValueError(ADVICE["status_signature"]) from None
    now = _now()
    if now - requested > _WINDOW:
        raise ValueError(ADVICE["status_expired"])
    if not -_SKEW <= issued - requested <= _WINDOW or issued - now > _SKEW or requested - now > _SKEW:
        raise ValueError(ADVICE["status_clock"])
    return data
