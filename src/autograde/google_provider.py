"""Server-side Google sign-in and strictly read-only Classroom access.

The portal owns state, session binding and course selection. Nothing in this
module persists a token or accepts an endpoint supplied by the browser.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from functools import partial
import hashlib
import hmac
import json
import re
import time
from urllib.parse import urlencode, urlsplit


_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN = "https://oauth2.googleapis.com/token"
_COURSES = "https://classroom.googleapis.com/v1/courses"
_CLASSROOM_SCOPES = (
    "https://www.googleapis.com/auth/classroom.courses.readonly",
    "https://www.googleapis.com/auth/classroom.rosters.readonly",
    "https://www.googleapis.com/auth/classroom.profile.emails",
)
_TIMEOUT = (3.05, 8)
_MAX_BYTES = 2 * 1024 * 1024
_MAX_PAGES = 100
_MAX_ROWS = 10_000
_ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")
_INVALID = "Google 로그인 정보를 확인할 수 없습니다. 다시 로그인해 주세요."
_DATA_ERROR = "Google Classroom에서 전체 목록을 확인할 수 없습니다. 다시 시도해 주세요."
_PERMISSIONS = "Google Classroom의 수업, 수강생 명단과 이메일 조회 권한을 모두 허용해 주세요."
_MISSING = "Google 연동 모듈이 설치되지 않았습니다. 서버 관리자에게 문의해 주세요."


class GoogleProviderError(RuntimeError):
    """Only fixed, user-safe messages cross this boundary."""


@dataclass(frozen=True, repr=False)
class GoogleIdentity:
    sub: str
    email: str
    access_token: str = field(repr=False, default="")
    email_verified: bool = True
    hd: str | None = None


def _scopes(role, verifier, nonce):
    if (role not in ("student", "teacher") or not isinstance(verifier, str)
            or not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
            or not isinstance(nonce, str) or not nonce or not nonce.isascii()):
        raise GoogleProviderError(_INVALID)
    return ("openid", "email") + (_CLASSROOM_SCOPES if role == "teacher" else ())


def _request(url, **kwargs):
    """No redirects, retries, response bodies or transport details in errors."""
    try:
        import requests
    except ImportError:
        raise GoogleProviderError(_MISSING) from None

    login = url == _TOKEN
    error = _INVALID if login else _DATA_ERROR
    try:
        with requests.request("POST" if login else "GET", url, timeout=_TIMEOUT,
                              allow_redirects=False, stream=True, **kwargs) as response:
            if not login and response.status_code in (401, 403):
                raise GoogleProviderError(_PERMISSIONS)
            if response.status_code != 200:
                raise GoogleProviderError(error)
            body = bytearray()
            for chunk in response.iter_content(65536):
                if len(body) + len(chunk) > _MAX_BYTES:
                    raise GoogleProviderError(error)
                body.extend(chunk)
            data = json.loads(body)
    except requests.RequestException:
        raise GoogleProviderError("Google 서비스에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.") from None
    except (ValueError, RecursionError):
        raise GoogleProviderError(error) from None
    if not isinstance(data, dict) or "error" in data:
        raise GoogleProviderError(error)
    return data


def _email(value, message):
    if (not isinstance(value, str) or len(value) > 254 or not value.isascii()
            or not value.isprintable() or not re.fullmatch(r"[^@\s]+@[^@\s]+", value)):
        raise GoogleProviderError(message)
    return value.lower()


def _verify(token, client_id, nonce):
    try:
        from google.auth.exceptions import GoogleAuthError
        from google.auth.transport.requests import Request
        from google.oauth2.id_token import verify_oauth2_token
    except ImportError:
        raise GoogleProviderError(_MISSING) from None

    if not isinstance(token, str) or not token or len(token) > 16384:
        raise GoogleProviderError(_INVALID)
    # google-auth validates Google's signature, issuer, audience and token lifetime.
    try:
        request = partial(Request(), timeout=_TIMEOUT, allow_redirects=False)
        claims = verify_oauth2_token(token, request, audience=client_id)
    except (GoogleAuthError, ValueError, TypeError, KeyError, AttributeError, OSError, RecursionError):
        raise GoogleProviderError(_INVALID) from None

    sub, received = claims.get("sub"), claims.get("nonce")
    if (not isinstance(sub, str) or not re.fullmatch(r"[!-~]{1,255}", sub)
            or claims.get("azp", client_id) != client_id
            or not isinstance(received, str) or not received.isascii()
            or not hmac.compare_digest(received, nonce) or claims.get("email_verified") is not True):
        raise GoogleProviderError(_INVALID)
    email = _email(claims.get("email"), _INVALID)
    hd = claims.get("hd")
    if hd is not None and (not isinstance(hd, str) or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", hd)):
        raise GoogleProviderError(_INVALID)
    # For third-party mailboxes email_verified may only reflect ownership when
    # the Google account was created. It cannot authorize an email-to-ID link.
    if not email.endswith("@gmail.com") and not hd:
        raise GoogleProviderError("개인 Gmail 또는 Google Workspace 계정으로 로그인해 주세요.")
    return sub, email, hd


def _rows(access_token, key, url, **params):
    if not isinstance(access_token, str) or not re.fullmatch(r"[!-~]{1,8192}", access_token):
        raise GoogleProviderError(_INVALID)
    seen, tokens = set(), set()
    deadline = time.monotonic() + 30
    for _ in range(_MAX_PAGES):
        page = _request(url, headers={"Authorization": f"Bearer {access_token}"},
                        params={"pageSize": 100, **params})
        items = page.get(key, [])  # Google omits empty repeated fields.
        if (page.keys() - {key, "nextPageToken"} or not isinstance(items, list)
                or len(seen) + len(items) > _MAX_ROWS
                or time.monotonic() > deadline):
            raise GoogleProviderError(_DATA_ERROR)
        for row in items:
            identifier = row.get("id" if key == "courses" else "userId") if isinstance(row, dict) else None
            if not isinstance(identifier, str) or not _ID.fullmatch(identifier) or identifier in seen:
                raise GoogleProviderError(_DATA_ERROR)
            seen.add(identifier)
            yield identifier, row
        token = page.get("nextPageToken", "")
        if token == "":
            return
        if not isinstance(token, str) or len(token) > 4096 or token in tokens:
            raise GoogleProviderError(_DATA_ERROR)
        tokens.add(token)
        params["pageToken"] = token
    raise GoogleProviderError(_DATA_ERROR)


@dataclass(frozen=True)
class GoogleProvider:
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str

    def __post_init__(self):
        try:
            uri = urlsplit(self.redirect_uri)
            local = uri.scheme == "http" and uri.hostname in ("127.0.0.1", "localhost", "::1")
            if (not self.client_id or not self.client_secret or not uri.hostname or uri.username is not None
                    or uri.fragment or (uri.scheme != "https" and not local)):
                raise ValueError
        except ValueError:
            raise GoogleProviderError("Google 로그인 서버 설정을 확인해 주세요.") from None

    def authorization_url(self, *, role: str, state: str, nonce: str, verifier: str) -> str:
        scopes = _scopes(role, verifier, nonce)
        if not state:
            raise GoogleProviderError(_INVALID)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return _AUTH + "?" + urlencode({
            "client_id": self.client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
            "scope": " ".join(scopes), "state": state, "nonce": nonce,
            "code_challenge": challenge, "code_challenge_method": "S256",
            "access_type": "online", "prompt": "select_account", "include_granted_scopes": "false",
        })

    def exchange(self, *, code: str, nonce: str, verifier: str, role: str) -> GoogleIdentity:
        _scopes(role, verifier, nonce)
        if not isinstance(code, str) or not 1 <= len(code) <= 4096:
            raise GoogleProviderError(_INVALID)
        data = _request(_TOKEN, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri, "code": code, "code_verifier": verifier,
            "grant_type": "authorization_code",
        })
        sub, email, hd = _verify(data.get("id_token"), self.client_id, nonce)
        token = ""
        if role == "teacher":
            token, scopes = data.get("access_token"), data.get("scope")
            if (not isinstance(scopes, str) or not set(_CLASSROOM_SCOPES).issubset(scopes.split())
                    or not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,8192}", token)
                    or str(data.get("token_type")).lower() != "bearer"):
                raise GoogleProviderError(_PERMISSIONS)
        return GoogleIdentity(sub, email, token, hd=hd)

    def courses(self, access_token: str) -> list[dict]:
        courses = []
        for identifier, row in _rows(access_token, "courses", _COURSES, teacherId="me",
                                     courseStates="ACTIVE", fields="nextPageToken,courses(id,name,section,courseState)"):
            name, section = row.get("name"), row.get("section", "")
            if (row.get("courseState") != "ACTIVE" or not isinstance(name, str) or not name.strip()
                    or len(name) > 750 or not isinstance(section, str) or len(section) > 2800):
                raise GoogleProviderError(_DATA_ERROR)
            courses.append({"id": identifier, "name": name, "section": section})
        return courses

    def students(self, access_token: str, course_id: str) -> list[dict]:
        if not isinstance(course_id, str) or not _ID.fullmatch(course_id):
            raise GoogleProviderError(_DATA_ERROR)
        students, emails = [], set()
        for identifier, row in _rows(access_token, "students", f"{_COURSES}/{course_id}/students",
                                     fields="nextPageToken,students(userId,profile(emailAddress))"):
            profile = row.get("profile")
            if not isinstance(profile, dict) or not profile.get("emailAddress"):
                raise GoogleProviderError("수강생 이메일을 확인할 수 없습니다. Classroom 이메일 조회 권한을 확인해 주세요.")
            email = _email(profile["emailAddress"], _DATA_ERROR)
            if email in emails:
                raise GoogleProviderError(_DATA_ERROR)
            emails.add(email)
            students.append({"id": identifier, "email": email})
        return students
