"""Section landing pages must show today's work even after a long backlog of edits."""
from contextlib import contextmanager
from datetime import timedelta
from html.parser import HTMLParser
import sqlite3
from urllib.parse import urlsplit, parse_qs

import pytest

from autograde import instructor_assignment_catalog
from autograde.platform_state import utc_iso
from test_assignment_participation import COURSE, NOW, enrolled, participation, submit
from test_instructor_ux import release
from test_instructor_web import BASE, setup

__all__ = ["setup", "participation"]


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(instructor_assignment_catalog, "utc_iso", lambda: utc_iso(NOW + timedelta(minutes=30)))


def block(browser):
    page = browser.get(BASE)
    assert page.status == 200
    return page.body.split('data-testid="course-lessons"', 1)[1].split("</section>")[0]


class Destinations(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs))


def test_whole_section_deadline_order_does_not_reorder_catalog_pages(setup):
    browser, state, *_ = setup
    for index in range(26):
        due = NOW + timedelta(days=index + 1) if index < 8 else None
        release(state, assignment_id=f"a{index:02d}", at=NOW + timedelta(seconds=index), due_at=due)
    release(state, assignment_id="closed", due_at=NOW + timedelta(minutes=30))
    release(state, assignment_id="scheduled", opens_at=NOW + timedelta(hours=1))
    release(state, assignment_id="paused")
    state.set_bundle_assignment_availability("paused", course_key=COURSE, active=False)
    release(state, course="come3105", assignment_id="other", due_at=NOW + timedelta(hours=1))
    before = browser.web.catalog.list(COURSE, visibility="open")
    assert all(row["assignment_id"] != "a00" for row in before["items"])
    body = block(browser)
    assert "진행 중인 과제 26개" in body and "전체 26개 중 5개 표시" in body
    assert body.count("수강생 없음") == 5 and "전원 제출" not in body
    links = Destinations(body).links
    assert links[0]["href"] == BASE + "/assignments?visibility=open"
    assert [link["href"] for link in links[1:]] == [f"{BASE}/assignments/a{i:02d}" for i in range(5)]
    assert len({link["aria-label"] for link in links[1:]}) == 5
    assert "CLI &lt;Lab&gt;" in body and "CLI <Lab>" not in body
    assert browser.web.catalog.list(COURSE, visibility="open") == before


def test_latest_state_and_exact_roster_actions_without_identities(participation):
    browser, state, _, _, first, latest, _ = participation
    body = block(browser)
    assert body.count("미제출 2명") == 2 and body.count("전체 제출 1명") == 2
    assert body.count("채점·공개 대기 1명") == 2 and "처리 오류" not in body
    assert first.submission_id not in body and latest.submission_id not in body
    links = [item for item in Destinations(body).links if "/submissions?" in item["href"]]
    assert len(links) == 2 and links[0]["aria-label"] != links[1]["aria-label"]
    for link, expected in zip(links, ["participation_a", "participation_b"], strict=True):
        url = urlsplit(link["href"])
        assert url.path == BASE + "/submissions" and parse_qs(url.query) == {"assignment_id": [expected]}
    state.transition_bundle_submission(latest.submission_id, "queued", at=NOW)
    state.transition_bundle_submission(latest.submission_id, "infra_failed", at=NOW,
                                       failure_code="synthetic", failure_message="private-detail")
    changed = block(browser)
    assert changed.count("처리 오류 1명") == changed.count("채점·공개 대기 1명") == 1
    assert "private-detail" not in changed and changed.count("미제출 2명") == 2


def test_current_roster_ignores_disabled_and_withdrawn_even_after_retry(setup):
    browser, state, *_ = setup
    release(state, assignment_id="live")
    people = [enrolled(state, key) for key in ("private-one", "private-two", "private-three")]
    for i, (_, token) in enumerate(people):
        submit(state, token, "live", "one" + str(i))
        submit(state, token, "live", "repeat" + str(i), second=1)
    state.set_student_active(people[1][0].id, False)
    state.upsert_enrollment(student_id=people[2][0].id, course_key=COURSE, active=False)
    body = block(browser)
    assert "전원 제출" in body and "전체 제출 1명" in body and "채점·공개 대기 1명" in body
    assert "private-" not in body and "마감일 미설정" in body
    assert browser.web.catalog.list(COURSE)["items"][0]["submission_count"] == 6


@pytest.mark.parametrize("include_progress", [False, True])
def test_read_only_snapshot_scales_with_pages_without_reading_student_sources(setup, monkeypatch, include_progress):
    browser, state, *_ = setup
    for i in range(23):
        release(state, assignment_id="open" + str(i))
    _, token = enrolled(state, "member")
    connect = state._connection
    sql = []

    @contextmanager
    def observe():
        with connect() as db:
            db.set_trace_callback(sql.append)
            def check(action, table, column, *_):
                if action == sqlite3.SQLITE_READ and (
                    table in {"platform_student_passwords", "student_accounts", "python_practice_drafts"}
                    or (table == "bundle_submission_requests" and column.startswith("source"))
                ):
                    return sqlite3.SQLITE_DENY
                return sqlite3.SQLITE_OK
            db.set_authorizer(check)
            yield db

    catalog = browser.web.catalog
    original = catalog._open_progress
    def intervene(db, params):
        previous = original(db, params)
        with monkeypatch.context() as m:
            m.setattr(state, "_connection", connect)
            submit(state, token, "open22", "concurrent")
        return previous
    with monkeypatch.context() as m:
        m.setattr(catalog, "_open_progress", intervene)
        m.setattr(state, "_connection", observe)
        data = catalog.course_overview(COURSE, include_progress=include_progress)
    assert len([q for q in sql if q.lstrip().upper().startswith(("SELECT", "WITH"))]) == 1 + int(include_progress)
    assert data["count"] == 23 and len(data["items"]) == 5
    assert not any(row["submitted_students"] for row in data["items"])
    assert ("progress" in data) == include_progress
    if include_progress:
        after = catalog.course_overview(COURSE, include_progress=True)
        assert sum(r["submitted_students"] for r in after["items"]) == after["progress"]["received"] == 1
