"""Exercise the operations support handoff with real cookies, MFA and role checks."""
from html import unescape
import json
import re

from autograde.instructor_sessions import COOKIE
from test_course_portal import request
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import WEB, setup
from test_operations_browser import operations_http

PATH = "/instructor/operations"
INFO = dict(state="matched", fingerprint="4fa03db69c2584fc", release="ac34029ae9c2", edition="standard")


def test_admin_preview_matches_live_packet_not_internal_diagnostics(operations_http):
    server, web, identities, session, secret = operations_http
    web.operations._installation = INFO.copy()
    web.operations.cache_seconds = 30
    bodies = {}
    for suffix in ("", "/status", "/diagnostics.json", "/seats/status", "/readiness/status"):
        status, headers, body = request(server, PATH + suffix, cookie=session)
        assert status == 200 and headers["Cache-Control"] == "no-store"
        bodies[suffix] = body.decode()
    summary = unescape(re.search(r'<textarea [^>]*id="support-summary"[^>]*>(.*?)</textarea>', bodies[""], re.S)[1])
    assert summary == json.loads(bodies["/status"])["overview"]["support_text"]
    assert INFO["fingerprint"] in summary and "표준판" in summary
    assert json.loads(bodies["/diagnostics.json"])["installation"] == INFO
    for suffix in ("/seats/status", "/readiness/status"):
        assert INFO["fingerprint"] not in bodies[suffix] and "support_text" not in bodies[suffix]
    token = session.split("=", 1)[1]
    for private in (secret, token, identities.browser.session(token)["csrf"], str(web.operations.paths.root),
                    "private-seat", "private seat label", "실습실 02번", "diagnostic_id", "owner"):
        assert private not in summary


def test_support_handoff_inaccessible_to_other_roles_or_revoked_session(operations_http):
    server, web, identities, session, _ = operations_http
    web.operations._installation = INFO.copy()
    identities.browser.logout(session.split("=", 1)[1])
    for role in ("teacher", "reader", None):
        cookie = f"{COOKIE}={identities.browser.login(role, PASSWORD)[0]}" if role else session
        for suffix in ("", "/status", "/diagnostics.json"):
            status, _, body = request(server, PATH + suffix, cookie=cookie)
            assert status in ((403,) if role else (401, 303))
            # The generic error shell can include the listener's JavaScript.
            assert INFO["fingerprint"].encode() not in body
            assert b'"support_text":' not in body and b'id="support-summary"' not in body
