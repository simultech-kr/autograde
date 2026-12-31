"""Opt-in, local-only checks of the installed Nginx policy behind one shared IP.

No app, grader, image or system proxy is required. The three stub upstreams
echo the route and synthetic seat ID so a 200 from the wrong server fails.
"""
from contextlib import ExitStack
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import tempfile
import threading
import time

import pytest

from classroom_https import LOOPBACK, _certificate, _deploy, _stop


COURSE = "/student/api/course/py101"
TASK = "/v1/assignments/classroom.bicycle-1"


class _Backend(ThreadingHTTPServer):
    request_queue_size = 128


class _Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        app = self.server.app
        expected = "api" if self.path.startswith("/v1/") else "next" if self.path.startswith("/app/") else "web"
        self.send_response(200 if app == expected else 404)
        self.send_header("X-Upstream", app)
        self.send_header("X-Scheme", self.headers.get("X-Forwarded-Proto", ""))
        self.send_header("X-Seat", self.headers["X-Seat"])
        data = (self.command + " " + self.path).encode() + body
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET

    def log_message(self, *args):
        pass


def _bind(factory):
    # Never probe or bind the installation's three normal upstream ports,
    # even on hosts with a customized ephemeral port range.
    for _ in range(64):
        try:
            return factory((LOOPBACK, 49152 + secrets.randbelow(16384)))
        except OSError:
            continue
    raise RuntimeError("No available private high port")


def _reserve(address):
    sock = socket.socket()
    try:
        sock.bind(address)
        return sock
    except OSError:
        sock.close()
        raise


def _backend(stack, name):
    server = stack.enter_context(_bind(lambda address: _Backend(address, _Echo)))
    server.app = name
    thread = threading.Thread(target=server.serve_forever, args=(.05,))
    thread.start()
    stack.callback(thread.join)
    stack.callback(server.shutdown)
    return server.server_port


def _wait(child, port, tls):
    for _ in range(100):
        assert child.poll() is None, "Temporary Nginx failed to start"
        try:
            with socket.create_connection((LOOPBACK, port), timeout=2) as stream:
                with tls.wrap_socket(stream, server_hostname=LOOPBACK):
                    return
        except ConnectionRefusedError:
            time.sleep(.05)
    pytest.fail("Temporary Nginx did not start")


@pytest.fixture
def proxy(request):
    # A new master per test gives each check fresh shared-memory zones.
    # In particular, a 404 check must not race a preceding rate-limit test.
    if request.config.getoption("--classroom-nginx") != "native":
        pytest.skip("Use --classroom-nginx native for non-root shared lab proxy checks")
    if os.name != "posix" or os.geteuid() == 0:
        pytest.fail("Use an unprivileged POSIX account for native Nginx")
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="ag-lab-"))).resolve()
        tls = _certificate(folder)
        upstreams = [_backend(stack, name) for name in ("web", "api", "next")]
        with _bind(_reserve) as web, _bind(_reserve) as api:
            public = (web.getsockname()[1], api.getsockname()[1])
            # The image is a config placeholder only. _deploy renders and
            # validates the installation without starting any services.
            _deploy(folder, "fixture.invalid/lab@sha256:" + "f" * 64, upstreams, public,
                    native=True, http_server="builtin-pilot",
                    worker_count=request.config.getoption("--classroom-workers"))
            conf = folder / "config/nginx.conf"
            text = conf.read_text()
            both = text + (folder / "config/nginx-next.locations.conf").read_text()
            assert re.findall(r"(?m)^\s*listen\s+([^;]+);", both) == [f"{LOOPBACK}:{p} ssl" for p in public]
            assert set(re.findall(r"(?m)^\s*proxy_pass\s+([^;]+);", both)) == {
                f"http://{LOOPBACK}:{p}" for p in upstreams}
            # Expose the actual Nginx limiter decision, without changing
            # request rates, bursts, delays, connection caps or locations.
            conf.write_text(text.replace("limit_req_status 429;",
                                         "limit_req_status 429;\n    add_header X-Lab-Rate $limit_req_status always;"))
        child = subprocess.Popen(["nginx", "-p", str(folder) + "/", "-c", str(conf), "-g", "daemon off;"])
        stack.callback(_stop, child)
        for port in public:
            _wait(child, port, tls)

        def clients(surface, count=60):
            port = {"web": public[0], "api": public[1]}[surface]
            connections = []
            for _ in range(count):
                conn = http.client.HTTPSConnection(LOOPBACK, port, context=tls, timeout=20)
                stack.callback(conn.close)
                conn.connect()
                connections.append(conn)
            return connections

        yield clients


def _burst(clients, path, app, *, method="GET", expected=200, allow_limit=False):
    # Send the whole class before reading the first response. Preconnected
    # sockets keep TLS handshake latency out of the sign-in pacing test.
    bodies = []
    for seat, conn in enumerate(clients):
        body = f"seat={seat}".encode() if method == "POST" else b""
        bodies.append(body)
        conn.request(method, path, body=body, headers={"X-Seat": str(seat)})
    decisions = []
    for seat, conn in enumerate(clients):
        with conn.getresponse() as response:
            data = response.read()
            decision = response.getheader("X-Lab-Rate")
            decisions.append(decision)
            if response.status == 429 and allow_limit:
                assert decision == "REJECTED" and response.getheader("X-Upstream") is None
                continue
            assert response.status == expected, (path, response.status, decision)
            assert response.getheader("X-Upstream") == app and response.getheader("X-Scheme") == "https"
            assert response.getheader("X-Seat") == str(seat)
            assert data == f"{method} {path}".encode() + bodies[seat]
            assert decision in {"PASSED", "DELAYED"}
    return decisions


def _saturate(clients, path, app, method):
    for _ in range(8):
        if "REJECTED" in _burst(clients, path, app, method=method, allow_limit=True):
            return
    pytest.fail("Expected a proxy-generated 429 after exhausting the shared-IP burst")


def test_shared_ip_login_is_paced_and_course_traffic_is_independent(proxy):
    web = proxy("web")
    _burst(web, "/app/student", "next")
    _burst(web, "/student/api/bootstrap", "web")
    decisions = _burst(web, "/student/api/login", "web", method="POST")
    assert "PASSED" in decisions and "DELAYED" in decisions
    # Password resets still charge the general portal_web limit.
    _saturate(web, "/student/api/reset", "web", "POST")
    assert _burst(web, COURSE, "web") == ["PASSED"] * 60
    assert _burst(web, COURSE + "/claims", "web", method="POST") == ["PASSED"] * 60


def test_first_class_registration_and_activation_leave_login_available(proxy):
    web = proxy("web", 40)
    for route in ("/student/api/register", "/student/api/enroll",
                  "/courses/come2201/instructor/registrations/code",
                  "/student/api/activate", "/student/api/logout"):
        _burst(web, route, "web", method="POST")
    decisions = _burst(web, "/student/api/login", "web", method="POST")
    assert "PASSED" in decisions and "DELAYED" in decisions


def test_signup_cannot_exhaust_activation_and_both_are_limited(proxy):
    web = proxy("web")
    for action in ("register", "activate"):
        route = "/student/api/" + action
        _burst(web, route, "web", method="POST")
        _saturate(web, route, "web", "POST")
    assert _burst(web, COURSE, "web") == ["PASSED"] * 60
    decisions = _burst(web, "/student/api/login", "web", method="POST")
    assert "DELAYED" in decisions


def test_signup_and_activation_reject_reads_before_the_backend(proxy):
    conn, = proxy("web", 1)
    for action in ("register", "activate"):
        conn.request("GET", "/student/api/" + action, headers={"X-Seat": "0"})
        with conn.getresponse() as response:
            response.read()
            assert response.status == 403 and response.getheader("X-Upstream") is None


def test_catalog_and_starter_do_not_share_the_device_budget(proxy):
    api = proxy("api")
    _saturate(api, "/v1/device-authorizations", "api", "POST")
    for path in ("/v1/accepted-assignments", "/v1/accepted-assignments/catalog", TASK + "/starter"):
        assert _burst(api, path, "api") == ["PASSED"] * 60


def test_status_and_results_do_not_consume_the_upload_budget(proxy):
    api = proxy("api")
    _saturate(api, "/v1/device-authorizations", "api", "POST")
    # Polling follows a separate submission phase. Start with a fresh read
    # budget, then exhaust it before the class's resubmission wave.
    for suffix in ("", "/result"):
        assert _burst(api, "/v1/submissions/bsub_synthetic-01" + suffix, "api") == ["PASSED"] * 60
    _saturate(api, "/v1/submissions/bsub_synthetic-01/result", "api", "GET")
    assert _burst(api, TASK + "/submissions", "api", method="POST") == ["PASSED"] * 60
    _burst(api[:10], TASK + "/learning-checkpoints", "api", method="POST")


def test_wrong_surface_is_not_silently_rewritten(proxy):
    _burst(proxy("web", 1), "/v1/accepted-assignments", "web", expected=404)
    _burst(proxy("api", 1), COURSE, "api", expected=404)
