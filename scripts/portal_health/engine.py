"""Compare the two public Autograde shells with their internal Next.js origin.

No redirects, cookies, credentials, browser storage or general URL entry point.
CSS/JS bytes are compared in memory. No addresses, filenames or hash values
leave this module. One CLI invocation also has an overall wall clock deadline.
"""
from hashlib import sha256
from html.parser import HTMLParser
import http.client
import json
import re
import ssl
from urllib.parse import urlsplit

from scripts.deploy.deployment_config import _origin


STATIC = "/app/_next/static/"
ASSET = re.compile(r"/app/_next/static/(?:[A-Za-z0-9_~-][A-Za-z0-9._~-]*/)*"
                   r"[A-Za-z0-9_~-][A-Za-z0-9._~-]*\.(js|css)")
MIME = {"js": {"application/javascript", "text/javascript"}, "css": {"text/css"}}
SHELLS = {"instructor": ("/app", "교수자 포털"), "student": ("/app/student", "학생 포털")}
LIMIT = 32


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = {}
        self.required = set()
        self.error = None
        self.title = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if self.error:
            return
        fields = dict(attrs)
        if tag == "title":
            self.in_title = True
            self.title.append("")
            return
        if tag == "base" and "href" in fields:
            self.error = "unexpected_base"
            return
        rel = (fields.get("rel") or "").lower().split()
        if tag == "script" and "src" in fields:
            kind, field = "js", "src"
            self.required.add(kind)
        elif tag == "link" and "stylesheet" in rel:
            kind, field = "css", "href"
            self.required.add(kind)
        elif tag == "link" and "preload" in rel and fields.get("as") in ("style", "script"):
            kind, field = ("js" if fields["as"] == "script" else "css"), "href"
        else:
            return
        path = fields.get(field) or ""
        match = ASSET.fullmatch(path) if len(path) <= 512 else None
        if not match or match[1] != kind or len(fields) != len(attrs):
            self.error = kind + "_invalid_path"
        elif path not in self.files and len(self.files) >= LIMIT:
            self.error = "too_many_assets"
        else:
            self.files[path] = kind

    def handle_data(self, data):
        if self.in_title:
            self.title[-1] += data

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False


def _get(origin, path, limit, context):
    if origin.scheme == "https":
        conn = http.client.HTTPSConnection(origin.hostname, origin.port, context=context, timeout=5)
    else:
        conn = http.client.HTTPConnection(origin.hostname, origin.port, timeout=5)
    try:
        conn.request("GET", path, headers={"Accept-Encoding": "identity"})
        reply = conn.getresponse()
        if reply.status != 200:
            return ("http_" + str(reply.status) if 100 <= reply.status <= 599 else "connection"), None, None
        sizes = reply.headers.get_all("Content-Length", [])
        if sizes and (len(sizes) != 1 or not re.fullmatch(r"[0-9]{1,9}", sizes[0])
                      or int(sizes[0]) > limit or "Transfer-Encoding" in reply.headers):
            return "size", None, None
        body = reply.read(limit + 1)
        if len(body) > limit or sizes and sizes[0] != str(len(body)):
            return "size", None, None
        if len(reply.headers.get_all("Content-Type", [])) != 1:
            return "content_type", None, None
        return "ok", reply.headers.get_content_type(), body
    except TimeoutError:
        return "timeout", None, None
    except ssl.SSLError:
        return "tls", None, None
    except (OSError, ValueError, http.client.HTTPException):
        return "connection", None, None
    finally:
        conn.close()


def _unique(items):
    parsed = dict(items)
    if len(parsed) != len(items):
        raise ValueError
    return parsed


def _health(origin, context):
    status, mime, body = _get(origin, "/app/healthz", 65536, context)
    if status != "ok":
        return status
    if mime != "application/json":
        return "content_type"
    try:
        row = json.loads(body.decode("utf-8"), object_pairs_hook=_unique)
        if (isinstance(row, dict) and row.get("ok") is True and row.get("service") == "autograde-instructor-web"
                and row.get("contract_version") == "1"):
            return "ok"
    except (ValueError, RecursionError):
        pass
    return "health_response"


def _asset(origin, path, kind, context, installed_digest):
    status, mime, body = _get(origin, path, 2 << 20, context)
    if status != "ok":
        return kind + "_" + status, None
    if mime not in MIME[kind]:
        return kind + "_content_type", None
    content = body.removeprefix(b"\xef\xbb\xbf").lstrip()
    if not content:
        return kind + "_empty", None
    if content.startswith(b"<"):
        return kind + "_html", None
    digest = sha256(body).hexdigest()
    if installed_digest is not None and digest != installed_digest(path):
        return kind + "_mismatch", None
    return "ok", digest


def _shell(origin, context, role, cache, installed_digest):
    path, title = SHELLS[role]
    status, mime, body = _get(origin, path, 512 << 10, context)
    if status != "ok":
        return status, None
    if mime != "text/html":
        return "content_type", None
    page = _Page()
    try:
        page.feed(body.decode("utf-8"))
        page.close()
    except (ValueError, AssertionError, RecursionError):
        return "malformed_html", None
    if page.error:
        return page.error, None
    expected = title + " | Autograde"
    if page.title != [expected] or f"<title>{expected}</title>".encode() not in body:
        return "title", None
    for kind in MIME:
        if kind not in page.required:
            return kind + "_missing", None
    fingerprints = {}
    for name, kind in page.files.items():
        if name not in cache:
            if len(cache) >= LIMIT:
                return "too_many_assets", None
            cache[name] = _asset(origin, name, kind, context, installed_digest)
        error, fingerprint = cache[name]
        if error != "ok":
            return error, None
        fingerprints[name] = fingerprint
    return "ok", fingerprints


def _round(origin, context, installed_digest):
    result = {"health": _health(origin, context)}
    cache, pages = {}, {}
    for role in SHELLS:
        result[role], pages[role] = _shell(origin, context, role, cache, installed_digest)
    return result, pages


def _difference(reference, actual):
    if reference.keys() != actual.keys():
        return "assets_mismatch"
    for name, digest in reference.items():
        if actual[name] != digest:
            return name.rsplit(".", 1)[1] + "_mismatch"
    return "ok"


def inspect_portal(internal, public, *, tls_context=None, installed_digest=None):
    """Recheck the origin after public delivery before pointing at the proxy."""
    local = urlsplit(internal)
    if not local.port or internal != f"http://127.0.0.1:{local.port}":
        raise ValueError("internal")
    remote = urlsplit(_origin(public, "web_url"))
    context = tls_context if tls_context is not None else ssl.create_default_context()
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError("tls")
    before, reference = _round(local, None, installed_digest)
    https, delivered = _round(remote, context, installed_digest)
    after, repeated = _round(local, None, installed_digest)
    for role in SHELLS:
        if before[role] != "ok":
            continue
        if after[role] == "ok":
            after[role] = _difference(reference[role], repeated[role])
        if https[role] == "ok":
            https[role] = _difference(reference[role], delivered[role])
    if before != after:
        code = "unstable"
    elif set(before.values()) != {"ok"}:
        code = "internal"
    elif set(https.values()) != {"ok"}:
        code = "https"
    else:
        code = "ok"
    return dict(ok=code == "ok", code=code, rounds=dict(before=before, https=https, after=after))
