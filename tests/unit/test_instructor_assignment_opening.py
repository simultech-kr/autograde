"""A teacher can wait on a reservation without being redirected out of another form."""
from html import unescape
import re

import pytest

from autograde.platform_service import PlatformAPIError
from test_python_browser_schedule import (
    COURSE, DETAIL, DUE, OPEN, ORIGIN, QUERY, RELEASE, TARGET, at, form, handoff,
    publish, published, upcoming,  # noqa: F401
)

WATCH = DETAIL + "/opening"


def test_read_scope_and_session_are_checked_without_renewal(upcoming, monkeypatch):
    web, session, cookies = upcoming
    reads = []
    get_session = web._session

    def session_reader(values, *, required, touch=True):
        reads.append((required, touch))
        return get_session(values, required=required, touch=touch)

    monkeypatch.setattr(web, "_session", session_reader)
    response = web.request("GET", WATCH, {}, cookies)
    assert response.status == 200 and "Set-Cookie" not in response.headers
    assert reads == [(True, False)]
    revision = form(web.request("GET", DETAIL, {}, cookies).body)["schedule_revision"]
    assert response.body == dict(course_key=COURSE, assignment_id=RELEASE, state="scheduled", opens_at=OPEN,
                                 server_time=response.body["server_time"], revision=revision)
    assert session["csrf"] not in str(response.body)
    for verb, args, auth, expected in [("GET", {}, {}, 403), ("POST", {}, cookies, 405),
                                       ("GET", {"course_key": "other"}, cookies, 400)]:
        with pytest.raises(PlatformAPIError) as failure:
            web.request(verb, WATCH, args, auth, ORIGIN)
        assert failure.value.status == expected
    assert web.request("GET", WATCH.replace(RELEASE + "/opening", "unknown/opening"), {}, cookies).status == 404
    assert web.request("GET", WATCH.replace("/courses/" + COURSE, "/courses/other"), {}, cookies).status == 404


@pytest.mark.parametrize("action", ["keep", "cancel", "hide", "archive-course"])
def test_teacher_rechecks_opening_and_actual_submission_method(upcoming, published, monkeypatch, action):
    web, _, cookies = upcoming
    admin, _ = published
    first = web.request("GET", DETAIL, QUERY, cookies).body
    assert "대기 화면" not in handoff(first)
    assert web.request("POST", TARGET, form(first), cookies, ORIGIN).status == 303
    page = web.request("GET", DETAIL, QUERY, cookies).body
    assert "대기 화면" in handoff(page)
    revision = form(page)["schedule_revision"]
    assert f'data-opening-revision="{revision}"' in page
    assert f'data-opening-path="{DETAIL}"' in page and f'data-opens-at="{OPEN}"' in page
    assert f'/submissions?assignment_id={RELEASE}' not in page
    anchor, = re.findall(r'<a [^>]*data-opening-results[^>]*>', page)
    assert "href=" not in anchor and " hidden " in anchor and 'rel="noopener"' in anchor
    details, = re.findall(r'data-opening-details href="([^"]+)"', page)
    assert unescape(details).startswith(DETAIL + "?") and unescape(details).endswith("page=1#browser-setup")
    if action == "cancel":
        assert web.request("POST", TARGET, form(page), cookies, ORIGIN).status == 303
    if action == "hide":
        admin.hide_release(COURSE, RELEASE)
    if action == "archive-course":
        with admin.state._write() as db:
            db.execute("UPDATE admin_courses SET status='archived' WHERE course_key=?", (COURSE,))
    at(monkeypatch, "2098-01-01T09:59:59.999999Z")
    before = web.request("GET", WATCH, {}, cookies)
    assert before.status == 200
    at(monkeypatch, OPEN)
    live = web.request("GET", WATCH, {}, cookies)
    assert live.status == 200
    identity = dict(course_key=COURSE, assignment_id=RELEASE)
    if action in {"hide", "archive-course"}:
        assert before.body == live.body == dict(identity, state="unavailable")
        return
    assert before.body["state"] == "scheduled"
    assert (before.body["revision"] == revision) is (action == "keep")
    method = "브라우저 실습·제출 · IDE" if action == "keep" else "IDE 제출만 가능"
    assert live.body == dict(identity, state="open", method=method)
    at(monkeypatch, DUE)
    assert web.request("GET", WATCH, {}, cookies).body == dict(identity, state="closed")


def test_boundary_crossed_during_read_requires_new_catalog_snapshot(upcoming, monkeypatch):
    web, _, cookies = upcoming
    # Catalog still sees the last microsecond before opening when the
    # reservation policy already sees an open assignment.
    from autograde import instructor_assignment_catalog
    from autograde.platform_state import utc_iso

    at(monkeypatch, OPEN)
    with monkeypatch.context() as first:
        first.setattr(instructor_assignment_catalog, "utc_iso", lambda: utc_iso("2098-01-01T09:59:59.999999Z"))
        data = web.request("GET", WATCH, {}, cookies).body
        assert data["state"] == "scheduled" and data["revision"] is None
        assert data["server_time"] == data["opens_at"] == OPEN
    assert web.request("GET", WATCH, {}, cookies).body["state"] == "open"
