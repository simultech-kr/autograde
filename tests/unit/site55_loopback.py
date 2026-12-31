"""Local HTTPS fixtures and stateless release-binary exercises. No public network needed."""
from contextlib import contextmanager
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import platform
import ssl
import subprocess
import sys
import threading

CSS = "/app/_next/static/css/main.css"
FACULTY = "/app/_next/static/chunks/app/page-123abc.js"
STUDENT = "/app/_next/static/chunks/app/student/page-abc123.js"


@contextmanager
def _listener(tls, port=0):
    routes, requests = {}, []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            requests.append((self.path, self.headers))
            status, kind, body, extra = routes.get(self.path, (404, "text/plain", "unexpected", {}))
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for key, value in extra.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        try:
            address = "https://127.0.0.1"
            if server.server_port != 443:
                address += f":{server.server_port}"
            yield address, routes, requests
        finally:
            server.shutdown()
            thread.join(2)


def _populate(web, service, api):
    def data(payload):
        return 200, "application/json", json.dumps(payload), {}

    def page(title, script):
        return (200, "text/html", f'<title>{title} 포털 | Autograde</title>'
                f'<a class="skip-link" href="#main">본문</a><link rel="stylesheet" href="{CSS}">'
                f'<script src="{script}"></script>', {})

    def entry(role, path, policy):
        cookie = f"autograde_{role}_entry=PRIVATE; Path={path}; HttpOnly; Secure; Max-Age=600; SameSite={policy}"
        return {"Set-Cookie": cookie, "Cache-Control": "no-store"}

    web["/app/healthz"] = data(dict(ok=True, service="autograde-instructor-web", contract_version="1"))
    web["/readyz"] = service["/readyz"] = data(dict(status="ready", extra="PRIVATE"))
    service["/v1/healthz"] = data(dict(status="ok", service="autograde-ide-api", contract_version="1"))
    web["/app"], web["/app/student"] = page("교수자", FACULTY), page("학생", STUDENT)
    web["/instructor/login"] = (
        200, "text/html", '<form action="/instructor/login"><input name="csrf">'
        '<input name="username"><input name="password"><input name="factor"></form>',
        entry("instructor", "/instructor/login", "Strict"))
    row = dict(authenticated=False, student=None, csrf="PRIVATE", courses=[], api_base_url=api)
    web["/student/api/bootstrap"] = (
        200, "application/json", json.dumps(dict(ok=True, result=row)), entry("member", "/student", "Lax"))
    web[CSS] = 200, "text/css", "body {}", {}
    web[FACULTY] = 200, "application/javascript", "/* auth-entry */", {}
    web[STUDENT] = 200, "application/javascript", "/* practice-open web-receipt-lookup courseTabs */", {}


def _numbered(folder, run, flags, web, service, api, pages, health, expected):
    """Probe three simulated seats and retest each broken seat independently."""
    flags = [*flags, "--room-size", "3"]
    snapshots = {}

    def check(seat, fault=None, *, prompt=False):
        before = len(pages), len(health)
        result = (run(*flags, "--ask-seat", answer=b"01\n") if prompt else
                  run(*flags, "--seat", str(seat), code=2 if fault else 0))
        requests = pages[before[0]:] + health[before[1]:]
        assert Counter((h["Host"], p) for p, h in requests) == Counter(expected.keys())
        assert all(len(h.get_all("Host", [])) == 1 and not h.get("Cookie") and not h.get("Authorization")
                   for _, h in requests)
        assert result["schema"] == "autograde.room-seat.v1" and result["release"] == "R10.49.61"
        assert result["room_size"] == 3 and result["seat"] == seat
        assert result["passed"] is (fault is None) and len(result["checks"]) == 10
        assert {k: v for k, v in result["checks"].items() if v != "ok"} == (fault or {})
        filename = f'seat-{seat:02d}-{result["run"]}.json'
        raw = (folder / filename).read_bytes()
        assert raw == (json.dumps(result, separators=(",", ":")) + "\n").encode("ascii")
        assert filename not in snapshots
        snapshots[filename] = raw
        return filename

    _populate(web, service, api)
    one = check(1, prompt=True)
    service["/v1/healthz"] = (200, "application/json", '{"status":"ready"}', {})
    bad_ide = check(2, {"ide_api": "invalid_response"})
    _populate(web, service, api)
    web["/instructor/login"][3].pop("Set-Cookie")
    bad_cookie = check(3, {"instructor_login": "cookie_policy"})
    _populate(web, service, api)
    two, three = check(2), check(3)

    def offline():
        partial = run(*flags, "--compare", three, one, code=2)
        assert partial["missing"] == [2] and not partial["affected"] and not partial["passed"]
        faults = run(*flags, "--compare", bad_cookie, one, bad_ide, code=2)
        assert faults["affected"] == [2, 3] and not faults["missing"] and not faults["passed"]
        assert faults["checks"]["ide_api"]["2"] == "invalid_response"
        assert faults["checks"]["instructor_login"]["3"] == "cookie_policy"
        duplicate = run(*flags, "--compare", two, bad_ide, code=1)
        assert duplicate["error"] == "duplicate"
        success = run(*flags, "--compare", three, one, two)
        assert success["checked"] == [1, 2, 3] and not success["missing"] and not success["affected"]
        assert success["passed"] and all(set(c.values()) == {"ok"} for c in success["checks"].values())
        assert all((folder / key).read_bytes() == raw for key, raw in snapshots.items())
        return dict(room_size=3, requests=55, checks_per_seat=10, wrong_ide_route_rejected=True,
                    missing_cookie_rejected=True, duplicate_refused=True, missing_detected=True,
                    host_headers_verified=True, no_cookie_replay=True, checked_after_shutdown=True,
                    prompted_seat_verified=True, retests_verified=2, exercise_passed=True)

    return offline


def exercise(folder, *, installed_ports=False):
    """Run with a fresh test CA and one reviewed pyz, in a private directory."""
    cli, = folder.glob("*.pyz")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(folder / "leaf.pem", folder / "leaf.key")
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "SYSTEMROOT", "TEMP", "TMP") if k in os.environ}
    env.update(SSL_CERT_FILE=str(folder / "ca.pem"), HTTPS_PROXY="http://PRIVATE@127.0.0.1:1")

    def run(*args, code=0, answer=None):
        ret = subprocess.run([sys.executable, "-ISB", cli, *args, "--json"], cwd=folder, input=answer,
                             stdin=subprocess.DEVNULL if answer is None else None,
                             env=env, capture_output=True, timeout=35)
        assert ret.returncode == code
        assert ("좌석 번호".encode() in ret.stderr if answer is not None else not ret.stderr)
        assert all(word not in ret.stdout + ret.stderr for word in (b"PRIVATE", b"127.0.0.1", b"csrf", b"https://"))
        result = json.loads(ret.stdout)
        assert result["production_approved"] is False
        return result

    shapes = []
    for split in (False, True):
        scope = "two-ports" if split else "two-hosts"
        visit = run("--new-visit")["visit"]
        # Only the disposable network namespace may use the school's port numbers.
        first, second = 0, 0
        if installed_ports:
            first, second = (20010, 20000) if split else (443, 0)
        with _listener(tls, first) as (portal, web, pages), _listener(tls, second) as (other, service, health):
            api = other if split else portal.replace("127.0.0.1", "localhost")
            if installed_ports:
                assert (portal, api) == (("https://127.0.0.1:20010", "https://127.0.0.1:20000")
                                         if split else ("https://127.0.0.1", "https://localhost"))
            refused = run("--portal-url", portal, "--api-url", portal + "/", "--visit", visit,
                          "--seat", "A", "--report", "invalid.json", code=1)
            assert refused["error"] == "separate" and not pages and not health
            assert not (folder / "invalid.json").exists()
            if not split:
                service = web
            _populate(web, service, api)
            # Exercise explicit :443 input against an API that reports its bare origin.
            api_input = api + ":443/" if installed_ports and not split else api
            flags = ["--portal-url", portal, "--api-url", api_input, "--visit", visit]
            a, b, bad = [scope + "-" + s + ".json" for s in ("A", "B", "bad")]
            for seat, record in (("A", a), ("B", b)):
                result = run(*flags, "--seat", seat, "--report", record)
                assert result["passed"] and len(result["checks"]) == 10 and set(result["checks"].values()) == {"ok"}
                raw = (folder / record).read_bytes()
                assert json.loads(raw) == result and raw.endswith(b"\n") and b"\r" not in raw
            original = (folder / a).read_bytes()
            assert run(*flags, "--seat", "A", "--report", a, code=1)["error"] == "exists"
            assert original == (folder / a).read_bytes()
            service["/v1/healthz"] = (200, "application/json", '{"status":"ready"}', {})
            web["/instructor/login"][3].pop("Set-Cookie")
            failed = run(*flags, "--seat", "B", "--report", bad, code=2)
            assert not failed["passed"] and failed["checks"]["instructor_login"] == "cookie_policy"
            assert failed["checks"]["ide_api"] == "invalid_response"
            assert not any(headers.get("Cookie") or headers.get("Authorization") for _, headers in pages+health)
            assert set(p for p, _ in pages) == set(web)
            assert set(p for p, _ in health) == (set(service) if split else set())
            assert len(health) + len(pages) == 33
            # Even when two authorities resolve to one loopback socket, readyz
            # and IDE health must be checked with each role's actual Host header.
            # The release uses HTTPConnection over its own TLS socket. Even
            # for the default HTTPS port it sends an explicit :443 in Host.
            suffix = ":443" if first == 443 else ""
            assert all(len(headers.get_all("Host", [])) == 1 for _, headers in pages + health)
            requests = Counter((headers["Host"], p) for p, headers in pages + health)
            api_paths = {"/readyz", "/v1/healthz"}
            expected = Counter({(api[8:] + suffix, p): 3 for p in api_paths})
            expected.update({(portal[8:] + suffix, p): 3 for p in set(web) - {"/v1/healthz"}})
            assert requests == expected
            pair_requests = len(pages) + len(health)
            room = None
            if cli.name == "Autograde-Seats-R10.49.61.pyz":
                room = _numbered(folder, run, flags, web, service, api, pages, health, expected)
                assert len(pages) + len(health) == pair_requests + 55
        # Compare even after shutdown. This must neither connect nor modify any result.
        assert run(*flags, "--compare", a, b)["passed"]
        assert not run(*flags, "--compare", a, bad, code=2)["passed"]
        assert run(*flags, "--compare", a, a, code=1)["error"] == "seat"
        assert (folder / a).read_bytes() == original
        shapes.append(dict(topology=scope, requests=pair_requests, exercise_passed=True,
                           ports=([first, second or first] if installed_ports else "ephemeral"),
                           host_headers_verified=True,
                           wrong_ide_route_rejected=True, missing_cookie_rejected=True, no_cookie_replay=True,
                           checked_after_shutdown=True, duplicate_refused=True, same_origin_refused_before_requests=True))
        if room is not None:
            shapes[-1]["room"] = room()
    return dict(platform=sys.platform, arch=platform.machine(), python=platform.python_version(),
                synthetic=True, physical_seats=False, production_approved=False, exercises=shapes)


if __name__ == "__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site
    print(json.dumps(exercise(Path.cwd())))
