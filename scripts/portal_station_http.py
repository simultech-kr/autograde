"""Anonymous student-seat HTTPS checks for the R10.34 portal.

Use only fixed routes and bounded, local Next.js assets. The caller supplies
two origins already parsed by public_check_entry.origin. This module does
not submit answers, persist cookies, execute downloaded JS, or report URLs.
"""
from __future__ import annotations

import base64
from dataclasses import replace
from hashlib import sha256
from html.parser import HTMLParser
import http.client
from http.cookies import CookieError, SimpleCookie
import json
import re
import socket
import ssl
import threading
import time

from autograde import operations_probe as probe


CHECKS = ("student_shell", "student_js", "student_css", "student_bootstrap", "python_frame")
CODES = frozenset({
    "ok", "not_checked", "invalid_target", "timeout", "tls_error", "dns_error", "connection_error",
    "redirect", "unauthorized", "not_found", "rate_limited", "service_unavailable", "http_error",
    "invalid_response", "unsafe_asset", "missing_asset", "stale_bundle", "api_mismatch",
    "cookie_policy", "frame_policy", "frame_digest",
})
_DEADLINE = 25
_TIMEOUT = 5
_SLOTS = threading.BoundedSemaphore(4)
_ASSET = re.compile(r"/app/_next/static/(?:[A-Za-z0-9_~-][A-Za-z0-9._~-]*/)*"
                    r"[A-Za-z0-9_~-][A-Za-z0-9._~-]*\.(js|css)")
_STUDENT = re.compile(r"/app/_next/static/chunks/app/student/page-[0-9a-f]+\.js")
_FRAME = "/app/python-lab/frame"
# Pin the R10.34 route's actual bridge. A matching header and response from
# another deployment are not evidence of this release.
_FRAME_SHA = "84e82d6f06470a08b43c8608ffb3075494182e3ca6d0c2e9ace70a459a751a7f"
_FRAME_CSP = {
    "default-src 'none'", "base-uri 'none'", "form-action 'none'", "connect-src 'none'",
    "frame-ancestors 'self'", "sandbox allow-scripts", "worker-src blob:",
    "script-src 'sha256-" + base64.b64encode(bytes.fromhex(_FRAME_SHA)).decode("ascii") + "' 'wasm-unsafe-eval'",
}


def _origin(value):
    # Reuse configured-origin and DNS address validation. No request is made
    # to the health endpoint. Its path is replaced before opening a socket.
    target = probe._target(value + "/readyz", "ready")
    if target.scheme != "https":
        raise probe._InvalidTarget()
    return target


def _request(job, limit, media):
    connection = probe._Connection(job)
    try:
        connection.request("GET", job.target.path, headers={
            "Accept": ", ".join(media), "Accept-Encoding": "identity",
            "User-Agent": "Autograde-Station/1", "Connection": "close",
        })
        with connection.getresponse() as reply:
            if 300 <= reply.status < 400:
                return "redirect"
            if reply.status != 200:
                return {401: "unauthorized", 403: "unauthorized", 404: "not_found", 429: "rate_limited",
                        502: "service_unavailable", 503: "service_unavailable",
                        504: "service_unavailable"}.get(reply.status, "http_error")
            headers = reply.headers
            length = reply.getheader("Content-Length")
            if (len(headers.get_all("Content-Type", [])) != 1 or headers.get_content_type() not in media
                    or reply.getheader("Content-Encoding", "identity").lower() != "identity"
                    or (length is not None and (not re.fullmatch(r"[0-9]{1,8}", length)
                                               or int(length) > limit or headers.get("Transfer-Encoding")))):
                return "invalid_response"
            body = reply.read(limit + 1)
            job.remaining()
            if not body or len(body) > limit or (length is not None and int(length) != len(body)):
                return "invalid_response"
            return headers, body
    finally:
        connection.close()


def _get(target, deadline, path, limit, *media):
    """Bound wall time even during DNS or a peer trickling HTTP headers."""
    job = probe._Job(replace(target, path=path), "station", min(deadline, time.monotonic() + _TIMEOUT))
    result = []

    def worker():
        try:
            result.append(_request(job, limit, media))
        except probe._InvalidTarget:
            result.append("invalid_target")
        except ssl.SSLError:
            result.append("tls_error")
        except socket.gaierror:
            result.append("dns_error")
        except TimeoutError:
            result.append("timeout")
        except (OSError, http.client.HTTPException, ValueError):
            result.append("connection_error")
        except Exception:
            # Never let a private origin, response or parser exception escape
            # through a daemon thread's default stderr traceback.
            result.append("invalid_response")
        finally:
            _SLOTS.release()
            job.done.set()

    if time.monotonic() >= deadline or not _SLOTS.acquire(blocking=False):
        return "timeout"
    try:
        threading.Thread(target=worker, daemon=True).start()
    except RuntimeError:
        _SLOTS.release()
        return "connection_error"
    if not job.done.wait(max(0, job.deadline - time.monotonic())):
        job.cancel()
        return "timeout"
    return result[0]


class _Shell(HTMLParser):
    """Mirror deploy.py's allowlist, including preloads and shared chunks."""
    def __init__(self):
        super().__init__()
        self.paths = {}
        self.required = set()
        self.student_scripts = set()
        self.unsafe = False

    def handle_starttag(self, tag, attrs):
        if self.unsafe or tag not in {"base", "link", "script"}:
            return
        fields = dict(attrs)
        if tag == "base" or len(attrs) != len(fields):
            self.unsafe = True
            return
        rel = (fields.get("rel") or "").lower().split()
        if tag == "script" and "src" in fields:
            kind, attr = "js", "src"
            self.required.add(kind)
        elif tag == "link" and "stylesheet" in rel:
            kind, attr = "css", "href"
            self.required.add(kind)
        elif tag == "link" and "preload" in rel and fields.get("as") in {"style", "script"}:
            kind, attr = ("css" if fields["as"] == "style" else "js"), "href"
        else:
            return
        path = fields.get(attr) or ""
        match = _ASSET.fullmatch(path) if len(path) <= 512 else None
        if not match or match[1] != kind or (path not in self.paths and len(self.paths) >= 32):
            self.unsafe = True
            return
        self.paths[path] = kind
        if tag == "script" and _STUDENT.fullmatch(path):
            self.student_scripts.add(path)


def _assets(target, deadline, shell, kind):
    if kind not in shell.required:
        return "missing_asset"
    if kind == "js" and len(shell.student_scripts) != 1:
        return "stale_bundle"
    media = ("text/javascript", "application/javascript") if kind == "js" else ("text/css",)
    for path, asset_kind in shell.paths.items():
        if kind != asset_kind:
            continue
        result = _get(target, deadline, path, 2 << 20, *media)
        if isinstance(result, str):
            return result
        _, body = result
        content = body.removeprefix(b"\xef\xbb\xbf").lstrip()
        if not content or content.startswith(b"<"):
            return "invalid_response"
        if path in shell.student_scripts:
            if not all(marker in body for marker in (b"practice-open", b"/app/python-lab/frame",
                                                      b"practice-editor-renew-submit", b"web-receipt-lookup")):
                return "stale_bundle"
    return "ok"


def _no_store(headers):
    return "no-store" in {part.strip().lower() for value in headers.get_all("Cache-Control", [])
                          for part in value.split(",")}


def _bootstrap(headers, body, api):
    document = json.loads(body.decode("utf-8"), object_pairs_hook=probe._json_object,
                          parse_constant=probe._reject_constant)
    row = document.get("result") if isinstance(document, dict) and document.get("ok") is True else None
    if (not isinstance(row, dict) or row.get("authenticated") is not False or row.get("courses") != []
            or "student" not in row or row["student"] is not None
            or not isinstance(row.get("csrf"), str) or not row["csrf"].strip()):
        return "invalid_response"
    try:
        if _origin(row.get("api_base_url")) != api:
            return "api_mismatch"
    except (probe._InvalidTarget, TypeError):
        return "api_mismatch"
    entry = "autograde_member_entry"
    matches = []
    for value in headers.get_all("Set-Cookie", []):
        cookie = SimpleCookie()
        cookie.load(value)
        if entry in cookie:
            matches.append(cookie[entry])
    if len(matches) != 1 or not _no_store(headers):
        return "cookie_policy"
    item = matches[0]
    return "ok" if (item.value and item["path"] == "/student" and not item["domain"]
                    and item["secure"] is True and item["httponly"] is True
                    and item["samesite"].lower() == "lax" and item["max-age"] == "600") else "cookie_policy"


def _frame(headers, body):
    match = re.fullmatch('<!doctype html><meta charset="utf-8"><title>Python 연습</title><script>(.*)</script>'.encode(),
                         body, re.DOTALL)
    if not match or sha256(match[1]).hexdigest() != _FRAME_SHA:
        return "frame_digest"
    rules = [part.strip() for part in headers.get("Content-Security-Policy", "").split(";") if part.strip()]
    if (len(headers.get_all("Content-Security-Policy", [])) != 1
            or len(rules) != len(_FRAME_CSP) or set(rules) != _FRAME_CSP
            or headers.get_all("X-Frame-Options") != ["SAMEORIGIN"] or "Set-Cookie" in headers
            or not _no_store(headers)):
        return "frame_policy"
    return "ok"


def inspect(portal: str, api: str) -> dict[str, str]:
    """Return only stable, non-identifying checks. This is not an execution test."""
    try:
        target, api_target = _origin(portal), _origin(api)
    except (probe._InvalidTarget, TypeError):
        return dict.fromkeys(CHECKS, "invalid_target")
    deadline = time.monotonic() + _DEADLINE
    checks = dict.fromkeys(CHECKS, "not_checked")
    for key, path, media in (("student_bootstrap", "/student/api/bootstrap", "application/json"),
                             ("python_frame", _FRAME, "text/html"),
                             ("student_shell", "/app/student", "text/html")):
        result = _get(target, deadline, path, (512 if key == "student_shell" else 64) << 10, media)
        if isinstance(result, str):
            checks[key] = result
            continue
        headers, body = result
        try:
            if key == "student_bootstrap":
                checks[key] = _bootstrap(headers, body, api_target)
            elif key == "python_frame":
                checks[key] = _frame(headers, body)
            elif "<title>학생 포털 | Autograde</title>".encode() not in body:
                checks[key] = "invalid_response"
            else:
                shell = _Shell()
                shell.feed(body.decode("utf-8"))
                shell.close()
                checks[key] = "unsafe_asset" if shell.unsafe else "ok"
                if not shell.unsafe:
                    checks["student_css"] = _assets(target, deadline, shell, "css")
                    checks["student_js"] = _assets(target, deadline, shell, "js")
        except (ValueError, AssertionError, CookieError, RecursionError):
            checks[key] = "invalid_response"
    return checks
