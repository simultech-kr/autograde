"""Student workstation diagnostics over verified loopback HTTPS."""
import base64
import hashlib
import http.server
import json
from pathlib import Path
import re
import runpy
import socket
import ssl
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
station = SimpleNamespace(**runpy.run_path(str(ROOT / "scripts/portal_station_http.py")))
certificate = runpy.run_path(str(ROOT / "tests/isolated/classroom_https.py"))["_certificate"]
ROUTE = (ROOT / "web/src/app/python-lab/frame/route.ts").read_text(encoding="utf-8")
BRIDGE = re.search(r"const bridge = String.raw\x60(.*?)\x60;", ROUTE, re.S)[1]
FRAME_BODY = re.search(r"new Response\(\x60(.*?)\x60,", ROUTE)[1].replace("\x24{bridge}", BRIDGE)
DIGEST = base64.b64encode(hashlib.sha256(BRIDGE.encode()).digest()).decode()
CSP = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; frame-ancestors 'self'; "
       f"sandbox allow-scripts; worker-src blob:; script-src 'sha256-{DIGEST}' 'wasm-unsafe-eval'")
ENTRY = "autograde_member_entry=privatecookie; Path=/student; Max-Age=600; HttpOnly; SameSite=Lax; Secure"
API = "https://api.example.test"
BOOT = "/student/api/bootstrap"
FRAME = "/app/python-lab/frame"
STUDENT = "/app/student"
JS = "/app/_next/static/chunks/app/student/page-a123.js"
CSS = "/app/_next/static/css/style-a123.css"
SHARED = "/app/_next/static/chunks/shared.js"
SHELL = ('<title>학생 포털 | Autograde</title>'
         f'<link rel="preload" as="script" href="{JS}"><link rel="stylesheet" href="{CSS}">'
         f'<script src="{SHARED}"></script><script src="{JS}"></script>')


def bootstrap(**changes):
    row = dict(student=None, authenticated=False, csrf="privatetoken", courses=[], api_base_url=API + ":443")
    return json.dumps({"ok": True, "result": {**row, **changes}})


@pytest.fixture
def seat(tmp_path, monkeypatch):
    trust = certificate(tmp_path)
    monkeypatch.setattr(station.probe, "_tls_context", lambda: trust)
    routes = {
        BOOT: [200, "application/json", bootstrap(), {"Cache-Control": "no-store", "Set-Cookie": ENTRY}],
        FRAME: [200, "text/html", FRAME_BODY, {"Content-Security-Policy": CSP, "Cache-Control": "private, no-store",
                                              "X-Frame-Options": "SAMEORIGIN"}],
        STUDENT: [200, "text/html; charset=utf-8", SHELL, {}],
        JS: [200, "application/javascript", '"practice-open /app/python-lab/frame practice-editor-renew-submit '
             'web-receipt-lookup";', {}],
        CSS: [200, "text/css", "body {}", {}],
        SHARED: [200, "text/javascript", '"use strict";', {}],
    }
    log = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            log.append((self.path, self.headers))
            status, media, body, headers = routes.get(self.path, [404, "text/html", "unknown", {}])
            self.send_response(status)
            self.send_header("Content-Type", media)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body.encode())

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(tmp_path / "leaf.pem", tmp_path / "leaf.key")
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        portal = f"https://127.0.0.1:{server.server_port}"
        try:
            yield SimpleNamespace(routes=routes, log=log, origin=portal, run=lambda: station.inspect(portal, API))
        finally:
            server.shutdown()
            thread.join(timeout=2)


def test_real_tls_anonymous_and_distinct_assets_only(seat, capsys):
    assert seat.run() == dict.fromkeys(station.CHECKS, "ok")
    assert sorted(path for path, _ in seat.log) == sorted(seat.routes)
    for _, headers in seat.log:
        assert not ({"Cookie", "Authorization", "Referer"} & set(headers))
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("route,index,value,key,expected", [
    (BOOT, 2, bootstrap(student="personal"), "student_bootstrap", "invalid_response"),
    (BOOT, 2, bootstrap(api_base_url=API + ":8443"), "student_bootstrap", "api_mismatch"),
    (BOOT, 2, bootstrap(api_base_url=None), "student_bootstrap", "api_mismatch"),
    (BOOT, 2, '{"ok": true, "ok": false}', "student_bootstrap", "invalid_response"),
    (BOOT, 3, {"Set-Cookie": ENTRY}, "student_bootstrap", "cookie_policy"),
    (BOOT, 3, {"Set-Cookie": ENTRY.removesuffix("; Secure"), "Cache-Control": "no-store"},
     "student_bootstrap", "cookie_policy"),
    (FRAME, 2, FRAME_BODY + "<script></script>", "python_frame", "frame_digest"),
    (STUDENT, 2, SHELL.replace("학생 포털", "unknown"), "student_shell", "invalid_response"),
    (STUDENT, 2, SHELL.replace(f'<link rel="stylesheet" href="{CSS}">', ""), "student_css", "missing_asset"),
    (STUDENT, 2, SHELL.replace(f'<script src="{JS}"></script>', ""), "student_js", "stale_bundle"),
    (CSS, 0, 404, "student_css", "not_found"),
    (JS, 2, '"outdated";', "student_js", "stale_bundle"),
    (JS, 1, "text/html", "student_js", "invalid_response"),
    (JS, 2, " <html>login</html>", "student_js", "invalid_response"),
    (SHARED, 0, 503, "student_js", "service_unavailable"),
    (JS, 3, {"Content-Length": "2097153"}, "student_js", "invalid_response"),
    (JS, 3, {"Content-Length": "2048"}, "student_js", "invalid_response"),
    (FRAME, 2, "x" * 65537, "python_frame", "invalid_response"),
], ids=lambda value: "text" if isinstance(value, str) and len(value) > 160 else None)
def test_distinct_diagnostic_codes(seat, route, index, value, key, expected):
    seat.routes[route][index] = value
    result = seat.run()
    assert result[key] == expected
    assert result.keys() == set(station.CHECKS)
    assert set(result.values()) <= station.CODES


@pytest.mark.parametrize("field,value", [
    ("Content-Security-Policy", CSP.replace("connect-src 'none'", "connect-src *")),
    ("Content-Security-Policy", CSP + "; sandbox allow-scripts allow-same-origin"),
    ("Content-Security-Policy", CSP.replace(DIGEST, "changed")),
    ("X-Frame-Options", "DENY"),
    ("Set-Cookie", "secret=true"),
    ("Cache-Control", "public"),
])
def test_frame_rejects_policy_drift(seat, field, value):
    seat.routes[FRAME][3][field] = value
    assert seat.run()["python_frame"] == "frame_policy"


@pytest.mark.parametrize("src", ["//example.org/x.js", "/app/_next/static/../x.js", JS + "?key=private"])
def test_unsafe_asset_stops_all_asset_downloads(seat, src):
    seat.routes[STUDENT][2] = SHELL.replace(SHARED, src)
    result = seat.run()
    assert result["student_shell"] == "unsafe_asset"
    assert result["student_css"] == result["student_js"] == "not_checked"
    assert {path for path, _ in seat.log} == {BOOT, FRAME, STUDENT}


def test_never_follows_redirect_or_falls_back_to_plain_http(seat, monkeypatch):
    seat.routes[BOOT] = [302, "text/html", "privatebody", {"Location": "/private"}]
    assert seat.run()["student_bootstrap"] == "redirect"
    assert not any(path == "/private" for path, _ in seat.log)
    monkeypatch.setattr(station.probe, "_tls_context", ssl.create_default_context)
    assert seat.run()["student_shell"] == "tls_error"
    for url in ["http://127.0.0.1", "https://private@example.org", "https://169.254.1.1"]:
        assert set(station.inspect(url, API).values()) == {"invalid_target"}


def test_bound_even_slow_dns(monkeypatch):
    stop = threading.Event()

    def slow(*args, **kwargs):
        stop.wait(3)
        raise socket.gaierror("private")

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    monkeypatch.setitem(station.inspect.__globals__, "_DEADLINE", .05)
    started = time.monotonic()
    try:
        result = station.inspect("https://seat.example.test", API)
        assert time.monotonic() - started < 1
        assert result["student_shell"] == result["python_frame"] == result["student_bootstrap"] == "timeout"
    finally:
        stop.set()
