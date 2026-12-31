"""The help desk can triage one receipt without printing student data or the raw log."""
from contextlib import closing
import http.client
from io import BytesIO
import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from autograde import platform_http
from autograde.platform_service import PlatformBinaryResponse
from scripts.maintenance import attachment_log as audit

ID = "a1" * 16
OTHER = "2b" * 16


def _line(**change):
    data = dict(event=audit.EVENT, component="http", level="warning", request_id=ID,
                stage="body", reason="disconnect", expected_bytes=1048576, written_bytes=131072)
    data.update(change)
    return json.dumps(data).encode() + b"\n"


def test_summary_and_exact_request():
    stream = _line() + _line() + _line(request_id=OTHER, reason="timeout")
    result = audit.summarize(BytesIO(stream))
    assert result["matches"] == 3 and len(result["groups"]) == 2
    assert "written_bytes" not in result
    repeated = audit.summarize(BytesIO(stream), ID)
    assert repeated["matches"] == 2 and "written_bytes" not in repeated
    assert "중복" in audit.explain(repeated)
    one = audit.summarize(BytesIO(stream), OTHER)
    assert one["written_bytes"] == 131072 and one["expected_bytes"] == 1048576
    output = audit.explain(one) + json.dumps(one)
    assert "시간 초과" in output and ID not in output and OTHER not in output


@pytest.mark.parametrize("bad", [
    {"request_id": "a"}, {"component": "teacher"}, {"event": "http_attachment_interrupted_old"},
    {"expected_bytes": True}, {"written_bytes": 1048577}, {"stage": "headers"}, {"stage": "finish"},
    {"expected_bytes": 50 << 20}, {"student": "private"}, {"reason": "private"}, {"reason": ["timeout"]},
    {"stage": {}}, {"level": "unexpected"}, {"written_bytes": -1}])
def test_never_print_bad_or_partial_records(bad):
    raw = (b"private\xff\n" + b"private" * 9000 + _line() + _line(**bad) +
           _line().replace(b"{", b'{"component":"private",') + b'private\n')
    result = audit.summarize(BytesIO(raw))
    assert result["matches"] == 0
    assert "수신 완료" in audit.explain(result) and "private" not in audit.explain(result)


@pytest.mark.parametrize("value", ["", ID.upper(), ID + "\n", OTHER + "9", 1])
def test_invalid_filter_never_widens_search(value):
    with pytest.raises(ValueError):
        audit.summarize(BytesIO(_line()), value)


def test_cli(monkeypatch, capsys):
    def invoke(line, args):
        monkeypatch.setattr(audit.sys, "stdin", SimpleNamespace(buffer=BytesIO(line)))
        return audit.main(args)
    assert invoke(_line(), ["--request-id", "private"]) == 2
    assert "private" not in capsys.readouterr().err
    assert invoke(_line(), ["--request-id", OTHER]) == 1
    assert OTHER not in capsys.readouterr().out
    assert invoke(_line(), ["--request-id", ID, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == audit.summarize(BytesIO(_line()), ID)


@pytest.mark.parametrize("mode", ["builtin", "asgi"])
def test_closed_download_is_correlated_and_the_next_download_completes(mode, capsys):
    """Only the local client closes early. No fabricated send callback or event."""
    factory = platform_http.create_server
    if mode == "asgi":
        pytest.importorskip("uvicorn", minversion="0.54.0")
        from autograde.asgi_server import create_asgi_server
        factory = create_asgi_server
    body = b"PK\x03\x04" + b"x" * (8 << 20)
    headers = {"Content-Type": "application/zip", "Content-Disposition": 'attachment; filename="private.zip"'}
    facade = SimpleNamespace(get_me=lambda _: PlatformBinaryResponse(200, body, headers))
    server = factory(("127.0.0.1", 0), facade, public_base_url="https://course.example.test")
    server.socket.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 64 * 1024)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if mode == "asgi":
            assert server.wait_started()
        for complete in (False, True):
            with closing(http.client.HTTPConnection(*server.server_address, timeout=8)) as client:
                client.connect()
                if not complete:
                    client.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 32 * 1024)
                client.request("GET", "/v1/me", headers={"Authorization": "Bearer synthetic-token-only"})
                with client.getresponse() as response:
                    assert response.status == 200 and response.getheader("Content-Length") == str(len(body))
                    if complete:
                        assert response.read() == body
                    else:
                        token = response.getheader("X-Request-ID")
                        assert response.read(16 * 1024) == body[:16 * 1024]
        stop = time.monotonic() + 5
        while server.http_activity.snapshot()["completed"] < 2 and time.monotonic() < stop:
            time.sleep(.01)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(4)
    assert not thread.is_alive()
    assert server.http_activity.snapshot()["attachment_transfers"] == dict(interrupted=1, completed=1, timed_out=0)
    log = capsys.readouterr().err
    assert "private" not in log and "synthetic-token" not in log and token
    result = audit.summarize(BytesIO(log.encode()), token)
    assert result["matches"] == 1 and result["expected_bytes"] == len(body)
    assert result["written_bytes"] < len(body)
