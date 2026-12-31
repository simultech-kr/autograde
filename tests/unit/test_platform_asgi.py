"""Route policy and bounded ASGI I/O without sockets or optional dependencies."""
import asyncio
import hashlib
import json
from types import SimpleNamespace

import pytest

from autograde.platform_asgi import PlatformASGI
from autograde.platform_http import HTTPFileResult, HTTPResult, configure_http_application

ORIGIN = "https://course.example.test"
TOKEN = b"Bearer synthetic-token-only"
AUTH = [(b"authorization", TOKEN)]
POST = b"/v1/device-authorizations"
JSON = [(b"content-type", b"application/json")]
ARCHIVE = [(b"content-type", b"application/gzip"), (b"idempotency-key", b"synthetic-attempt-01234567"), *AUTH]
SUBMIT = b"/v1/assignments/lab/submissions"


def exchange(path=b"/healthz", *, method="GET", headers=(), query=b"", parts=(),
             facade=None, receive=None, send=None, **limits):
    output, reads = [], []
    server = SimpleNamespace(_closing=False)
    configure_http_application(server, facade or object(), public_base_url=ORIGIN, **limits)

    async def collect(message):
        output.append(message)
        if send is not None:
            await send(message)

    async def incoming():
        index = len(reads)
        reads.append(index)
        if receive is not None:
            return await receive()
        if index >= len(parts):
            return {"type": "http.disconnect"}
        return {"type": "http.request", "body": parts[index], "more_body": index + 1 < len(parts)}

    scope = {"type": "http", "method": method, "raw_path": path,
             "query_string": query, "headers": headers, "client": ("127.0.0.1", 12345)}
    asyncio.run(PlatformASGI(server)(scope, incoming, collect))
    return output, reads


def check(events, status):
    start, *body = events
    assert start["type"] == "http.response.start" and start["status"] == status
    assert all(e["type"] == "http.response.body" for e in body)
    assert all(e["more_body"] for e in body[:-1]) and not body[-1]["more_body"]
    headers = dict(start["headers"])
    assert headers[b"cache-control"] == b"no-store" and len(headers[b"x-request-id"]) == 32
    assert b"connection" not in headers and b"transfer-encoding" not in headers
    return b"".join(e["body"] for e in body)


def test_ide_route_identifies_only_the_ide_listener_with_no_credentials():
    response, reads = exchange(b"/v1/healthz")
    assert json.loads(check(response, 200)) == {
        "status": "ok", "service": "autograde-ide-api", "contract_version": "1"}
    assert not reads and b"set-cookie" not in dict(response[0]["headers"])
    portal = SimpleNamespace(portal_request=lambda *a: pytest.fail("not a portal route"))
    check(exchange(b"/v1/healthz", facade=portal)[0], 404)


MAINTENANCE = b"/student/api/v1/maintenance"


@pytest.mark.parametrize("setting,expected", [("23:59", "23:59"), ("/home/operator/private", None), ("", None)])
def test_maintenance_is_public_cookie_free_and_uses_the_live_clock(monkeypatch, setting, expected):
    from autograde import platform_portal

    monkeypatch.setenv("AUTOGRADE_MAINTENANCE_UTC", setting)
    site = platform_portal.CoursePortal({}, b"", ORIGIN, "https://api.example.test")
    now = 1788825599
    monkeypatch.setattr(platform_portal, "time", SimpleNamespace(time=lambda: now + .8))
    for headers in ([], [(b"origin", ORIGIN.encode()), (b"sec-fetch-site", b"same-origin"),
                        (b"cookie", b"member=old"), *AUTH]):
        events, reads = exchange(MAINTENANCE, facade=site, headers=headers)
        data = json.loads(check(events, 200))
        assert data == {"server_now": now, "daily_utc": expected}
        assert type(data["server_now"]) is int
        reply = dict(events[0]["headers"])
        assert reply[b"content-type"] == b"application/json; charset=utf-8"
        assert reply[b"cross-origin-resource-policy"] == b"same-origin"
        assert b"set-cookie" not in reply and b"access-control-allow-origin" not in reply
        assert not reads and not site.sessions
        now += 1


def test_maintenance_is_get_only_same_origin_and_portal_only(monkeypatch):
    from autograde.platform_portal import CoursePortal

    monkeypatch.setenv("AUTOGRADE_MAINTENANCE_UTC", "21:49")
    site = CoursePortal({}, b"", ORIGIN, "https://api.example.test")
    check(exchange(MAINTENANCE)[0], 404)
    for options, status in [
        ({"method": "POST"}, 405), ({"method": "DELETE"}, 405),
        ({"query": b"daily_utc=18:00"}, 400),
        ({"headers": [(b"content-length", b"3")], "parts": [b"abc"]}, 400),
        ({"headers": [(b"origin", b"https://unrelated.example")]}, 403),
        ({"headers": [(b"origin", b"null")]}, 403),
        ({"headers": [(b"sec-fetch-site", b"cross-site")]}, 403),
        ({"headers": [(b"sec-fetch-site", b"same-site")]}, 403),
    ]:
        events, reads = exchange(MAINTENANCE, facade=site, **options)
        assert b"21:49" not in check(events, status)
        assert not reads
        if status == 405:
            assert dict(events[0]["headers"])[b"allow"] == b"GET"


@pytest.mark.parametrize("path,query,status", [
    (None, b"", 400), (b"/healthz%2F", b"", 400), (b"/a%5cb", b"", 400),
    (b"//other.invalid", b"", 400), (b"https://other.invalid", b"", 400),
    (b"/healthz\n", b"", 400), (b"/bad%ff", b"", 400), (b"/a?", b"", 400),
    (b"/healthz", b"a=1&a=2", 400), (b"/healthz", b"q=%GG", 400),
    (b"/healthz", b"x=" + b"a" * 4096, 414), (b"/missing", b"", 404),
])
def test_raw_target_cannot_be_reinterpreted(path, query, status):
    events, reads = exchange(path, query=query)
    assert json.loads(check(events, status))["error"]["code"]
    assert not reads


@pytest.mark.parametrize("headers,status", [
    ([(b"expect", b"100-continue")], 417),
    ([(b"content-length", b"2")] * 2, 400),
    ([(b"cookie", b"first=1"), (b"Cookie", b"other=2")], 400),
    ([(b"origin", b"a"), (b"Origin", b"b")], 400),
    ([(b"\tkey", b"test")], 400), ([(b"abc", b"abc\r\ndef")], 400),
    ([(b"transfer-encoding", b"chunked")], 400),
    ([(b"abc", b"abc")] * 101, 431), ([(b"x", b"x" * 32768)], 431),
    ([(b"content-length", b"999999")], 413),
    ([], 411),
])
def test_limits_reject_before_reading_any_payload(headers, status):
    events, reads = exchange(POST, method="POST", headers=JSON + headers)
    check(events, status)
    assert not reads


@pytest.mark.parametrize("chunks,code", [
    ([b'{"n"', b":", b'1}', b''], 201),
    ([b'{"n":1}'], 201),
    ([b'{"n":'], 400),
    ([b'{"n":1}', b'!'], 400),
    ([b'{"n":1}  '], 400),
])
def test_exact_request_framing_status_and_repeated_cookies(chunks, code):
    accepted = []
    def authorize(data, origin):
        accepted.append((data, origin))
        return HTTPResult(201, {"ok": True}, {"Set-Cookie": ("a=1; Secure", "b=2; Secure")})

    events, reads = exchange(POST, method="POST", parts=chunks, headers=JSON + [(b"content-length", b"7")],
                             facade=SimpleNamespace(create_device_authorization=authorize))
    check(events, code)
    assert len(reads) == len(chunks)
    if code == 201:
        assert accepted == [({"n": 1}, ORIGIN)]
        assert [v for k, v in events[0]["headers"] if k == b"set-cookie"] == [b"a=1; Secure", b"b=2; Secure"]
    else:
        assert not accepted


def test_file_transfer_backpressure_and_spooled_upload_crossing_chunk_boundaries(tmp_path):
    raw = bytes(range(256)) * 8201
    file = tmp_path / "starter"
    file.write_bytes(raw)
    receipts = []

    def receive(token, key, assignment, stream, length):
        assert token == TOKEN.split()[1].decode() and assignment == "lab" and key == ARCHIVE[1][1].decode()
        assert length == len(raw) and stream.read() == raw
        receipts.append(stream)
        return {"state": "accepted"}

    facade = SimpleNamespace(submit_bundle=receive,
                             get_bundle_starter=lambda *_: HTTPFileResult(200, file, "application/gzip"))
    headers = [*ARCHIVE, (b"content-length", str(len(raw)).encode())]
    events, reads = exchange(SUBMIT, method="POST", headers=headers, facade=facade,
                             parts=[raw[:17], raw[17:1_300_000], raw[1_300_000:], b""])
    assert json.loads(check(events, 202)) == {"state": "accepted"}
    assert len(reads) == 4 and len(receipts) == 1 and receipts[0].closed
    events, reads = exchange(SUBMIT, method="POST", headers=headers, max_bundle_request_bytes=len(raw) - 1,
                             facade=facade)
    check(events, 413)
    assert not reads and len(receipts) == 1
    events, _ = exchange(b"/v1/assignments/lab/starter", headers=AUTH, facade=facade)
    assert hashlib.sha256(check(events, 200)).digest() == hashlib.sha256(raw).digest()
    assert max(len(e["body"]) for e in events[1:]) <= 1024 * 1024


def test_disconnect_does_not_commit_or_send_a_reply():
    accepted = []
    facade = SimpleNamespace(create_device_authorization=lambda *_: accepted.append(True))
    events, reads = exchange(POST, method="POST", headers=JSON + [(b"content-length", b"2")], facade=facade)
    assert reads == [0] and not accepted and not events


def test_no_second_response_or_replay_when_client_leaves_after_commit():
    accepted = []
    async def fail_write(event):
        if event["type"] == "http.response.body":
            raise BrokenPipeError

    def commit(*args):
        accepted.append(True)
        return {"ok": True}

    events, _ = exchange(POST, method="POST", headers=JSON + [(b"content-length", b"2")], parts=[b"{}"],
                         facade=SimpleNamespace(create_device_authorization=commit), send=fail_write)
    assert accepted == [True] and len(events) == 2 and events[0]["status"] == 201


def test_stalled_reader_cancelled_without_calling_service():
    cancelled = []
    async def wait():
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)
    events, reads = exchange(POST, method="POST", headers=JSON + [(b"content-length", b"2")],
                             receive=wait, request_timeout_seconds=0.1)
    assert json.loads(check(events, 408))["error"]["code"] == "request_timeout"
    assert reads == [0] and cancelled == [True]


def test_steady_bundle_upload_may_outlast_one_idle_window():
    pieces = [b"a" * (128 * 1024)] * 4
    length = sum(map(len, pieces))

    async def next_piece():
        await asyncio.sleep(.075)
        return {"type": "http.request", "body": pieces.pop(), "more_body": bool(pieces)}

    def accept(token, key, assignment, stream, size):
        assert length == size and stream.read() == b"a" * length
        return {"accepted": True}

    events, reads = exchange(SUBMIT, method="POST", receive=next_piece,
                             headers=ARCHIVE + [(b"content-length", str(length).encode())],
                             facade=SimpleNamespace(submit_bundle=accept), request_timeout_seconds=.2)
    assert len(reads) == 4 and json.loads(check(events, 202))["accepted"]


def test_trickling_short_body_hits_total_deadline_even_when_chunks_keep_arriving():
    async def trickle():
        await asyncio.sleep(.035)
        return {"type": "http.request", "body": b" ", "more_body": True}

    events, reads = exchange(POST, method="POST", headers=JSON + [(b"content-length", b"30")],
                             receive=trickle, request_timeout_seconds=.17)
    assert json.loads(check(events, 408))["error"]["code"] == "request_timeout"
    assert len(reads) < 30
