"""Real loopback I/O with a tiny fake node, no npm, network origin or build."""
from scripts.portal_installer import prebuilt_web_http as probe
import os
from pathlib import Path
import sys

import pytest

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu offline installer")

CHILD = r'''
from http.server import BaseHTTPRequestHandler, HTTPServer
import os,sys
from pathlib import Path

assert sys.argv[1:] == ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "0"]
assert not {"NODE_OPTIONS", "TOKEN", "HTTP_PROXY"} & os.environ.keys()
assert os.environ["NEXT_TELEMETRY_DISABLED"] == "1"
mode = Path("case").read_text()

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        with open("requests", "a") as f:
            print(self.path, file=f)
        self.send_response(302 if mode == "redirect" else 200)
        if mode == "redirect":
            self.send_header("Location", "https://outside.invalid/private")
        self.send_header("Cache-Control", "private, no-store")
        if self.path == "/app/healthz":
            mime = "application/json"
            body = '{"service":"autograde-instructor-web","ok":true,"contract_version":"1"}'
        elif self.path in ("/app", "/app/student", "/app/classroom"):
            mime = "text/html"
            if mode != "headers":
                self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'; connect-src 'self'; object-src 'none'")
            title = "학생 포털" if self.path.endswith("student") else "교수자 포털"
            heading = "실습 교실" if self.path.endswith("classroom") and mode != "wrong-page" else "제출·채점 현황"
            body = f"<title>{title} | Autograde</title><h1>{heading}</h1>"
            body += '<link rel="stylesheet" href="/app/_next/static/site.css">'
            body += '<script src="/app/_next/static/lib.js"></script>'
            if mode == "origin":
                body += '<script src="//outside.invalid/extra.js"></script>'
        else:
            mime, body = ("text/css", "body{}") if self.path.endswith("css") else ("text/javascript", "init();")
            if mode == "wrong-content":
                body = "testing"
        self.send_header("Content-Type", mime)
        self.end_headers()
        self.wfile.write(body.encode())

print("private-fake-node-log", file=sys.stderr)
with HTTPServer(("127.0.0.1", 0), Handler) as server:
    print("- Local:         http://127.0.0.1:" + str(server.server_port), flush=True)
    server.serve_forever()
'''


@pytest.fixture
def installed(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    root = home / "trial-private"
    web = root / "source/web"
    assets = web / ".next/static"
    assets.mkdir(parents=True)
    (web / ".next/BUILD_ID").write_text("dev")
    (assets / "site.css").write_text("body{}")
    (assets / "lib.js").write_text("init();")
    node = home / "node"
    node.write_text(f"#!{sys.executable} -ISB\n" + CHILD)
    node.chmod(0o700)
    monkeypatch.setenv("PATH", str(home))
    monkeypatch.setenv("TOKEN", "private-fake-token")
    monkeypatch.setenv("NODE_OPTIONS", "--bad")
    monkeypatch.setenv("HTTP_PROXY", "http://outside.invalid")
    return root, web


def test_next_and_every_shared_asset_once(installed, capfd):
    root, web = installed
    (web / "case").write_text("ok")
    assert probe.check(root) == dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True)
    assert (web / "requests").read_text().splitlines() == [
        "/app/healthz", "/app", "/app/_next/static/site.css", "/app/_next/static/lib.js", "/app/student",
        "/app/classroom"]
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize("problem", ["wrong-page", "origin", "redirect", "wrong-content", "headers"])
def test_fails_closed_without_leaking_logs(installed, capfd, problem):
    root, web = installed
    (web / "case").write_text(problem)
    with pytest.raises(ValueError) as error:
        probe.check(root)
    assert str(error.value) == probe.ERROR
    assert capfd.readouterr() == ("", "")
    paths = (web / "requests").read_text().splitlines()
    assert all(path.startswith("/app") for path in paths)
    if problem == "origin":
        assert paths == ["/app/healthz", "/app"]
    if problem == "redirect":
        assert paths == ["/app/healthz"]
