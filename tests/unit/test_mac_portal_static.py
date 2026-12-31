"""Pinned loopback asset host for the optional Mac classroom build."""
from base64 import b64encode
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import sys
from threading import Thread

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_portal_static as static
finally:
    sys.path.pop(0)


def save(folder, doc):
    raw = json.dumps(doc).encode()
    (folder / "inventory.json").write_bytes(raw)
    return sha256(raw).hexdigest()


@pytest.fixture
def bundle(tmp_path):
    root = tmp_path.resolve() / "test"
    doc = dict(schema="autograde.mac-static-portal.v1", production_approved=False,
               packages={}, files={}, routes={})

    def file(path, body):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(body)
        doc["files"][path] = sha256(body).hexdigest()

    def route(url, path, headers, body):
        file(path, body)
        doc["routes"][url] = dict(file=path, headers=headers.copy(), status=404 if url == "*" else 200)

    for name in ("react", "react-dom", "scheduler"):
        doc["packages"][name] = dict(spdx="MIT", license=f"licenses/{name}/LICENSE")
        file(f"licenses/{name}/LICENSE", ("license-" + name).encode())
    for url, name in static.PAGES.items():
        page = ""
        for ext, media in ((".css", "text/css"), (".js", "text/javascript")):
            asset = "/app/_next/static/" + name + ext
            route(asset, "public/_next/static/" + name + ext, {**static.BASE,
                  "Content-Type": media + "; charset=utf-8"}, b"content")
            page += f'<link href="{asset}" nonce="__AUTOGRADE_NONCE__">'
        route(url, f"public/{name}.html", static.SHELL, page.encode())
    route("/app/healthz", "public/healthz.json", {"Content-Type": "application/json", "Cache-Control": "no-store"},
          json.dumps(static.HEALTH_DATA).encode())
    frame = b"<html><script>bridge();</script>"
    route("/app/python-lab/frame", "public/frame.html", static._frame(frame), frame)
    return root, doc


@pytest.mark.parametrize("fault", ["mixed", "extra", "license", "linked", "health", "changed-policy", "frame",
                                  "new_route", "missing_nonce", "redirect", "modified_asset", "unreviewed_package"])
def test_fails_before_startup(bundle, fault):
    root, doc = bundle
    student = doc["routes"]["/app/student"]
    if fault == "mixed":
        save(root, doc)
        with pytest.raises(ValueError):
            static.load(root, "a" * 64)
        return
    if fault == "extra":
        (root / "student.csv").write_bytes(b"synthetic")
    elif fault == "license":
        (root / "licenses/react/LICENSE").write_bytes(b"other")
    elif fault == "linked":
        path = root / "public/student.html"
        target = root.parent / "changed"
        path.rename(target)
        path.symlink_to(target)
    elif fault == "new_route":
        doc["routes"]["/student/api/login"] = student
    elif fault == "redirect":
        student["headers"]["Location"] = "/elsewhere"
    elif fault == "changed-policy":
        student["headers"][static.POLICY] += "; unsafe-inline"
    elif fault == "frame":
        doc["routes"][static.FRAME]["headers"][static.POLICY] = "default-src 'self'"
    elif fault == "modified_asset":
        (root / "public/_next/static/student.js").write_bytes(b"other")
    elif fault == "unreviewed_package":
        doc["packages"]["other"] = doc["packages"]["react"]
    else:
        path = "public/student.html" if fault == "missing_nonce" else "public/healthz.json"
        body = b"{}"
        (root / path).write_bytes(body)
        doc["files"][path] = sha256(body).hexdigest()
    digest = save(root, doc)
    with pytest.raises((ValueError, OSError)):
        static.load(root, digest)


def test_only_pinned_in_memory_pages_and_headers(bundle, capsys):
    root, doc = bundle
    pages = static.load(root, save(root, doc))
    (root / "public/student.html").write_bytes(b"post-start modification")
    with static.Portal(pages, 0) as server:
        assert server.server_address[0] == "127.0.0.1"
        task = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        task.start()

        def request(url, method="GET", status=200):
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request(method, url, headers={"Cookie": "secret-test-string"})
                response = conn.getresponse()
                body = response.read()
                assert response.status == status
                assert response.getheader("Set-Cookie") is None
                return response.headers, body
            finally:
                conn.close()

        try:
            nonces = set()
            for url in ("/app", "/app/student", "/app/student/?course=secret-test-string", "/app/classroom",
                        "/app/preview", "/app/preview/portal"):
                headers, body = request(url)
                assert b"secret-test-string" not in body
                nonce, = set(re.findall(r"'nonce-([a-zA-Z0-9+/]{48})'", headers[static.POLICY]))
                assert nonce not in nonces and body.count(nonce.encode()) == 2
                nonces.add(nonce)
                assert "no-store" in headers["Cache-Control"] and headers["X-Frame-Options"] == "DENY"
                assert static.TOKEN.encode() not in body
            headers, body = request(static.FRAME)
            assert b64encode(sha256(b"bridge();").digest()).decode() in headers[static.POLICY]
            assert "sandbox allow-scripts;" in headers[static.POLICY] and "allow-same-origin" not in headers[static.POLICY]
            assert "connect-src 'none'" in headers[static.POLICY] and headers["X-Frame-Options"] == "SAMEORIGIN"
            assert json.loads(request(static.HEALTH)[1]) == static.HEALTH_DATA
            headers, body = request(static.STATIC + "student.js", method="HEAD")
            assert body == b"" and headers["Content-Length"] == "7"
            for path in ("/inventory.json", "/licenses/react/LICENSE", "/app/other", "/app/%2e%2e/student.csv"):
                assert b"404.css" in request(path, status=404)[1]
            assert request("/app/student", method="POST", status=501)[1] == b""
        finally:
            server.shutdown()
            task.join(3)
    assert "secret-test-string" not in capsys.readouterr().err
