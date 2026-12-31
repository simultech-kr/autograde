"""Anonymous loopback checks on a relocated, already verified Next.js runtime."""
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time

HOST = "127.0.0.1"
PAGES = (("/app", "교수자 포털", "제출·채점 현황"),
         ("/app/student", "학생 포털", None),
         ("/app/classroom", "교수자 포털", "실습 교실"))
ASSET = re.compile(r"/app/_next/static/(?:[A-Za-z0-9_~-][A-Za-z0-9_.~-]*/)*"
                   r"[A-Za-z0-9_~-][A-Za-z0-9_.~-]*\.(js|css)")
MEDIA = {"js": ("application/javascript", "text/javascript"), "css": ("text/css",)}
ERROR = "웹 실행과 포털 응답, 기본 보호 헤더 및 정적 파일을 확인하세요."


def _require(ok):
    if not ok:
        raise ValueError(ERROR)


class _Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = {}

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        _require(tag != "base")
        if tag == "script" and "src" in data:
            key, kind = "src", "js"
        elif tag == "link" and "stylesheet" in (data.get("rel") or "").lower().split():
            key, kind = "href", "css"
        else:
            return
        path = data.get(key) or ""
        match = ASSET.fullmatch(path) if len(path) <= 512 else None
        _require(match and match[1] == kind and len(data) == len(attrs))
        self.paths[path] = kind
        _require(len(self.paths) <= 48)


def _port(child, deadline):
    # Let Node bind port zero itself. Do not probe a free port and then release
    # it, or trust a URL, hostname or redirect supplied by the process.
    raw = b""
    with selectors.DefaultSelector() as wait:
        wait.register(child.stdout, selectors.EVENT_READ)
        while len(raw) < 65536 and wait.select(max(0, deadline - time.monotonic())):
            block = os.read(child.stdout.fileno(), 4096)
            if not block:
                break
            raw += block
            match = re.search(rb"Local:[ \t]+http://127\.0\.0\.1:([0-9]{1,5})[ \t\r]*\n", raw)
            if match and 1024 <= int(match[1]) <= 65535 and child.poll() is None:
                return int(match[1])
    raise ValueError(ERROR)


def _get(port, path, types, deadline):
    remaining = deadline - time.monotonic()
    _require(remaining > 0)
    # Direct connection only. HTTPConnection neither reads proxy variables nor
    # follows redirects, including redirects to another loopback service.
    conn = HTTPConnection(HOST, port, timeout=min(remaining, 30))
    try:
        conn.request("GET", path, headers={"Connection": "close"})
        with conn.getresponse() as response:
            _require(response.status == 200 and response.headers.get_content_type() in types)
            data = response.read((4 << 20) + 1)
            _require(0 < len(data) <= 4 << 20)
            return response.headers, data
    finally:
        conn.close()


def _probe(web, port, deadline):
    headers, body = _get(port, "/app/healthz", ("application/json",), deadline)
    health = json.loads(body)
    _require(isinstance(health, dict) and health.get("ok") is True
             and health.get("service") == "autograde-instructor-web"
             and health.get("contract_version") == "1" and "no-store" in headers.get("Cache-Control", ""))
    seen = set()
    for path, title, heading in PAGES:
        headers, body = _get(port, path, ("text/html",), deadline)
        directives = {x.strip() for x in headers.get("Content-Security-Policy", "").split(";")}
        _require(headers.get("X-Content-Type-Options") == "nosniff" and headers.get("X-Frame-Options") == "DENY"
                 and headers.get("Referrer-Policy") == "same-origin" and "no-store" in headers.get("Cache-Control", "")
                 and {"frame-ancestors 'none'", "connect-src 'self'", "object-src 'none'"} <= directives)
        text = body.decode("utf-8")
        _require(f"<title>{title} | Autograde</title>" in text and
                 (not heading or re.search(r"<h1(?:\s[^>]*)?>" + re.escape(heading) + "</h1>", text)))
        html = _Assets()
        html.feed(text)
        html.close()
        _require(set(html.paths.values()) == {"js", "css"})
        for url, kind in html.paths.items():
            if url in seen:
                continue
            _, data = _get(port, url, MEDIA[kind], deadline)
            local = web / ".next" / url.removeprefix("/app/_next/")
            _require(data.strip() and not data.lstrip().startswith(b"<") and local.resolve(strict=True) == local
                     and local.is_file() and local.stat().st_size == len(data) and local.read_bytes() == data)
            seen.add(url)


def check(root: Path) -> dict:
    """Start and stop the actual production binary. Never return URLs, logs or account data."""
    try:
        web = root.resolve(strict=True) / "source/web"
        node = shutil.which("node")
        _require(node and web.resolve(strict=True) == web and (web / ".next/BUILD_ID").is_file())
        with TemporaryDirectory() as home:
            env = dict(PATH=os.environ["PATH"], NODE_ENV="production", NEXT_TELEMETRY_DISABLED="1",
                       NO_COLOR="1", HOME=home, TMPDIR=home, LANG="C.UTF-8")
            args = [node, "node_modules/next/dist/bin/next", "start", "-H", HOST, "-p", "0"]
            with subprocess.Popen(args, cwd=web, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, start_new_session=True) as child:
                try:
                    port = _port(child, time.monotonic() + 60)
                    _probe(web, port, time.monotonic() + 90)
                    _require(child.poll() is None)
                finally:
                    child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
                        raise ValueError(ERROR)
    except (AssertionError, ValueError, KeyError, OSError, RuntimeError, HTTPException, subprocess.SubprocessError):
        raise ValueError(ERROR) from None
    return dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True)
