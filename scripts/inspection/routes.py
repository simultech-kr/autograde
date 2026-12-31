"""Anonymous institution checks complementary to the Next.js portal health checks."""
import http.client
from http.cookies import CookieError, SimpleCookie
import json
import re
import ssl
from urllib.parse import urlsplit

from scripts.deploy.deployment_config import _constant, _origin, _pairs


PATHS = {
    "api": ("api", "/readyz"),
    "api_route": ("api", "/v1/healthz"),
    "web": ("web", "/readyz"),
    "instructor_login": ("web", "/instructor/login"),
    "student_bootstrap": ("web", "/student/api/bootstrap"),
}
PORTS = {"api": 18080, "web": 18081}
LIMIT = 65536


def _entry(headers, name, path, same_site):
    # The loopback service also renders the HTTPS login policy. Inspect its
    # anonymous entry cookie in memory only, never replay it on another GET.
    if not any(part.strip().lower() == "no-store" for line in headers.get_all("Cache-Control", [])
               for part in line.split(",")):
        return False
    found = []
    for raw in headers.get_all("Set-Cookie", []):
        key = raw.partition("=")[0].strip()
        if key in ("autograde_instructor_session", "autograde_member"):
            return False
        if key == name:
            cookies = SimpleCookie()
            cookies.load(raw)
            if set(cookies) != {name}:
                return False
            found.append(cookies[name])
    if len(found) != 1:
        return False
    item = found[0]
    return bool(item.value and item["path"] == path and not item["domain"] and item["max-age"] == "600"
                and item["secure"] is True and item["httponly"] is True
                and item["samesite"].lower() == same_site)


def _matches(name, headers, body, api_url):
    mime = headers.get_content_type()
    if name == "instructor_login":
        return (mime == "text/html" and b'action="/instructor/login"' in body
                and all(b'name="' + field + b'"' in body for field in (b"csrf", b"username", b"password", b"factor"))
                and _entry(headers, "autograde_instructor_entry", "/instructor/login", "strict"))
    if mime != "application/json":
        return False
    data = json.loads(body.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    if not isinstance(data, dict):
        return False
    if name == "api_route":
        return data == {"status": "ok", "service": "autograde-ide-api", "contract_version": "1"}
    if name == "student_bootstrap":
        row = data.get("result")
        return (data.get("ok") is True and isinstance(row, dict) and row.get("authenticated") is False
                and "student" in row and row["student"] is None and row.get("courses") == []
                and row.get("api_base_url") == api_url and isinstance(row.get("csrf"), str)
                and bool(row["csrf"].strip()) and _entry(headers, "autograde_member_entry", "/student", "lax"))
    return name in ("api", "web") and data.get("status") == "ready"


def _read(response, name, api_url):
    headers = response.headers
    if response.status != 200 or len(headers.get_all("Content-Type", [])) != 1:
        return False
    sizes = headers.get_all("Content-Length", [])
    transfer = headers.get_all("Transfer-Encoding", [])
    if transfer and (sizes or len(transfer) != 1 or transfer[0].lower() != "chunked"):
        return False
    if sizes and (len(sizes) != 1 or not re.fullmatch(r"[0-9]{1,9}", sizes[0]) or int(sizes[0]) > LIMIT):
        return False
    body = response.read(LIMIT + 1)
    if not body or len(body) > LIMIT or (sizes and sizes[0] != str(len(body))):
        return False
    return _matches(name, headers, body, api_url)


def _get(name, origins, context):
    service, path = PATHS[name]
    try:
        # One connection per request. http.client follows neither redirects
        # nor environment proxies and has no ambient authentication store.
        if context is None:
            connection = http.client.HTTPConnection("127.0.0.1", PORTS[service], timeout=5)
        else:
            url = urlsplit(origins[service])
            connection = http.client.HTTPSConnection(url.hostname, url.port, context=context, timeout=5)
        try:
            connection.request("GET", path, headers={"Accept-Encoding": "identity"})
            return _read(connection.getresponse(), name, origins["api"])
        finally:
            connection.close()
    except (OSError, ValueError, RecursionError, CookieError, http.client.HTTPException):
        return False


def probe(profile: dict, *, tls_context=None) -> dict[str, dict[str, bool]]:
    """Check five public routes twice, using the caller's validated institution profile.

    Reject invalid destinations or an unverified TLS configuration before any
    request. A transport or response failure affects only that route. The
    caller sets the overall deadline across probes, including name resolution.
    """
    if not isinstance(profile, dict) or profile.get("deployment", "institution") != "institution":
        raise ValueError("기관 설치 설정을 확인하세요.")
    origins = {key: _origin(profile.get(key + "_url"), key + "_url") for key in PORTS}
    if origins["api"] == origins["web"]:
        raise ValueError("API와 웹 접속 주소를 구분하세요.")
    if tls_context is None:
        tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        tls_context.load_default_certs()
    if not tls_context.check_hostname or tls_context.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError("HTTPS 인증서와 호스트 이름 검증이 필요합니다.")
    return {"internal": {name: _get(name, origins, None) for name in PATHS},
            "https": {name: _get(name, origins, tls_context) for name in PATHS}}
