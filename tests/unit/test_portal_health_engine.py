"""Replay portal response bytes without opening a socket, importing a site or using student data."""
from email.message import Message
from hashlib import sha256
import http.client
import json
import ssl
from types import SimpleNamespace

import pytest

from scripts.portal_health import engine


LOCAL = "http://127.0.0.1:18082"
PUBLIC = "https://room.invalid:20010"
SECRET = "private-test-marker"
HEALTH, FACULTY, STUDENT = "/app/healthz", "/app", "/app/student"
STATIC = "/app/_next/static/"
CSS, JS, STUDENT_JS = (STATIC + suffix for suffix in ("css/main.css", "chunks/shared.js", "chunks/student.js"))
BODY = b'{"ok":true,"service":"autograde-instructor-web","contract_version":"1"}'
PHASES = ("before", "https", "after")
OK = {"health": "ok", "instructor": "ok", "student": "ok"}


def shell(student=False, script=None, extra=""):
    role = "학생" if student else "교수자"
    script = script or (STUDENT_JS if student else JS)
    return (f'<title>{role} 포털 | Autograde</title><link rel="stylesheet" href="{CSS}">'
            f'<script src="{script}"></script>{extra}').encode()


def response(body, mime="text/html", status=200, headers=()):
    fields = Message()
    if mime is not None:
        fields["Content-Type"] = mime
    fields["Set-Cookie"] = "private=" + SECRET
    for name, value in headers:
        fields[name] = value
    return status, fields, body


@pytest.fixture
def site(monkeypatch, capsys):
    tls = SimpleNamespace(check_hostname=True, verify_mode=ssl.CERT_REQUIRED)
    replies = {
        HEALTH: response(BODY, "application/json"),
        FACULTY: response(shell()), STUDENT: response(shell(True)),
        CSS: response(b"body{}", "text/css"), JS: response(b"1;", "application/javascript"),
        STUDENT_JS: response(SECRET.encode(), "text/javascript"),
    }
    overrides, requests, closed, reads = {}, [], [], []
    phases = iter(PHASES)
    phase = None

    class Connection:
        def __init__(self, host, port, *, timeout, context=None):
            assert timeout == 5
            self.external = host != "127.0.0.1"
            if self.external:
                assert (host, port) == ("room.invalid", 20010) and context is tls
            else:
                assert port == 18082 and context is None

        def request(self, method, path, *, headers):
            nonlocal phase
            assert method == "GET" and headers == {"Accept-Encoding": "identity"}
            if path == HEALTH:
                phase = next(phases)
            assert self.external == (phase == "https")
            self.key = phase, path
            requests.append(self.key)

        def getresponse(self):
            item = overrides.get(self.key, replies.get(self.key[1]))
            assert item is not None, "unexpected route"
            if isinstance(item, Exception):
                raise item
            self.status, self.headers, self.data = item
            return self

        def read(self, limit):
            reads.append(self.key)
            path = self.key[1]
            assert limit == 1 + (65536 if path == HEALTH else 2 << 20 if path.startswith(STATIC) else 512 << 10)
            return self.data[:limit]

        def close(self):
            closed.append(self.key)

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(http.client, "HTTPSConnection", Connection)

    def inspect(*, installed=False):
        def digest(path):
            return sha256(replies[path][2]).hexdigest() if path in replies else None

        result = engine.inspect_portal(LOCAL, PUBLIC, tls_context=tls, installed_digest=digest if installed else None)
        assert list(result["rounds"]) == list(PHASES)
        assert all(set(row) == OK.keys() for row in result["rounds"].values())
        assert result["ok"] is (result["code"] == "ok")
        output = json.dumps(result) + str(capsys.readouterr())
        assert all(s not in output for s in (LOCAL, "room.invalid", SECRET, STATIC, digest(STUDENT_JS)))
        return result

    yield SimpleNamespace(inspect=inspect, change=overrides, requests=requests, reads=reads)
    assert closed == requests


def test_three_rounds_share_assets_only_within_one_round(site):
    assert site.inspect(installed=True) == dict(ok=True, code="ok", rounds=dict.fromkeys(PHASES, OK))
    assert site.requests == [(phase, path) for phase in PHASES for path in (HEALTH, FACULTY, CSS, JS, STUDENT, STUDENT_JS)]


@pytest.mark.parametrize("installed", [False, True])
@pytest.mark.parametrize("path,mime,reason", [(CSS, "text/css", "css_mismatch"), (STUDENT_JS, "text/javascript", "js_mismatch")])
def test_stale_https_bytes_identify_the_affected_roles(site, installed, path, mime, reason):
    site.change["https", path] = response(b"changed", mime)
    result = site.inspect(installed=installed)
    assert result["code"] == "https"
    assert result["rounds"] == dict(before=OK, after=OK, https=dict(
        OK, instructor=reason if path == CSS else "ok", student=reason))
    assert site.requests.count(("https", path)) == 1


def test_same_stale_file_in_all_rounds_is_still_an_installation_problem(site):
    for stage in PHASES:
        site.change[stage, JS] = response(b"stale", "text/javascript")
    result = site.inspect(installed=True)
    assert result["code"] == "internal"
    assert all(row == dict(OK, instructor="js_mismatch") for row in result["rounds"].values())


@pytest.mark.parametrize("phase,code", [("https", "https"), ("after", "unstable")])
def test_replaced_asset_names_change_the_verdict_even_when_content_is_identical(site, phase, code):
    other = STATIC + "chunks/second.js"
    site.change[phase, STUDENT] = response(shell(True, other))
    site.change[phase, other] = response(SECRET.encode(), "text/javascript")
    result = site.inspect()
    assert result["code"] == code
    assert result["rounds"][phase] == dict(OK, student="assets_mismatch")


@pytest.mark.parametrize("phase,reason", [("before", "connection"), ("after", "connection"), ("after", "js_mismatch")])
def test_origin_loss_recovery_or_rebuild_takes_precedence_over_proxy_failures(site, phase, reason):
    site.change["https", CSS] = response(b"", status=404)
    if reason == "connection":
        site.change[phase, STUDENT] = ConnectionRefusedError(SECRET)
    else:
        site.change[phase, STUDENT_JS] = response(b"changed", "text/javascript")
    result = site.inspect()
    assert result["code"] == "unstable"
    assert result["rounds"][phase] == dict(OK, student=reason)
    assert result["rounds"]["https"]["student"] == "css_http_404"


@pytest.mark.parametrize("body,reason", [
    (b"\xff", "malformed_html"), (shell(), "title"), (shell(True) + b"<title>other</title>", "title"),
    (shell(True, extra='<base href="/">'), "unexpected_base"),
    (shell(True, script="https://outside.invalid/chunk.js"), "js_invalid_path"),
    (shell(True, script=STATIC + "chunk.js?key=" + SECRET), "js_invalid_path"),
    (shell(True, script=STATIC + "../other.js"), "js_invalid_path"),
    (shell(True, script=STATIC + "a" * 512 + ".js"), "js_invalid_path"),
    (shell(True, script=CSS), "js_invalid_path"),
    (shell(True).replace(b'src=', b'src="ignored" src='), "js_invalid_path"),
    (shell(True).replace(b'rel="stylesheet"', b'rel="preload" as="style"'), "css_missing"),
    (shell(True).replace(b'<script src=', b'<link rel="preload" as="script" href='), "js_missing"),
])
def test_unsupported_student_page_never_requests_its_assets(site, body, reason):
    site.change["https", STUDENT] = response(body)
    result = site.inspect()
    assert result["rounds"]["https"] == dict(OK, student=reason)
    assert [path for area, path in site.requests if area == "https"] == [HEALTH, FACULTY, CSS, JS, STUDENT]


@pytest.mark.parametrize("extra,expected,maximum", [(29, "ok", 32), (30, "too_many_assets", 32), (31, "too_many_assets", 2)])
def test_asset_budget_per_page_and_for_both_roles(site, extra, expected, maximum):
    paths = [STATIC + f"chunk-{i}.js" for i in range(extra)]
    for path in paths:
        site.change["https", path] = response(b"1;", "text/javascript")
    links = "".join(f'<script src="{path}"></script>' for path in paths)
    for stage in PHASES:
        site.change[stage, STUDENT] = response(shell(True, extra=links))
        for path in paths:
            site.change[stage, path] = site.change["https", path]
    result = site.inspect()
    assert all(r == dict(OK, student=expected) for r in result["rounds"].values())
    assert sum(p.startswith(STATIC) for area, p in site.requests if area == "https") == maximum


@pytest.mark.parametrize("body", [b"[]", b"\xff", BODY.replace(b"true", b"1"),
                                  BODY.replace(b'"1"', b"1"), BODY.replace(b"true", b'false,"ok":true'),
                                  BODY.replace(b"autograde-instructor-web", b"other")])
def test_service_contract_must_be_unambiguous(site, body):
    site.change["https", HEALTH] = response(body, "application/json")
    assert site.inspect()["rounds"]["https"] == dict(OK, health="health_response")


@pytest.mark.parametrize("path,role,reason", [(HEALTH, "health", "http_302"), (FACULTY, "instructor", "http_302"),
                                            (STUDENT_JS, "student", "js_http_302")])
def test_redirect_is_reported_without_reading_or_following_it(site, path, role, reason):
    key = "https", path
    site.change[key] = response(b"", status=302, headers=[("Location", PUBLIC + "/" + SECRET)])
    assert site.inspect()["rounds"]["https"] == {**OK, role: reason}
    assert key not in site.reads


@pytest.mark.parametrize("path,reply,role,reason", [
    (HEALTH, response(b"x" * 65537), "health", "size"),
    (FACULTY, response(b"x" * ((512 << 10) + 1)), "instructor", "size"),
    (STUDENT_JS, response(b"x" * ((2 << 20) + 1)), "student", "js_size"),
    (STUDENT_JS, response(b"\xef\xbb\xbf <html>", "application/javascript"), "student", "js_html"),
    (STUDENT_JS, response(b"\t ", "text/javascript"), "student", "js_empty"),
    (STUDENT_JS, response(b"1;"), "student", "js_content_type"),
    (STUDENT, response(shell(True), None), "student", "content_type"),
    (STUDENT, response(shell(True), headers=[("Content-Type", "text/html")]), "student", "content_type"),
    (STUDENT, response(shell(True), headers=[("Content-Length", "1")]), "student", "size"),
    (STUDENT, TimeoutError(SECRET), "student", "timeout"),
    (STUDENT_JS, ssl.SSLError(SECRET), "student", "js_tls"),
    (FACULTY, http.client.HTTPException(SECRET), "instructor", "connection"),
])
def test_bounded_responses_closed_and_reported_without_private_data(site, path, reply, role, reason):
    site.change["https", path] = reply
    assert site.inspect()["rounds"]["https"] == {**OK, role: reason}


@pytest.mark.parametrize("other", [("Content-Length", "0"), ("Transfer-Encoding", "chunked")])
def test_ambiguous_framing_is_rejected_before_reading_the_body(site, other):
    key = "https", HEALTH
    site.change[key] = response(BODY, "application/json", headers=[("Content-Length", str(len(BODY))), other])
    assert site.inspect()["rounds"]["https"]["health"] == "size"
    assert key not in site.reads


@pytest.mark.parametrize("origin,external,hostname,verify", [
    ("http://localhost:18082", PUBLIC, True, ssl.CERT_REQUIRED),
    (LOCAL, PUBLIC + "/path", True, ssl.CERT_REQUIRED),
    (LOCAL, "http://room.invalid", True, ssl.CERT_REQUIRED),
    (LOCAL, PUBLIC, False, ssl.CERT_REQUIRED),
    (LOCAL, PUBLIC, True, ssl.CERT_NONE),
])
def test_ambiguous_origin_or_unverified_tls_never_contacts_a_service(site, origin, external, hostname, verify):
    with pytest.raises(ValueError):
        engine.inspect_portal(origin, external, tls_context=SimpleNamespace(check_hostname=hostname, verify_mode=verify))
    assert site.requests == []
