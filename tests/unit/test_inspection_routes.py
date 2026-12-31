"""Anonymous post-installation checks with in-memory HTTP replies only."""
from http.client import HTTPMessage, IncompleteRead
from io import BytesIO
import json
import ssl
from types import SimpleNamespace

import pytest

from scripts.inspection import routes


PROFILE = dict(deployment="institution", web_url="https://portal.example.edu", api_url="https://ide.example.edu:20000")
LOGIN = "/instructor/login"
BOOT = "/student/api/bootstrap"
LOGIN_COOKIE = "autograde_instructor_entry=temporary; Path=/instructor/login; Max-Age=600; Secure; HttpOnly; SameSite=Strict"
STUDENT_COOKIE = "autograde_member_entry=temporary; Path=/student; Max-Age=600; Secure; HttpOnly; SameSite=Lax"
READY = b'{"status":"ready"}'
API = b'{"status":"ok","service":"autograde-ide-api","contract_version":"1"}'
FORM = (b' ' * 12000 + b'<form action="/instructor/login"><input name="csrf"><input name="username">'
        b'<input name="password"><input name="factor"></form>')


def bootstrap(**changes):
    result = dict(courses=[], student=None, authenticated=False, csrf="anonymous", api_base_url=PROFILE["api_url"])
    return json.dumps(dict(ok=True, result={**result, **changes})).encode()


def response(body=READY, *, status=200, mime="application/json", cookie=None):
    headers = HTTPMessage()
    headers["Content-Type"] = mime + "; charset=utf-8"
    headers["Content-Length"] = str(len(body))
    if cookie:
        headers["Set-Cookie"] = cookie
        headers["Cache-Control"] = "private, NO-STORE"
    return SimpleNamespace(status=status, headers=headers, read=BytesIO(body).read)


def normal(path):
    if path == LOGIN:
        return response(FORM, mime="text/html", cookie=LOGIN_COOKIE)
    if path == BOOT:
        return response(bootstrap(), cookie=STUDENT_COOKIE)
    return response(API if path == "/v1/healthz" else READY)


@pytest.fixture
def transport(monkeypatch):
    state = SimpleNamespace(calls=[], closed=[], replies={})

    class Connection:
        def __init__(self, host, port, *, timeout, context=None):
            self.host, self.port, self.context = host, port, context
            assert 0 < timeout <= 5

        def request(self, method, path, *, headers):
            assert method == "GET" and headers == {"Accept-Encoding": "identity"}
            self.path = path
            state.calls.append((self.host, self.port, path, self.context))

        def getresponse(self):
            reply = state.replies.get((self.host, self.path), normal(self.path))
            if isinstance(reply, Exception):
                raise reply
            return reply

        def close(self):
            state.closed.append(self)

    monkeypatch.setattr(routes.http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(routes.http.client, "HTTPSConnection", Connection)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:8080")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:8080")
    return state


def test_anonymous_single_hop_gets_use_only_expected_endpoints(transport, capsys):
    result = routes.probe(PROFILE)
    fields = dict(api=True, api_route=True, web=True, instructor_login=True, student_bootstrap=True)
    assert result == {"internal": fields, "https": fields}
    assert len(transport.calls) == len(transport.closed) == len(set(transport.closed)) == 10
    paths = {("127.0.0.1", 18080): ["/readyz", "/v1/healthz"], ("127.0.0.1", 18081): ["/readyz", LOGIN, BOOT],
             ("ide.example.edu", 20000): ["/readyz", "/v1/healthz"], ("portal.example.edu", None): ["/readyz", LOGIN, BOOT]}
    assert {(h, p, path) for (h, p), names in paths.items() for path in names} == {
        (h, p, path) for h, p, path, _ in transport.calls}
    for host, _, _, context in transport.calls:
        if host == "127.0.0.1":
            assert context is None
        else:
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("changes", [
    {"deployment": "cloud"}, {"web_url": PROFILE["api_url"]}, {"api_url": "http://ide.example.edu"},
    {"web_url": "https://portal.example.edu/path"}, {"api_url": "https://ide.example.edu:18080"},
    {"web_url": "https://reader@portal.example.edu"}, {"api_url": None},
])
def test_invalid_destination_is_rejected_before_first_request(transport, changes):
    with pytest.raises(ValueError):
        routes.probe({**PROFILE, **changes})
    assert not transport.calls


def test_unverified_context_is_never_used(transport):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    with pytest.raises(ValueError):
        routes.probe(PROFILE, tls_context=context)
    assert not transport.calls


@pytest.mark.parametrize("problem", [
    response(status=302), response(status=503), response(READY, mime="text/html"),
    response(b'{"status":"ready","status":"ready"}'), response(b'{"status":"ready","value":NaN}'),
    response(b"[]"), response(b"\xff"), response(API), TimeoutError(), ssl.SSLError(), IncompleteRead(b""),
])
def test_error_does_not_hide_other_routes_or_follow_redirects(transport, problem):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    transport.replies["ide.example.edu", "/readyz"] = problem
    checks = routes.probe(PROFILE, tls_context=context)
    assert [(group, key) for group, flags in checks.items() for key, ok in flags.items() if not ok] == [("https", "api")]
    assert len(transport.calls) == len(transport.closed) == 10
    assert all(ctx is context for _, _, _, ctx in transport.calls[5:])


@pytest.mark.parametrize("issue", ["length", "duplicate", "mime", "transfer", "oversize"])
def test_incomplete_ambiguous_or_oversized_response(issue):
    reply = response(READY)
    if issue == "length":
        reply.headers.replace_header("Content-Length", str(len(READY) + 1))
    elif issue == "duplicate":
        reply.headers["Content-Length"] = str(len(READY))
    elif issue == "mime":
        reply.headers["Content-Type"] = "application/json"
    elif issue == "transfer":
        reply.headers["Transfer-Encoding"] = "chunked"
    else:
        reply = response(READY + b" " * routes.LIMIT)
        del reply.headers["Content-Length"]
    assert routes._read(reply, "web", PROFILE["api_url"]) is False


@pytest.mark.parametrize("raw", [READY, API.replace(b'"1"', b'"2"'), API[:-1] + b',"extra":1}'])
def test_ide_health_cannot_be_substituted_by_another_listener(raw):
    assert routes._read(response(raw), "api_route", PROFILE["api_url"]) is False


@pytest.mark.parametrize("issue", ["csrf", "username", "password", "factor", "action", "no-store", "duplicate",
                                   "session", "Path=/instructor/login", "HttpOnly", "Secure", "Max-Age=600", "SameSite=Strict"])
def test_instructor_entry_requires_full_form_and_private_cookie(issue):
    reply = normal(LOGIN)
    if issue == "no-store":
        del reply.headers["Cache-Control"]
    elif issue == "duplicate":
        reply.headers["Set-Cookie"] = LOGIN_COOKIE
    elif issue == "session":
        reply.headers["Set-Cookie"] = "autograde_instructor_session=unexpected"
    elif issue in LOGIN_COOKIE:
        reply.headers.replace_header("Set-Cookie", LOGIN_COOKIE.replace("; " + issue, ""))
    else:
        reply = response(FORM.replace(issue.encode(), b"absent"), mime="text/html", cookie=LOGIN_COOKIE)
    assert routes._read(reply, "instructor_login", PROFILE["api_url"]) is False


@pytest.mark.parametrize("changes", [
    {"authenticated": True}, {"authenticated": 0}, {"student": {}}, {"courses": [{}]},
    {"csrf": "  "}, {"api_base_url": PROFILE["web_url"]},
])
def test_student_bootstrap_must_be_anonymous_and_use_public_ide_origin(changes):
    assert routes._read(response(bootstrap(**changes), cookie=STUDENT_COOKIE), "student_bootstrap",
                        PROFILE["api_url"]) is False


def test_student_cookie_policy_applies_to_loopback(transport):
    reply = normal(BOOT)
    reply.headers.replace_header("Set-Cookie", STUDENT_COOKIE.replace("Lax", "Strict"))
    transport.replies["127.0.0.1", BOOT] = reply
    flags = routes.probe(PROFILE, tls_context=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    assert flags["internal"]["student_bootstrap"] is False and all(flags["https"].values())
