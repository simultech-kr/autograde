"""The course board is an aggregate-only, session-bound instructor display over actual HTTP."""
from base64 import b64encode
from hashlib import sha256
import json
import re

import pytest

from autograde.instructor_sessions import IDLE_AGE
from test_assignment_participation import NOW, enrolled, submit
from test_course_portal import cookie, request
from test_instructor_browser_auth import browser_http, login
from test_instructor_upload_http import http_setup
from test_instructor_ux import release
from test_instructor_web import AUTH, BASE, WEB, setup

__all__ = ["browser_http", "http_setup", "setup"]

OTHER = BASE.replace("come2201", "come3105")
STATUS = "/instructor/session/status"
LIVE = "/overview/live"
BOARD = "?view=board"


def live(server, session, *, base=BASE, query="", status=200, **kwargs):
    code, headers, body = request(server, base + LIVE + query, cookie=session, **kwargs)
    assert code == status
    assert "Set-Cookie" not in headers and "Location" not in headers
    assert headers["Content-Type"].startswith("application/json")
    assert headers["Cache-Control"] == "no-store" and headers["X-Content-Type-Options"] == "nosniff"
    doc = json.loads(body)
    if status == 200:
        assert doc["course"] == base.split("/")[2]
        assert doc["scope"]
    else:
        assert "error" in doc and "scope" not in doc and "course" not in doc
        assert b"CLI" not in body and b"cli_one" not in body
    return doc


def page_scope(server, session, *, base=BASE, assignment=None, **kwargs):
    query = "&assignment_id=" + assignment if assignment else ""
    code, headers, body = request(server, base + BOARD + query, cookie=session, **kwargs)
    assert code == 200
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Type"].startswith("text/html")
    assert b"data-course-board" in body
    scope, = re.findall(rb'data-board-scope="([^"]+)"', body)
    assert all(v not in body for v in (b"CLI <Lab>", b"private-student-014", b"private-receipt"))
    script, = re.findall(rb"<script data-instructor-course-board>(.*?)</script>", body, re.S)
    policy = headers["Content-Security-Policy"]
    script_policy, = [v.strip() for v in policy.split(";") if v.strip().startswith("script-src ")]
    digest = b64encode(sha256(script).digest()).decode()
    assert f"'sha256-{digest}'" in script_policy
    assert "'unsafe-inline'" not in script_policy and "'unsafe-eval'" not in script_policy
    assert "connect-src 'self'" in policy
    assert re.fullmatch(rb"[0-9a-f]{64}", scope)
    return scope.decode()


@pytest.mark.parametrize("username", ["teacher", "reader"])
def test_owner_and_read_only_viewers_see_only_scoped_aggregates(browser_http, username):
    server, web, identities = browser_http
    state = web.courses.state
    release(state, at=NOW)
    student, token = enrolled(state, "private-student-014")
    receipt = submit(state, token, "cli_one", "private-receipt")
    session = cookie(login(server, username)[1])
    scope = page_scope(server, session)
    doc = live(server, session)
    assert doc["scope"] == scope
    assert set(doc) == {"schema", "scope", "course", "selected", "total", "rows", "as_of"}
    assert doc["total"] == 1 and doc["selected"] is None
    row, = doc["rows"]
    assert set(row) == {"assignment", "title", "due", "enrolled", "accepted", "submitted",
                        "published", "resubmitted", "waiting", "errors"}
    assert row["title"] == "CLI <Lab>" and row["assignment"] == "cli_one"
    assert row["enrolled"] == row["submitted"] == row["waiting"] == 1
    assert row["published"] == row["errors"] == row["resubmitted"] == 0
    secret = session.split("=", 1)[1]
    internal = identities.browser.session(secret, touch=False)
    assert all(value not in json.dumps(doc) for value in (
        secret, internal["csrf"], internal["sid"], internal["principal"].user_id,
        student.student_key, receipt.submission_id, "private-receipt",
        "/synthetic", "source_digest", "student_key", "student_id", "submission_id"))
    assert b"data-instructor-course-board" not in request(server, BASE, cookie=session)[2]
    live(server, session, base=OTHER, status=404)
    code, _, denied = request(server, OTHER + BOARD, cookie=session)
    assert code == 404 and b"data-board-scope=" not in denied


def test_each_login_course_and_assignment_get_a_distinct_board_scope(browser_http):
    server, web, identities = browser_http
    identities.set_grant("teacher", "come3105", allowed=True)
    release(web.courses.state)
    release(web.courses.state, course="come3105", assignment_id="foreign")
    old = cookie(login(server)[1])
    new = cookie(login(server)[1])
    scopes = set()
    for session, base, assignment in ((old, BASE, None), (new, BASE, None),
                                      (new, OTHER, None), (new, BASE, "cli_one")):
        scope = page_scope(server, session, base=base, assignment=assignment)
        query = "?assignment_id=" + assignment if assignment else ""
        assert live(server, session, base=base, query=query)["scope"] == scope
        scopes.add(scope)
    assert len(scopes) == 4
    # An assignment from another section cannot fall back to that section or the first open task.
    empty = live(server, new, query="?assignment_id=foreign")
    assert empty["selected"] == "foreign" and empty["total"] == 0 and empty["rows"] == []


def test_poll_does_not_extend_idle_session_and_expired_poll_never_redirects(browser_http, monkeypatch):
    server, _, identities = browser_http
    clock = [1_800_000_000.0]
    monkeypatch.setattr(identities.browser, "clock", lambda: clock[0])
    session = cookie(login(server)[1])
    scope = page_scope(server, session)
    clock[0] += IDLE_AGE - 2
    assert live(server, session)["scope"] == scope
    assert json.loads(request(server, STATUS, cookie=session)[2])["remaining_seconds"] == 2
    clock[0] += 2
    live(server, session, status=401)


def test_password_only_admin_missing_login_and_revoked_grants_do_not_redirect(browser_http):
    server, _, identities = browser_http
    live(server, None, status=401)
    live(server, None, authorization=AUTH, status=401)
    restricted = cookie(login(server, "owner")[1])
    assert live(server, restricted, status=403)["error"]["code"] == "instructor_mfa_enrollment_required"
    session = cookie(login(server)[1])
    live(server, session)
    identities.set_grant("teacher", "come2201", allowed=False)
    live(server, session, status=401)
    live(server, cookie(login(server)[1]), status=404)


def test_grant_lost_during_query_never_returns_the_snapshot(browser_http, monkeypatch):
    server, web, identities = browser_http
    release(web.courses.state)
    session = cookie(login(server)[1])
    query = web.catalog.course_overview

    def revoke_on_read(*args, **kwargs):
        result = query(*args, **kwargs)
        identities.set_grant("teacher", "come2201", allowed=False)
        return result

    monkeypatch.setattr(web.catalog, "course_overview", revoke_on_read)
    live(server, session, status=401)


def test_live_reads_reject_untrusted_selectors_and_cannot_modify_course(browser_http):
    server, web, _ = browser_http
    session = cookie(login(server)[1])
    before = web.courses.get_course("come2201")
    for query in ("?student_id=needle", "?assignment_id=..%2Fsecret", "?assignment_id=a&assignment_id=b",
                  "?assignment_id=", "?assignment_id=" + "a" * 129, "?view=board"):
        live(server, session, query=query, status=400)
    live(server, session, status=405, method="POST", origin=WEB, data={"status": "archived"})
    assert web.courses.get_course("come2201") == before
    web.courses.set_status("come2201", "archived")
    live(server, session, status=404)


def test_existing_session_fails_closed_if_course_archived_during_query(browser_http, monkeypatch):
    server, web, _ = browser_http
    session = cookie(login(server)[1])
    query = web.catalog.course_overview

    def archive_on_read(*args, **kwargs):
        result = query(*args, **kwargs)
        web.courses.set_status("come2201", "archived")
        return result

    monkeypatch.setattr(web.catalog, "course_overview", archive_on_read)
    live(server, session, status=404)


def test_section_metadata_change_invalidates_display_scope_but_new_receipts_do_not(browser_http):
    server, web, _ = browser_http
    session = cookie(login(server)[1])
    initial = live(server, session)
    release(web.courses.state, at=NOW)
    _, token = enrolled(web.courses.state, "test-board-13")
    submit(web.courses.state, token, "cli_one", "first")
    after = live(server, session)
    assert initial["rows"] == [] and after["rows"][0]["submitted"] == 1
    assert initial["scope"] == after["scope"]
    web.courses.update_course("come2201", name="Updated course")
    assert live(server, session)["scope"] != initial["scope"]


def test_shared_login_poll_still_requires_its_signed_browser_cookie(http_setup):
    server, browser, *_ = http_setup
    session = "; ".join(f"{k}={v}" for k, v in browser.cookies.items())
    scope = page_scope(server, session, authorization=AUTH)
    assert live(server, session, authorization=AUTH)["scope"] == scope
    for invalid in (None, "autograde_instructor_web=changed", "autograde_portal_come2201=student"):
        live(server, invalid, authorization=AUTH, status=403)
    live(server, session, status=401)
