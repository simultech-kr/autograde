"""Course-scoped registration labels from the instructor's notice to the accepted IDE session."""
from datetime import datetime, timedelta, timezone
from html import escape, unescape
import json
import re

import pytest

from test_accepted_assignment_catalog import COURSE, FIRST, accept, catalog
from test_course_portal import portal, request
from test_instructor_web import BASE, WEB
from test_python_publish_browser import prepared, lesson, isolated, http_setup, setup
from test_student_portal_ux import add_assignment


@pytest.mark.parametrize("future", (False, True))
@pytest.mark.parametrize("duplicate", (False, True))
def test_published_and_scheduled_notices_keep_release_identity(lesson, monkeypatch, future, duplicate):
    path, params, assignment, _ = prepared(lesson, monkeypatch, future=future)
    assert lesson.browser.post(path + "/publish", **params).status == 303
    state = lesson.admin.state
    original = state.get_bundle_assignment(assignment)
    assert original.title == "문자열 <확인>"
    if duplicate:
        other = add_assignment(state, original, number=2, due_at=original.due_at,
                               opens_at=original.opens_at, title=original.title)
    # The first validation attempt also has a registration. Never use draft
    # order or the filtered index of the row as the release number.
    context = lesson.browser.web.catalog.get_release("come2201", assignment)["title_context"]
    if duplicate:
        assert re.fullmatch(r"과제 \d+ · 마감 2099-12-17 13:50 KST", context)
    else:
        assert not context
    title = (context.partition(" · ")[0] + " · " if duplicate else "") + original.title
    notices = []
    for route in (path, BASE + "/assignments/" + assignment):
        response = lesson.browser.get(route)
        assert response.status == 200
        page = response.body
        assert '<p class="handoff-title"><strong>' + escape(title) + '</strong>' in page
        text, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', page, re.S)
        assert "<확인>" not in text and "PRIVATE_" not in text and "초안 " not in text
        notice = unescape(text)
        heading, schedule, link = notice.splitlines()[:3]
        assert heading.endswith("] " + title)
        assert schedule.count("마감 2099-12-17 13:50 KST") == 1
        assert ("수령 시작 2099-12-15 11:00 KST" in schedule) is future
        assert link == WEB + "/app/student?course_key=come2201&assignment=" + assignment
        if duplicate:
            assert other.assignment_id not in text
        notices.append(notice)
    assert notices[0] == notices[1]


@pytest.mark.parametrize("future", (False, True))
def test_announcement_never_hints_at_private_or_later_peers(lesson, monkeypatch, future):
    path, params, assignment, _ = prepared(lesson, monkeypatch, future=future)
    assert lesson.browser.post(path + "/publish", **params).status == 303
    state = lesson.admin.state
    original = state.get_bundle_assignment(assignment)
    lesson.admin.create_draft("come2201", mode="direct", language="python", title=original.title)
    hidden = add_assignment(state, original, number=8, due_at=original.due_at, title=original.title)
    state.set_bundle_assignment_availability(hidden.assignment_id, course_key="come2201", ready=False)
    later = add_assignment(state, original, number=9, due_at=original.due_at, title=original.title,
                           opens_at="2099-12-16T02:00:00Z")
    # Management can distinguish all four, but only one will be visible at the announced opening.
    assert lesson.browser.web.catalog.get_release("come2201", assignment)["title_context"]
    for route in (path, BASE + "/assignments/" + assignment):
        page = lesson.browser.get(route).body
        assert '<p class="handoff-title"><strong>' + escape(original.title) + '</strong>' in page
        text, = re.findall(r'<textarea [^>]*data-handoff-notice[^>]*>(.*?)</textarea>', page, re.S)
        assert unescape(text).splitlines()[0].endswith("] " + original.title)
        assert hidden.assignment_id not in text and later.assignment_id not in text


def listing(portal, token, path="/v1/accepted-assignments"):
    status, _, raw = request(portal[1], path, token=token["access_token"])
    assert status == 200
    row, = json.loads(raw)["assignments"]
    return row


def test_ide_acceptance_matches_numbered_notice_without_broadening_scope(portal):
    state = portal[2][COURSE].state
    original = state.get_bundle_assignment(FIRST)
    second = add_assignment(state, original, number=2, due_at=original.due_at, title=original.title)
    first = accept(portal)
    for path in ("/v1/assignments", "/v1/accepted-assignments"):
        row = listing(portal, first, path)
        assert row["title"] == "과제 01 · " + original.title
        assert row["assignment_id"] == FIRST and row["assignment_key"] == original.assignment_key
        assert second.assignment_id not in str(row)
    entry, = catalog(portal, first)
    assert entry["title"] == "과제 01 · " + original.title
    assert request(portal[1], f"/v1/assignments/{second.assignment_id}/starter", token=first["access_token"])[0] == 403
    token = accept(portal, second.assignment_id)
    current = listing(portal, token)
    assert current["title"] == "과제 02 · " + second.title
    assert current["assignment_id"] == second.assignment_id and current["assignment_key"] == second.assignment_key
    rows = {row["assignment_id"]: row for row in catalog(portal, token)}
    assert rows[FIRST]["title"] == entry["title"] and not rows[FIRST]["can_submit"]
    assert rows[second.assignment_id]["title"] == current["title"] and rows[second.assignment_id]["can_submit"]
    assert state.get_bundle_assignment(FIRST).title == state.get_bundle_assignment(second.assignment_id).title == original.title


@pytest.mark.parametrize("status", ("future", "hidden", "inactive", "closed"))
def test_ide_only_distinguishes_peers_visible_in_student_portal(portal, status):
    state = portal[2][COURSE].state
    original = state.get_bundle_assignment(FIRST)
    now = datetime.now(timezone.utc)
    other = add_assignment(state, original, number=2, title=original.title.upper(),
                           due_at=now - timedelta(hours=1) if status == "closed" else None,
                           opens_at=now + timedelta(days=1) if status == "future" else None)
    if status in {"hidden", "inactive"}:
        state.set_bundle_assignment_availability(other.assignment_id, course_key=COURSE,
                                                 **({"ready": False} if status == "hidden" else {"active": False}))
    token = accept(portal)
    title = ("과제 01 · " if status == "closed" else "") + original.title
    assert listing(portal, token)["title"] == title
    entry, = catalog(portal, token)
    assert entry["title"] == title and entry["assignment_id"] == FIRST
