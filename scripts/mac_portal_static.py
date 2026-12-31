"""Serve an independently pinned Mac classroom portal on loopback behind the trial's HTTPS proxy.

No filesystem route lookup, dynamic page data, credentials or student code.
All build bytes are checked and read once before binding the listener.
"""
import argparse
from base64 import b64encode
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import stat


PAGES = {"/app": "instructor", "/app/student": "student", "/app/classroom": "classroom",
         "/app/preview": "preview", "/app/preview/portal": "portal", "*": "404"}
FRAME = "/app/python-lab/frame"
HEALTH = "/app/healthz"
STATIC = "/app/_next/static/"
TOKEN = "__AUTOGRADE_NONCE__"
POLICY = "Content-Security-Policy"
BASE = {"Cache-Control": "private, no-store, max-age=0", "X-Content-Type-Options": "nosniff"}
HTML = {**BASE, "Content-Type": "text/html; charset=utf-8",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}
SHELL = {**HTML, "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY",
         POLICY: (f"default-src 'self'; script-src 'self' 'nonce-{TOKEN}' 'strict-dynamic'; "
                  f"style-src 'self' 'nonce-{TOKEN}'; connect-src 'self'; img-src 'self' data:; "
                  "font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")}
HEALTH_DATA = {"ok": True, "service": "autograde-instructor-web", "contract_version": "1"}


def require(value, message="포털 빌드의 파일 목록과 화면 경로를 확인하세요."):
    if not value:
        raise ValueError(message)


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def _read(path, expected):
    require(isinstance(expected, str) and re.fullmatch("[a-f0-9]{64}", expected))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 2 << 20)
        raw = stream.read(info.st_size + 1)
    require(len(raw) == info.st_size and sha256(raw).hexdigest() == expected,
            "포털 파일이 검토본과 다릅니다. 설치한 파일을 확인하세요.")
    return raw


def _frame(raw):
    # The sandbox has its own CSP pinned to the exact inline bridge. Never
    # substitute page nonces, embed query values or grant it same-origin.
    prefix, script, rest = raw.partition(b"<script>")
    code, end, tail = rest.partition(b"</script>")
    require(script and end and code and not tail and b"<script" not in prefix and TOKEN.encode() not in raw)
    pin = b64encode(sha256(code).digest()).decode()
    return {**HTML, "Referrer-Policy": "no-referrer", "X-Frame-Options": "SAMEORIGIN",
            POLICY: ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
                     "frame-ancestors 'self'; sandbox allow-scripts; worker-src blob:; "
                     f"script-src 'sha256-{pin}' 'wasm-unsafe-eval'")}


def load(root, digest):
    root = root.absolute()
    require(root.resolve(strict=True) == root and root.is_dir(), "실제 포털 폴더를 지정하세요.")
    manifest = json.loads(_read(root / "inventory.json", digest), object_pairs_hook=_unique)
    require(isinstance(manifest, dict) and manifest.get("schema") == "autograde.mac-static-portal.v1"
            and manifest.get("production_approved") is False)
    files, routes = manifest.get("files"), manifest.get("routes")
    targets = {key: "public/" + name + ".html" for key, name in PAGES.items()}
    targets.update({FRAME: "public/frame.html", HEALTH: "public/healthz.json"})
    assets = {STATIC + name + "." + ext: "public/_next/static/" + name + "." + ext
              for name in PAGES.values() for ext in ("js", "css")}
    targets.update(assets)
    require(isinstance(routes, dict) and routes.keys() == targets.keys() and isinstance(files, dict))
    packages = manifest.get("packages")
    require(isinstance(packages, dict) and packages.keys() == {"react", "react-dom", "scheduler"})
    licenses = {f"licenses/{name}/LICENSE" for name in packages}
    for name, info in packages.items():
        require(isinstance(info, dict) and info.get("license") == f"licenses/{name}/LICENSE"
                and info.get("spdx") == "MIT")
    require(set(files) == set(targets.values()) | licenses)
    paths = list(root.rglob("*"))
    require(not any(p.is_symlink() for p in paths))
    require({p.relative_to(root).as_posix() for p in paths if not p.is_dir()} == set(files) | {"inventory.json"})
    for name in licenses:
        _read(root / name, files[name])
    pages = {}
    for key, path in targets.items():
        body = _read(root / path, files[path])
        if key == FRAME:
            headers = _frame(body)
        elif key == HEALTH:
            require(json.loads(body, object_pairs_hook=_unique) == HEALTH_DATA)
            headers = {"Content-Type": "application/json", "Cache-Control": "no-store"}
        elif key in assets:
            media = "text/javascript" if key.endswith(".js") else "text/css"
            headers = {**BASE, "Content-Type": media + "; charset=utf-8"}
        else:
            headers = SHELL
            require(body.count(TOKEN.encode()) == 2 and body.count(f'nonce="{TOKEN}"'.encode()) == 2)
            for ext in (".js", ".css"):
                require((STATIC + PAGES[key] + ext).encode() in body)
        status = 404 if key == "*" else 200
        require(routes[key] == dict(file=path, status=status, headers=headers),
                f"화면 정책 또는 경로가 빌드와 다릅니다. {key}")
        pages[key] = (status, headers, body)
    return pages


class Portal(ThreadingHTTPServer):
    allow_reuse_address = False
    request_queue_size = 32

    def __init__(self, pages, port):
        self.pages = pages
        super().__init__(("127.0.0.1", port), Handler)

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(5)
        return conn, addr

    def handle_error(self, request, client_address):
        # A cancelled tab may close the socket during write.
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # The browser's URL can include course or assignment data.
        pass

    def _send(self, head):
        key = self.path.partition("?")[0]
        if key.endswith("/") and key[:-1] in PAGES:
            key = key[:-1]
        status, headers, body = self.server.pages.get(key, self.server.pages["*"])
        if headers is SHELL:
            nonce = b64encode(secrets.token_bytes(36)).decode()
            headers = {**SHELL, POLICY: SHELL[POLICY].replace(TOKEN, nonce)}
            body = body.replace(TOKEN.encode(), nonce.encode())
        self.send_response_only(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def do_GET(self):
        self._send(False)

    def do_HEAD(self):
        self._send(True)

    def send_error(self, code, *args, **kwargs):
        self.send_response_only(code)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--sha256", required=True, help="Expected inventory.json SHA-256 from the build")
    cli.add_argument("--port", required=True, type=int)
    args = cli.parse_args()
    if not 1024 <= args.port <= 65535:
        cli.error("일반 사용자 포트 번호를 지정하세요.")
    try:
        pages = load(args.root, args.sha256)
        with Portal(pages, args.port) as server:
            server.serve_forever()
    except (OSError, ValueError, RecursionError) as exc:
        cli.error(str(exc))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
