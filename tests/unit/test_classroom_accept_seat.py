"""Seat CLI contract with in-memory HTTPS replies only, including the 8-route outage path."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.client import HTTPMessage
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import ssl
from types import SimpleNamespace

import pytest

from scripts.classroom_accept import seat


NOW = datetime(2026, 12, 31, 1, 0, 0, tzinfo=UTC)
STYLE, SCRIPT = "/app/_next/static/main.css", "/app/_next/static/main.js"
WEB, API = "https://web.example.edu", "https://api.example.edu:20000"


def encode(value):
    return (json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n").encode()


def digest(body):
    return sha256(body).hexdigest()


def room(**changes):
    assets = digest(encode({STYLE: digest(b"body{}"), SCRIPT: digest(b"main()")}))
    return dict(dict(schema="autograde.seat-request.v1", release="3405e7cc80d5", target="ubuntu-amd64",
                     edition="standard", web_url=WEB, api_url=API, ticket="a" * 32,
                     checked_at="2026-12-31T01:00:00Z", assets=dict(student=assets, instructor=assets)), **changes)


def response(body, mime="application/json", *, cookie=None, status=200):
    headers = HTTPMessage()
    headers["Content-Type"] = mime
    headers["Content-Length"] = str(len(body))
    if cookie:
        headers["Set-Cookie"] = cookie + "; Max-Age=600; Secure; HttpOnly"
        headers["Cache-Control"] = "private, no-store"
    return SimpleNamespace(status=status, headers=headers, read=BytesIO(body).read)


def entry(path):
    if path == "/instructor/login":
        fields = "".join(f'<input name="{n}">' for n in ("username", "password", "csrf", "factor"))
        return response(f'<form action="/instructor/login">{fields}</form>'.encode(), "text/html",
                        cookie="autograde_instructor_entry=secret; Path=/instructor/login; SameSite=Strict")
    if path == "/student/api/bootstrap":
        data = dict(authenticated=False, student=None, courses=[], csrf="secret", api_base_url=API)
        return response(encode({"ok": True, "result": data}),
                        cookie="autograde_member_entry=secret; Path=/student; SameSite=Lax")
    if path in ("/app", "/app/student"):
        role = "학생" if path.endswith("/student") else "교수자"
        return response((f'<title>{role} 포털 | Autograde</title><link rel="stylesheet" href="{STYLE}">'
                         f'<script src="{SCRIPT}"></script>').encode(), "text/html")
    if path == STYLE:
        return response(b"body{}", "text/css")
    if path == SCRIPT:
        return response(b"main()", "text/javascript")
    if path == "/readyz":
        return response(b'{"status":"ready"}')
    if path == "/v1/healthz":
        return response(b'{"status":"ok","service":"autograde-ide-api","contract_version":"1"}')
    assert path == "/app/healthz"
    return response(b'{"ok":true,"service":"autograde-instructor-web","contract_version":"1"}')


@pytest.fixture
def cli(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "실습 점검"
    root.mkdir()
    app = root / "Seat.pyz"
    app.touch()
    request = root / "room.json"
    request.write_bytes(encode(room()))
    call = SimpleNamespace(flags=SimpleNamespace(isolated=True, no_site=True, dont_write_bytecode=True),
                           version_info=(3, 12), platform="win32", root=root, request=request,
                           stdout=SimpleNamespace(buffer=BytesIO()), stderr=StringIO(),
                           argv=[str(app), "A", "--match", digest(request.read_bytes())],
                           calls=[], closed=[], faults={})
    monkeypatch.setattr(seat, "sys", call)
    monkeypatch.setattr(seat, "_now", lambda: NOW)
    if seat.os.name == "posix":
        monkeypatch.setattr(seat.os, "getuid", lambda: 1234)
        monkeypatch.setattr(seat.os, "geteuid", lambda: 1234)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:8888")
    monkeypatch.setattr(seat, "_context", lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))

    class HTTPS:
        def __init__(self, host, port, *, context, timeout):
            self.host, self.port = host, port
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
            assert timeout == 5

        def request(self, method, path, *, headers):
            assert method == "GET" and headers == {"Accept-Encoding": "identity"}
            self.path = path
            call.calls.append((self.host, self.port, self.path))

        def getresponse(self):
            fault = call.faults.get(self.path)
            if isinstance(fault, Exception):
                raise fault
            return fault or entry(self.path)

        def close(self):
            call.closed.append(self.path)

    monkeypatch.setattr(seat.http.client, "HTTPSConnection", HTTPS)
    monkeypatch.setattr(seat.http.client, "HTTPConnection", lambda *a, **kw: pytest.fail("Plain HTTP"))
    return call


@pytest.mark.parametrize(("os_id", "name", "label", "target"), [
    ("win32", "windows", "A", "ubuntu-amd64"), ("darwin", "macos", "B", "ubuntu-arm64"),
    ("linux", "linux", "B", "macos-arm64"),
])
def test_anonymous_seat_report_and_canonical_file(cli, os_id, name, label, target):
    cli.request.write_bytes(encode(room(target=target, edition="google")))
    cli.argv[-1] = digest(cli.request.read_bytes())
    cli.platform, cli.argv[1] = os_id, label
    assert seat.main() == 0
    body = cli.stdout.buffer.getvalue()
    result = json.loads(body)
    assert re.fullmatch("[0-9a-f]{32}", result["run"])
    assert body == encode(dict(schema="autograde.seat-result.v1", room=cli.argv[-1], seat=label,
                               checked_at="2026-12-31T01:00:00Z", os=name, run=result["run"], ok=True,
                               checks=dict.fromkeys(seat.LABELS, "ok"), production_approved=False))
    assert body == (cli.root / f"seat-{label}-{result['run']}.json").read_bytes()
    assert not any(token in body for token in (b"secret", b"example.edu", b"ticket", b"api_url"))
    assert len(cli.calls) == len(cli.closed) == 10
    assert set(cli.calls) == {("api.example.edu", 20000, "/readyz"), ("api.example.edu", 20000, "/v1/healthz"),
                              *(("web.example.edu", None, path) for path in ("/readyz", "/instructor/login",
                                  "/student/api/bootstrap", "/app/healthz", "/app", "/app/student", STYLE, SCRIPT))}


@pytest.mark.parametrize("changes", [
    {"web_url": API}, {"api_url": "http://api.example.edu"}, {"api_url": "https://a:b@web.example.edu"},
    {"web_url": WEB + "/app"}, {"api_url": WEB + ":18080"}, {"web_url": WEB + "?x"},
    {"ticket": "A" * 32}, {"checked_at": "2026-12-31T00:45:00Z"}, {"checked_at": "2026-12-31T01:01:01Z"},
    {"checked_at": "2026-02-31T01:00:00Z"}, {"assets": {"student": "0" * 64}},
    {"extra": False}, {"target": "windows"}, {"edition": "original"}, {"release": "unknown"},
])
def test_reject_unusable_request_before_https(cli, changes):
    cli.request.write_bytes(encode(room(**changes)))
    cli.argv[-1] = digest(cli.request.read_bytes())
    assert seat.main() == 2
    assert not cli.stdout.buffer.getvalue() and not cli.calls and not list(cli.root.glob("seat-*.json"))


@pytest.mark.parametrize("wrong", ["hash", "flag", "seat", "duplicate", "crlf", "oversized", "missing"])
def test_exact_arguments_and_input_bytes(cli, wrong):
    raw = cli.request.read_bytes()
    if wrong == "hash":
        cli.argv[-1] = "0" * 64
    elif wrong == "flag":
        cli.argv[2] = "--other"
    elif wrong == "seat":
        cli.argv[1] = "A/B"
    elif wrong == "missing":
        cli.request.unlink()
    else:
        changed = {"duplicate": b'{"edition":"standard",' + raw[1:], "crlf": raw.replace(b"\n", b"\r\n"),
                   "oversized": b" " * 8192 + raw}[wrong]
        cli.request.write_bytes(changed)
        cli.argv[-1] = digest(changed)
    assert seat.main() == 2
    assert not cli.calls and not cli.stdout.buffer.getvalue()


@pytest.mark.parametrize(("path", "fault", "field", "code"), [
    ("/v1/healthz", ConnectionError("secret"), "api_route", "connection"),
    ("/student/api/bootstrap", ssl.SSLError("secret"), "student_bootstrap", "tls"),
    ("/instructor/login", TimeoutError("secret"), "instructor_login", "timeout"),
    ("/app/healthz", response(b"secret", status=503), "next", "response"),
    ("/app", response(b"secret", status=302), "instructor_portal", "response"),
    ("/app/student", response(b"secret", status=403), "student_portal", "response"),
    (SCRIPT, response(b"stale()", "text/javascript"), "student_portal", "assets"),
    (STYLE, ssl.SSLError("secret"), "instructor_portal", "tls"),
    (STYLE, TimeoutError("secret"), "instructor_portal", "timeout"),
])
def test_only_bounded_failure_categories_reach_user(cli, path, fault, field, code):
    cli.faults[path] = fault
    assert seat.main() == 1
    row = json.loads(cli.stdout.buffer.getvalue())
    assert row["ok"] is False and row["checks"][field] == code and row["checks"]["api"] == "ok"
    assert "secret" not in cli.stderr.getvalue() and b"secret" not in cli.stdout.buffer.getvalue()


def test_no_certificate_bypass(cli):
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.check_hostname = False
    with pytest.raises(ValueError):
        seat.inspect(room(), tls_context=tls)
    assert not cli.calls


def test_result_file_is_never_overwritten(cli, monkeypatch):
    monkeypatch.setattr(seat.secrets, "token_hex", lambda n: "1" * (2*n))
    dest = cli.root / ("seat-A-" + "1" * 32 + ".json")
    dest.write_bytes(b"keep")
    assert seat.main() == 0
    assert dest.read_bytes() == b"keep"
    assert json.loads(cli.stdout.buffer.getvalue())["ok"] and "JSON" in cli.stderr.getvalue()


def test_report_expires_during_check(cli, monkeypatch):
    times = iter((NOW, NOW + timedelta(minutes=15)))
    monkeypatch.setattr(seat, "_now", lambda: next(times))
    assert seat.main() == 2
    assert cli.calls and not cli.stdout.buffer.getvalue() and not list(cli.root.glob("seat-*.json"))


def test_wall_clock_timeout_cannot_save_late_result(cli, monkeypatch):
    import threading
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def blocked(room_data):
        entered.set()
        release.wait(timeout=5)
        finished.set()
        return dict.fromkeys(seat.LABELS, "ok")

    monkeypatch.setattr(seat, "inspect", blocked)
    monkeypatch.setattr(seat, "DEADLINE", .2)
    try:
        assert seat.main() == 2 and entered.is_set()
    finally:
        release.set()
    assert finished.wait(timeout=2)
    assert not cli.stdout.buffer.getvalue() and not list(cli.root.glob("seat-*.json"))
