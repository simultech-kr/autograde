"""Exercise bounded private downloads on both response adapters without a live classroom."""
import asyncio
from io import BytesIO
import json
import re
from types import SimpleNamespace

import pytest

from autograde.platform_events import emit_attachment_interrupted
from autograde.platform_http import HTTPActivity, PlatformRequest
from autograde.platform_service import PlatformBinaryResponse
from test_platform_asgi import AUTH, check, exchange

CHUNK = 128 * 1024
DATA = bytes(range(256)) * 26781 + b"synthetic tail"
BEFORE_LAST = ((len(DATA) - 1) // CHUNK) * CHUNK
HEADERS = {"Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="private-name.zip"'}


def _exchange(send=None, body=DATA, **kwargs):
    calls = []

    def reply(token):
        calls.append(1)
        return PlatformBinaryResponse(200, body, HEADERS)

    messages, _ = exchange(b"/v1/me", headers=AUTH, facade=SimpleNamespace(get_me=reply), send=send, **kwargs)
    assert calls == [1]
    return messages


@pytest.mark.parametrize("size", [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, len(DATA)])
def test_one_exact_length_and_no_queued_full_zip(size, capsys):
    body = DATA[:size]
    events = _exchange(body=body)
    assert check(events, 200) == body
    headers = dict(events[0]["headers"])
    assert headers[b"content-length"] == str(len(body)).encode() and headers[b"cache-control"] == b"no-store"
    assert all(0 < len(e["body"]) <= CHUNK for e in events[1:] if body)
    assert len(events) == 1 + max(1, (size + CHUNK - 1) // CHUNK)
    assert not capsys.readouterr().err


@pytest.mark.parametrize("stage,completed,reason", [
    ("headers", 0, "disconnect"), ("body", 2 * CHUNK, "disconnect"),
    ("body", CHUNK, "io_error"), ("finish", BEFORE_LAST, "disconnect"), ("body", 0, "timeout"),
    ("finish", BEFORE_LAST, "timeout"), ("headers", 0, "timeout")])
def test_interrupt_logs_once_without_retry_or_fallback(stage, completed, reason, capsys, monkeypatch):
    written = 0
    stopped = False
    snapshots = []
    finish = HTTPActivity.finish

    def observe(activity, *args):
        finish(activity, *args)
        snapshots.append(activity.snapshot())

    monkeypatch.setattr(HTTPActivity, "finish", observe)

    async def send(event):
        nonlocal written, stopped
        assert not stopped
        current = "headers" if "status" in event else "body" if event["more_body"] else "finish"
        if current == stage and written == completed:
            stopped = True
            if reason == "timeout":
                await asyncio.sleep(5)
            if reason == "io_error":
                raise OSError("private error")
            raise ConnectionResetError("private detail")
        written += len(event.get("body", b""))

    messages = _exchange(send, request_timeout_seconds=.25 if reason == "timeout" else 5)
    assert stopped and written == completed
    snapshot, = snapshots
    assert snapshot["completed"] == 1 and snapshot["timeouts"] == 0
    assert snapshot["attachment_transfers"] == dict(completed=0, interrupted=1, timed_out=int(reason == "timeout"))
    assert [e["status"] for e in messages if "status" in e] == [200]
    token = dict(messages[0]["headers"])[b"x-request-id"].decode()
    assert re.fullmatch("[0-9a-f]{32}", token)
    assert json.loads(capsys.readouterr().err) == {
        "component": "http", "level": "warning", "event": "http_attachment_interrupted",
        "reason": reason, "stage": stage, "request_id": token, "expected_bytes": len(DATA),
        "written_bytes": completed}


def test_total_budget_limits_slow_writes_even_with_individual_progress(monkeypatch, capsys):
    chunks = []
    clock = SimpleNamespace(now=1.0)
    monkeypatch.setattr("autograde.platform_http.time", SimpleNamespace(monotonic=lambda: clock.now))

    def write(chunk):
        chunks.append(len(chunk))
        clock.now += .9
        return len(chunk)

    obj = PlatformRequest()
    obj.server = SimpleNamespace(request_timeout_seconds=1, http_activity=HTTPActivity(1, 1))
    obj.end_headers = lambda: None
    obj.wfile = SimpleNamespace(write=write)
    obj._send_attachment(DATA[:4 * CHUNK])
    assert chunks == [CHUNK] * 3 and obj.close_connection
    row = json.loads(capsys.readouterr().err)
    assert row["reason"] == "timeout" and row["written_bytes"] == 3 * CHUNK


def test_stops_at_a_short_write_instead_of_reporting_success(capsys):
    obj = PlatformRequest()
    obj.server = SimpleNamespace(request_timeout_seconds=2, http_activity=HTTPActivity(1, 1))
    obj.end_headers = lambda: None
    stream = BytesIO()
    obj.wfile = SimpleNamespace(write=lambda b: stream.write(b[:-1]))
    obj._send_attachment(DATA)
    assert len(stream.getvalue()) == CHUNK - 1 and obj.close_connection
    event = json.loads(capsys.readouterr().err)
    assert event["reason"] == "short_write" and event["written_bytes"] == 0


@pytest.mark.parametrize("bad", [None, {}, {"completed": True}, {"interrupted": -1},
                                  {"timed_out": 4}, {"completed": 2**63}, {"user": "private"}])
def test_optional_metrics_and_shareable_support_text(bad):
    from autograde.operations import _http_overview
    from autograde.operations_support import support_text

    activity = HTTPActivity(32, 32, student_portal=True)
    activity.attachment_result()
    activity.attachment_result("disconnect")
    activity.attachment_result("timeout")
    raw = activity.snapshot()
    assert raw["attachment_transfers"] == dict(completed=1, interrupted=2, timed_out=1)
    result = _http_overview(lambda: dict(web=raw, api=raw, transport="uvicorn-asgi"))
    assert "attachment_transfers" not in result["api"]
    assert "서버 쓰기 완료 1건 · 전송 중단 2건 (그중 시간 초과 1건)" in support_text({"http": result}, {})
    if bad:
        raw["attachment_transfers"].update(bad)
    else:
        raw["attachment_transfers"] = bad
    result = _http_overview(lambda: dict(web=raw, api=raw, transport="builtin-pilot"))
    assert result["web"]["limit"] == 32 and "attachment_transfers" not in result["web"]
    assert "웹 첨부파일" not in support_text({"http": {"web": raw}}, {})
    assert activity.snapshot()["attachment_transfers"]["interrupted"] == 2


@pytest.mark.parametrize("written,expected", [(-1, 1), (2, 1), (True, 1), (1, 26 << 20), (42, "private")])
def test_logs_exclude_untrusted_details(capsys, written, expected):
    emit_attachment_interrupted(request_id="private", stage="private", reason="private",
                                expected_bytes=expected, written_bytes=written)
    assert json.loads(capsys.readouterr().err) == {
        "component": "http", "level": "warning", "event": "http_attachment_interrupted"}
