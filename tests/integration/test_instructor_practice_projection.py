"""Exercise the instructor's pre-submission projector and the matching IDE contract over HTTP."""
import base64
from datetime import datetime, timedelta, timezone
from functools import partial
from html import unescape
import json
import re
from unittest.mock import patch

import pytest

from autograde.instructor_identity import InstructorIdentityStore
from test_accepted_assignment_catalog import accept, clone_release
from test_course_portal import WEB, portal, request
from test_instructor_submission_review import AUTH
from test_instructor_teaching import COURSE, STUDENT, TASK, _lesson
from test_instructor_web_api import PASSWORD, api


DETAIL = f"/courses/{COURSE}/instructor/assignments/{TASK}"
PRACTICE = DETAIL + "/practice/"


def _python(api, tmp_path, policy="immediate"):
    # The original teaching fixture predates IDE packages. Register its Python
    # release with the same immutable package as the real publishing pipeline.
    state = api[0][2][COURSE].state
    register = partial(state.register_bundle_assignment_release, environment_package="python-3.12")
    with patch.object(state, "register_bundle_assignment_release", register):
        return _lesson(api, tmp_path, policy=policy)


def _store_document(lesson, raw):
    with lesson.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET document_json=? WHERE published_assignment_id=?",
                   (raw, TASK))


def _fresh(api, lesson, key, *, start=None, end=None):
    release = clone_release(api[0], key, environment_package="python-3.12", rubric_version="fixed-stdio-oci-v1",
                            opens_at=start, due_at=end)
    document = dict(lesson.document, title=release.title, opens_at=release.opens_at, due_at=release.due_at)
    with lesson.state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES(?,?,1,?,?,'now','now')""", ("draft-" + key, COURSE, json.dumps(document), key))
    return DETAIL.replace(TASK, key)


def _ide_examples(api, key, token):
    status, _, raw = request(api[0][1], "/v1/accepted-assignments", token=token)
    assert status == 200
    assignment, = json.loads(raw)["assignments"]
    assert assignment["assignment_id"] == key
    return assignment.get("practice_examples")


def _page(lesson, number=1, *, auth=AUTH, path=PRACTICE):
    status, headers, raw = request(lesson.web, path + str(number), authorization=auth)
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert headers["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    html = raw.decode()
    assert "제출 전 연습" in html and f"연습 예제 {number}" in html
    assert 'data-testid="lesson-output"' in html and 'data-testid="lesson-hint"' not in html
    assert html.count('aria-current="page"') == 1
    assert "이 탭만 공유하세요" in html
    for secret in ("criterion-", "hint-", "secret-feedback", "secret-description", "secret-course-name",
                   "secret-student", "secret-draft", "release-private", STUDENT, COURSE, "csrf",
                   "<form", "<script", "<details open", "<img src=x>", "<b>not markup</b>"):
        assert secret not in html
    return html


def _denied(lesson, path=PRACTICE + "1", *, auth=AUTH, statuses=(404,), **kwargs):
    status, headers, raw = request(lesson.web, path, authorization=auth, **kwargs)
    assert status in statuses and "Location" not in headers
    for hidden in ("criterion-", "input-", "output-", "hint-", "secret-", STUDENT, '"csrf"', "<form"):
        assert hidden not in raw.decode()


def _link(lesson, detail=DETAIL, *, available=True):
    status, _, page = request(lesson.web, detail, authorization=AUTH)
    assert status == 200
    links = re.findall(r'<a [^>]*data-testid="practice-teach"[^>]*>', page.decode())
    if not available:
        assert not links
        return
    link, = links
    assert f'href="{detail}/practice/1"' in link
    assert 'target="_blank"' in link and 'rel="noopener noreferrer"' in link


def test_first_lecture_before_any_acceptance_matches_ide_order_and_escapes_only_selected_example(api, tmp_path):
    lesson = _python(api, tmp_path)
    # In a fresh release only cases 1 and 3 are explicitly available for local
    # practice. Case 2 is public after grading, cases 4 and 5 are private.
    lesson.document["tests"][2].update(practice=True, title="공개 <i>셋째</i>")
    new_id = "fresh-release"
    detail = _fresh(api, lesson, new_id)
    path = detail + "/practice/"
    _link(lesson, detail)
    with lesson.state._connection() as observer:
        version = observer.execute("PRAGMA data_version").fetchone()[0]
        pages = []
        for number in (1, 2):
            html = _page(lesson, number, path=path)
            assert "Accepted &lt;fresh-release&gt;" in html
            assert re.findall(r'<a href="([^"]+)"', html) == ["1", "2"]
            assert "<i>셋째</i>" not in html
            pages.append(unescape(html))
        _denied(lesson, path + "3")
        assert observer.execute("PRAGMA data_version").fetchone()[0] == version
        assert not observer.execute("SELECT 1 FROM platform_assignment_acceptances WHERE assignment_id=?",
                                    (new_id,)).fetchone()
    token = accept(api[0], new_id)["access_token"]
    examples = _ide_examples(api, new_id, token)
    assert [x["title"] for x in examples] == ["secret-title-1", "공개 <i>셋째</i>"]
    for page, example in zip(pages, examples):
        for test in lesson.document["tests"]:
            for field in ("title", "input", "output"):
                assert (test[field] in page) == (test[field] == example[field])


@pytest.mark.parametrize("policy", ["immediate", "score_only", "after_deadline"])
def test_submissions_never_change_the_practice_tab_or_unlock_unreleased_hints(api, tmp_path, policy):
    lesson = _python(api, tmp_path, policy)
    _link(lesson)
    before = _page(lesson)
    assert lesson.document["title"] in unescape(before)
    assert "secret-title-1" in before and "secret-title-2" not in before
    _denied(lesson, DETAIL + "/teach/1")
    sid = lesson.submit("first")
    assert _page(lesson) == before
    lesson.grade(sid, publish=policy != "after_deadline")
    assert _page(lesson) == before
    if policy == "immediate":
        status, _, raw = request(lesson.web, DETAIL + "/teach/1", authorization=AUTH)
        assert status == 200 and b"hint-1-end" in raw
        lesson.submit("again")
        assert _page(lesson) == before
    _denied(lesson, DETAIL + "/teach/1")


def test_projector_checks_auth_scope_every_request_and_never_redirects_to_management(api, tmp_path):
    lesson = _python(api, tmp_path)
    _denied(lesson, auth=None, statuses=(401,))
    _denied(lesson, auth=None, statuses=(401,), cookie=lesson.student_cookie)
    _denied(lesson, PRACTICE.replace(COURSE, "come2201") + "1")
    _denied(lesson, PRACTICE.replace(TASK, "unknown") + "1")
    for suffix in ("", "0", "-1", "01", "2", "1.0", "1/extra", "1/", "1%2F2", "1?student=other", "1?index=2"):
        _denied(lesson, PRACTICE + suffix, statuses=(400, 404))
    _denied(lesson, method="POST", data={}, origin=WEB, statuses=(403, 404, 405))
    identities = InstructorIdentityStore(tmp_path / "identities.sqlite3")
    identities.initialize()
    identities.create("faculty", "secret-teacher", "instructor", PASSWORD)
    identities.set_grant("faculty", COURSE, allowed=True)
    lesson.instructor.identities = identities
    auth = "Basic " + base64.b64encode(("faculty:" + PASSWORD).encode()).decode()
    assert "secret-teacher" not in _page(lesson, auth=auth)
    identities.set_grant("faculty", COURSE, allowed=False)
    _denied(lesson, auth=auth)


def test_inactive_closed_scheduled_hidden_and_deleted_releases_have_no_projection(api, tmp_path):
    lesson = _python(api, tmp_path)
    now = datetime.now(timezone.utc)
    for name, start, end in (("future", now + timedelta(hours=1), None), ("past", None, now - timedelta(hours=1)),
                             ("hidden", None, None)):
        detail = _fresh(api, lesson, name, start=start, end=end)
        if name == "hidden":
            _link(lesson, detail)
            lesson.instructor.assignments.hide_release(COURSE, name)
        _link(lesson, detail, available=False)
        _denied(lesson, detail + "/practice/1")
    for phase in ("preparation", "archived", "active"):
        with lesson.state._write() as db:
            db.execute("UPDATE admin_courses SET status=? WHERE course_key=?", (phase, COURSE))
        if phase != "active":
            _denied(lesson)
    _page(lesson)
    lesson.instructor.assignments.archive_release(COURSE, TASK)
    _link(lesson, available=False)
    _denied(lesson)
    lesson.instructor.assignments.delete_release(COURSE, TASK)
    _link(lesson, available=False)
    _denied(lesson)


@pytest.mark.parametrize("language", ["c", "cpp", "python"])
def test_no_practice_route_without_the_python_environment_package(api, tmp_path, language):
    lesson = _lesson(api, tmp_path, language=language)
    _link(lesson, available=False)
    _denied(lesson)


def test_malformed_ambiguous_and_detached_drafts_never_fall_back_to_grading_cases(api, tmp_path):
    lesson = _python(api, tmp_path)
    token = accept(api[0], TASK)["access_token"]
    assert _ide_examples(api, TASK, token)[0]["title"] == "secret-title-1"
    raw = json.dumps(lesson.document)
    for key in ("public", "practice"):
        duplicate = raw.replace(f'"{key}": true', f'"{key}": false, "{key}": true', 1)
        assert duplicate != raw
        _store_document(lesson, duplicate)
        _denied(lesson)
        assert _ide_examples(api, TASK, token) is None
    for change in ({"practice": False}, {"practice": 1}, {"public": False}, {"input": ["invalid"]}):
        data = json.loads(raw)
        data["tests"][0].update(change)
        _store_document(lesson, json.dumps(data))
        _denied(lesson)
    for doc in ("{invalid", '{"tests":[],' + raw[1:], json.dumps(lesson.document | {"mode": "template"})):
        _store_document(lesson, doc)
        _denied(lesson)
    _store_document(lesson, raw)
    _page(lesson)
    with lesson.state._write() as db:
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('duplicate',?,1,?,?,'now','now')""", (COURSE, raw, TASK))
    _denied(lesson)
    assert _ide_examples(api, TASK, token) is None
    with lesson.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET deleted_at='now' WHERE published_assignment_id=?", (TASK,))
    _denied(lesson)
