"""OAuth and Classroom contract tests. No developer credentials or network."""
from datetime import datetime, timedelta, timezone
import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from autograde import google_provider as gp

VERIFIER = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
FLOW = {"nonce": "oidc-nonce", "verifier": VERIFIER}
PROVIDER = gp.GoogleProvider("client-id", "secret-value", "https://portal.example/google/callback")
CLASSROOM = "https://classroom.googleapis.com/v1/courses"
SCOPES = {"https://www.googleapis.com/auth/classroom." + name
          for name in ("courses.readonly", "rosters.readonly", "profile.emails")}


def test_google_signin_and_classroom_use_separate_scopes_and_pkce():
    for role in ("student", "teacher"):
        url = PROVIDER.authorization_url(role=role, state="session-state", **FLOW)
        assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert VERIFIER not in url and "secret-value" not in url + repr(PROVIDER)
        params = parse_qs(urlsplit(url).query, strict_parsing=True)
        expected = {"openid", "email"} | (SCOPES if role == "teacher" else set())
        assert set(params["scope"][0].split()) == expected
        assert params["include_granted_scopes"] == ["false"]
        assert params["access_type"] == ["online"]
        assert params["state"] == ["session-state"]
        assert params["nonce"] == [FLOW["nonce"]]
        assert params["code_challenge_method"] == ["S256"]
        assert params["code_challenge"] == ["E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"]


def test_untrusted_input_never_reaches_google():
    with pytest.raises(gp.GoogleProviderError):
        gp.GoogleProvider("id", "secret", "http://portal.example/return")
    for changes in ({"role": "admin"}, {"state": ""}, {"verifier": "short"}, {"nonce": ""}):
        with pytest.raises(gp.GoogleProviderError):
            PROVIDER.authorization_url(**({"role": "student", "state": "ok", **FLOW} | changes))
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.students("token", "../another/path")
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.courses("bad\ntoken")


@pytest.fixture
def http(monkeypatch):
    requests = pytest.importorskip("requests")
    calls, replies = [], []

    def request(self, method, url, **kwargs):
        calls.append((method, url, kwargs))
        assert kwargs["allow_redirects"] is False and kwargs["timeout"] == gp._TIMEOUT
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        status, data = reply if isinstance(reply, tuple) else (200, reply)
        response = requests.Response()
        response.status_code = status
        response._content = data if isinstance(data, bytes) else json.dumps(data).encode()
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    return calls, replies


@pytest.fixture(scope="module")
def issuer():
    """Real SDK signature/issuer/expiry validation against a synthetic test certificate."""
    pytest.importorskip("google.oauth2.id_token")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test.example")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(private.public_key()).serial_number(1)
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
            .sign(private, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode())

    def sign(**changes):
        now = int(time.time())
        payload = {"sub": "12345", "iss": "https://accounts.google.com", "aud": "client-id",
                   "email": "Learner@Gmail.com", "email_verified": True, "nonce": FLOW["nonce"],
                   "iat": now - 10, "exp": now + 600, **changes}
        token = jwt.encode(crypt.RSASigner(private, key_id="test"), payload).decode()
        return ({"id_token": token, "token_type": "Bearer", "scope": " ".join(SCOPES),
                 "access_token": "private-access", "refresh_token": "never-persist"},
                {"test": cert})

    return sign


@pytest.mark.parametrize("role", ["student", "teacher"])
def test_token_exchange_and_verified_identity(http, issuer, role):
    calls, replies = http
    claims = {"hd": "school.example", "email": "teacher@school.example"} if role == "teacher" else {}
    replies.extend(issuer(**claims))
    identity = PROVIDER.exchange(role=role, code="code-value", **FLOW)
    assert identity.sub == "12345" and identity.email_verified
    assert identity.email == claims.get("email", "learner@gmail.com") and identity.hd == claims.get("hd")
    assert identity.access_token == ("private-access" if role == "teacher" else "")
    assert "private-access" not in repr(identity) and not hasattr(identity, "refresh_token")
    assert calls[0][:2] == ("POST", "https://oauth2.googleapis.com/token")
    assert calls[0][2]["data"] == {"code": "code-value", "client_id": "client-id",
                                    "client_secret": "secret-value", "redirect_uri": PROVIDER.redirect_uri,
                                    "code_verifier": VERIFIER, "grant_type": "authorization_code"}
    assert calls[1][:2] == ("GET", "https://www.googleapis.com/oauth2/v1/certs")


@pytest.mark.parametrize("change", [
    {"nonce": "wrong"}, {"sub": ""}, {"email_verified": False}, {"email_verified": "true"},
    {"email": "learner@external.example"}, {"hd": " "}, {"iss": "https://another.example"},
    {"aud": "other-app"}, {"azp": "other-app"}, {"exp": 123}, {"iat": 4102444800},
])
def test_signed_but_ineligible_google_identity_is_refused(http, issuer, change):
    http[1].extend(issuer(**change))
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.exchange(role="student", code="code-value", **FLOW)


def test_unverified_signature_and_partial_grant_are_refused(http, issuer):
    token, cert = issuer()
    http[1].extend([token, {"unrelated-key": cert["test"]}])
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.exchange(role="teacher", code="code-value", **FLOW)
    http[1].extend([{**token, "scope": "openid email"}, cert])
    with pytest.raises(gp.GoogleProviderError, match="권한"):
        PROVIDER.exchange(role="teacher", code="code-value", **FLOW)


def test_active_teacher_courses_and_students_are_fully_paginated(http):
    calls, replies = http
    replies.extend([
        {"courses": [{"id": "1", "courseState": "ACTIVE", "name": "기초"}], "nextPageToken": "t1"},
        {"courses": [{"id": "2", "courseState": "ACTIVE", "name": "심화", "section": "A"}]},
        {"students": [{"userId": "3", "profile": {"emailAddress": "A@gmail.com"}}], "nextPageToken": "t2"},
        {"students": [{"userId": "4", "profile": {"emailAddress": "b@gmail.com"}}]},
    ])
    assert PROVIDER.courses("private-access") == [
        {"id": "1", "name": "기초", "section": ""}, {"id": "2", "name": "심화", "section": "A"}]
    assert PROVIDER.students("private-access", "1") == [
        {"id": "3", "email": "a@gmail.com"}, {"id": "4", "email": "b@gmail.com"}]
    assert [kw["params"].get("pageToken") for _, _, kw in calls] == [None, "t1", None, "t2"]
    for index, (method, url, kwargs) in enumerate(calls):
        assert method == "GET" and url == (CLASSROOM if index < 2 else CLASSROOM + "/1/students")
        assert kwargs["headers"] == {"Authorization": "Bearer private-access"}
        if index < 2:
            assert kwargs["params"]["teacherId"] == "me" and kwargs["params"]["courseStates"] == "ACTIVE"


@pytest.mark.parametrize("bad_page", [
    {"students": [{"userId": "2", "profile": {}}]}, {"nextPageToken": "repeated"},
    {"students": [{"userId": "1", "profile": {"emailAddress": "other@gmail.com"}}]},
    {"students": [{"userId": "2", "profile": {"emailAddress": "A@gmail.com"}}]},
    (403, {"error": "private-access"}), (302, {}), b"not json", {"students": None},
    {"unrelated": "must not be treated as an empty final page"},
])
def test_malformed_or_incomplete_roster_never_returns_partial_results(http, bad_page):
    http[1].extend([{"students": [{"userId": "1", "profile": {"emailAddress": "a@gmail.com"}}],
                     "nextPageToken": "repeated"}, bad_page])
    with pytest.raises(gp.GoogleProviderError) as error:
        PROVIDER.students("private-access", "1")
    assert "private-access" not in str(error.value)


def test_page_byte_and_time_limits_fail_closed(http, monkeypatch):
    import requests

    calls, replies = http
    monkeypatch.setattr(gp, "_MAX_PAGES", 1)
    monkeypatch.setattr(gp, "_MAX_BYTES", 128)
    replies.extend([{"nextPageToken": "t"}, b" " * 128 + b"{}", requests.Timeout("secret-value")])
    for _ in range(3):
        with pytest.raises(gp.GoogleProviderError) as error:
            PROVIDER.courses("access")
        assert "secret-value" not in str(error.value)
    assert len(calls) == 3


def test_empty_roster_distinguished_from_row_limit_and_slow_response(http, monkeypatch):
    from types import SimpleNamespace

    replies = http[1]
    replies.extend([{}, {"students": [{"userId": "1", "profile": {"emailAddress": "a@gmail.com"}}]}, {}])
    assert PROVIDER.students("access", "1") == []
    monkeypatch.setattr(gp, "_MAX_ROWS", 0)
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.students("access", "1")
    monkeypatch.setattr(gp, "time", SimpleNamespace(monotonic=iter((1, 32)).__next__))
    with pytest.raises(gp.GoogleProviderError):
        PROVIDER.students("access", "1")
