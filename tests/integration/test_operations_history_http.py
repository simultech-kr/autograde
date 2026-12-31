"""Readiness history belongs to completed administrator checks, never to page views."""
import json
import threading

from autograde.instructor_sessions import COOKIE, MAX_AGE
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness, COOLDOWN_SECONDS, FRESH_SECONDS
from test_course_portal import request
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import AUTH, WEB, setup
from test_operations_browser import operations_http
from test_operations_readiness_http import (
    PAGE, PRIVATE_API, PRIVATE_ERROR, PRIVATE_WEB, START, await_complete, form_fields,
)
from test_operations_seats_http import signed_browser_http


HISTORY = START + "/history"
DOWNLOAD = HISTORY + ".txt"


def _get(server, session, path=HISTORY):
    status, headers, body = request(server, path, cookie=session)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    if path == DOWNLOAD:
        assert headers["Content-Type"].startswith("text/plain")
        assert headers["Content-Disposition"].startswith("attachment;")
        assert b"http://" not in body and b"https://" not in body
    else:
        assert headers["Content-Type"].startswith("text/html")
        assert "수업 준비 점검 이력".encode() in body
        assert f'data-parent-link href="{PAGE}"'.encode() in body
    return body.decode()


def _start(server, session, fields, *, accepted=True):
    status, headers, _ = request(server, START, method="POST", cookie=session, origin=WEB, data=fields)
    assert status == 303
    assert headers["Location"] == PAGE + ("#classroom-readiness" if accepted else "#readiness-not-started")


def _board(server, session):
    status, _, body = request(server, PAGE + "/status", cookie=session)
    assert status == 200
    board = json.loads(body)
    assert "[next.timeout]" not in board["overview"]["support_text"]
    return board["readiness"]


def test_finished_run_survives_closing_the_tab_expiry_and_recheck(operations_http, capsys):
    server, web, _, session, seat_secret = operations_http
    entered, release = threading.Event(), threading.Event()
    attempts = []
    now = 0

    def probe(url, expected, *, timeout):
        if url.startswith("http:"):
            attempts.append(threading.current_thread())
            entered.set()
            if not release.wait(5):
                raise TimeoutError
            if not now:
                return dict(code="timeout", url=url, body=PRIVATE_ERROR)
        return dict(state="ok", code="ok", http_status=200)

    def portal(*_):
        result = dict.fromkeys(CHECKS, "ok")
        if not now:
            result.update(javascript="timeout", student_bootstrap=PRIVATE_ERROR)
        return result

    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, clock=lambda: now,
        probe=probe, portal_probe=portal)
    fields = form_fields(server, session)
    assert f'href="{HISTORY}"'.encode() in request(server, PAGE, cookie=session)[2]
    assert not attempts
    try:
        _start(server, session, fields)
        assert entered.wait(2)
        _start(server, session, fields, accepted=False)
        assert "next.timeout" not in _get(server, session)
    finally:
        release.set()
    # No status request or active browser tab at completion. The original
    # observation has already expired when the operator returns.
    attempts[0].join(3)
    assert not attempts[0].is_alive()
    now += FRESH_SECONDS + 1
    event, = [json.loads(line) for line in capsys.readouterr().err.splitlines()
              if "readiness_completed" in line]
    assert event["event"] == "readiness_completed" and "timeout" in str(event)
    report = _get(server, session)
    assert f'href="{DOWNLOAD}"' in report
    first = _get(server, session, DOWNLOAD)
    assert first == _get(server, session, DOWNLOAD)
    for reason in ("[next.timeout]", "[portal.javascript.timeout]", "[portal.student_bootstrap.invalid_response]"):
        assert first.count(reason) == 1
    for private in (PRIVATE_ERROR, "private-web.invalid", "private-api.invalid", "127.0.0.1",
                    str(web.operations.paths.root), "private-seat", "private seat label", seat_secret,
                    session.split("=", 1)[1], fields["csrf"]):
        assert private not in first and private not in str(event)
    assert _board(server, session)["stale"] is True
    _start(server, session, fields)
    assert await_complete(server, session)["checks"][0]["state"] == "ok"
    assert _board(server, session)["stale"] is False
    second = _get(server, session, DOWNLOAD)
    assert second != first and second.count("[next.timeout]") == 1
    assert len(attempts) == 2


def test_history_keeps_only_ten_completed_checks_newest_first(operations_http):
    server, web, _, session, _ = operations_http
    codes = ["timeout", "connection_refused"] + ["dns_error"] * 9
    index = 0

    def probe(url, expected, *, timeout):
        if url.startswith("http:"):
            return dict(state="error", code=codes[index])
        return dict(state="ok", code="ok", http_status=200)

    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=probe,
        clock=lambda: index * (COOLDOWN_SECONDS + 1))
    fields = form_fields(server, session)
    for index in range(len(codes)):
        _start(server, session, fields)
        await_complete(server, session)
    text = _get(server, session, DOWNLOAD)
    assert "[next.timeout]" not in text
    assert text.count("[next.dns_error]") == 9 and text.count("[next.connection_refused]") == 1
    assert text.rindex("[next.dns_error]") < text.index("[next.connection_refused]")


def test_history_and_export_are_read_only_and_require_current_personal_admin(operations_http, monkeypatch):
    server, web, identities, session, _ = operations_http
    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=lambda *a, **kw: dict(code="timeout"))
    fields = form_fields(server, session)
    _start(server, session, fields)
    await_complete(server, session)
    before = _get(server, session, DOWNLOAD)
    assert "[next.timeout]" in before
    for path in (HISTORY, DOWNLOAD):
        assert request(server, path, method="POST", origin=WEB, data=fields, cookie=session)[0] == 405
        assert request(server, path + "?student=private", cookie=session)[0] == 400
    assert _get(server, session, DOWNLOAD) == before
    for username in ("teacher", "reader"):
        cookie = f"{COOKIE}={identities.browser.login(username, PASSWORD)[0]}"
        for path in (HISTORY, DOWNLOAD):
            status, _, body = request(server, path, cookie=cookie)
            assert status == 403 and b"next.timeout" not in body
    later = identities.browser.clock() + MAX_AGE + 1
    monkeypatch.setattr(identities.browser, "clock", lambda: later)
    for cookie in (None, session):
        for path in (HISTORY, DOWNLOAD):
            status, headers, body = request(server, path, cookie=cookie)
            assert status in (303, 401) and "Content-Disposition" not in headers
            assert b"next.timeout" not in body


def test_shared_operator_cannot_browse_or_download_history(signed_browser_http):
    server, session = signed_browser_http
    status, _, page = request(server, PAGE, cookie=session, authorization=AUTH)
    assert status == 200 and f'href="{HISTORY}"'.encode() not in page
    for path in (HISTORY, DOWNLOAD):
        status, headers, _ = request(server, path, cookie=session, authorization=AUTH)
        assert status == 403 and "Content-Disposition" not in headers
