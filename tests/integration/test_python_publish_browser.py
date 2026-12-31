"""Publish exactly the checked version with optional, atomic Python browser grants."""
from types import SimpleNamespace

import pytest
from autograde import python_web_policy as policy, python_lab_sharing as sharing
from autograde.instructor_identity import InstructorPrincipal
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformConflict, utc_iso
from autograde.assignment_admin import _archive_files
from test_python_browser_readiness import _installed
from test_python_student_preview import COURSE, STARTER, lesson, isolated, http_setup, setup, _replace_recorded_preview
from test_instructor_web import BASE


def prepared(lesson, monkeypatch, *, future=False, extra=False, source=None, result_policy="immediate"):
    runtime = _installed(lesson.admin, monkeypatch)
    draft, path = lesson.create(result_policy)
    if future:
        draft = lesson.admin.update_draft(COURSE, draft["draft_id"], draft["revision"],
                                          opens_at="2099-12-15T02:00:00Z")
    if not extra:
        draft = lesson.admin.upload_zip(COURSE, draft["draft_id"], draft["revision"], "starter",
                                        _archive_files({"main.py": source or STARTER.encode()}))
    if future or not extra:
        assert lesson.browser.post(path + "/checks", revision=str(draft["revision"]), trusted_code="yes").status == 303
        assert lesson.admin.run_one()
    draft = lesson.admin.get_draft(COURSE, draft["draft_id"])
    job = draft["latest_check"]
    params = dict(revision=str(draft["revision"]), confirm="yes", delivery="schedule" if future else "browser",
                  browser_check=job["job_id"], confirm_web="yes", confirm_practice="yes", q="음수")
    page = lesson.browser.get(path).body
    assert "data-publication-choice" in page and f'value="{params["delivery"]}"' in page
    assert f'name="browser_check" value="{job["job_id"]}"' in page
    return path, params, job["assignment_id"], runtime


def grants(lesson, assignment, *, ready, browser, future=False):
    assert bool(lesson.admin.state.get_bundle_assignment(assignment).ready) == ready
    with lesson.admin.state._connection() as db:
        assert sharing._status(db, COURSE, assignment)[1] is browser
        assert policy._status(db, COURSE, assignment)[1] is browser
        assert bool(policy.reserved_opening(db, COURSE, assignment, utc_iso())) == (future and browser)
        assert bool(db.execute("SELECT 1 FROM instructor_assignment_drafts WHERE published_assignment_id=?",
                               (assignment,)).fetchone()) == ready
        assert bool(db.execute("SELECT 1 FROM instructor_assignment_events WHERE assignment_id=? AND action='published'",
                               (assignment,)).fetchone()) == ready


@pytest.mark.parametrize("result_policy, guidance", [
    ("immediate", "채점이 끝나면 점수와 피드백"),
    ("score_only", "점수만 공개됩니다"),
    ("after_deadline", "마감이 연장되면 공개도 늦어집니다"),
])
@pytest.mark.parametrize("future", [False, True])
def test_published_draft_and_catalog_share_the_public_grading_notice(lesson, monkeypatch, result_policy, guidance, future):
    path, params, assignment, _ = prepared(lesson, monkeypatch, future=future, result_policy=result_policy)
    expected = "main.py 임시본 한 개" if result_policy == "immediate" else "서버 임시 저장이 제공되지 않습니다"
    assert expected in lesson.browser.get(path).body
    assert lesson.browser.post(path + "/publish", **params).status == 303
    if not future:
        detail = lesson.browser.get(BASE + "/assignments/" + assignment).body
        assert expected in detail
        assert ("이전 임시본을 열 수 없습니다" in detail) == (result_policy == "immediate")
    for url in (path, BASE + "/assignments/" + assignment):
        page = lesson.browser.get(url).body
        assert "data-handoff-policy" in page
        notice = page.split("data-handoff-notice", 1)[1].split("</textarea>", 1)[0]
        assert guidance in notice and "10점 만점" in notice and "2099-12-17 13:50 KST" in notice
        assert "PRIVATE_" not in notice and "public-out" not in notice


@pytest.mark.parametrize("future", [False, True])
def test_browser_publish_or_schedule_keeps_one_grant_pair(lesson, monkeypatch, future):
    path, params, assignment, _ = prepared(lesson, monkeypatch, future=future)
    reply = lesson.browser.post(path + "/publish", **params)
    assert reply.status == 303, str(reply.body)[:480]
    assert reply.headers["Location"] == BASE + "/assignments/" + assignment + "?q=%EC%9D%8C%EC%88%98#student-handoff"
    grants(lesson, assignment, ready=True, browser=True, future=future)
    assert bool(policy.release_revisions(lesson.admin, COURSE, [{"assignment_id": assignment}])) != future
    # A stale tab cannot reactivate a decision the instructor has since revoked.
    with lesson.admin.state._write() as db:
        lesson.admin._event(db, COURSE, None, sharing._DENY, assignment)
        lesson.admin._event(db, COURSE, None, policy._DENY, assignment)
    assert lesson.browser.post(path + "/publish", **params).status == 409
    grants(lesson, assignment, ready=True, browser=False)


def test_ide_default_does_not_depend_on_browser_or_change_permissions(lesson, monkeypatch):
    path, params, assignment, runtime = prepared(lesson, monkeypatch)
    runtime.unlink()
    for key in ("confirm_web", "confirm_practice"):
        params.pop(key)
    params["delivery"] = "ide"
    assert lesson.browser.post(path + "/publish", **params).status == 303
    grants(lesson, assignment, ready=True, browser=False)


def test_browser_approvals_required_without_silent_ide_fallback(lesson, monkeypatch):
    path, params, assignment, _ = prepared(lesson, monkeypatch)
    for missing in ("confirm", "delivery", "browser_check", "confirm_practice", "confirm_web"):
        invalid = {k: v for k, v in params.items() if k != missing}
        assert lesson.browser.post(path + "/publish", **invalid).status == 400
    for change, status in ((dict(delivery="wrong"), 400), (dict(delivery="ide"), 400),
                           (dict(browser_check="obsolete"), 409), (dict(delivery="schedule"), 409)):
        assert lesson.browser.post(path + "/publish", **(params | change)).status == status
    grants(lesson, assignment, ready=False, browser=False)


def test_browser_publish_requires_current_teacher_session(lesson, monkeypatch):
    path, params, assignment, _ = prepared(lesson, monkeypatch)
    lesson.browser.csrf = "expired"
    with pytest.raises(PlatformAPIError) as denial:
        lesson.browser.post(path + "/publish", **params)
    assert (denial.value.status, denial.value.code) == (403, "instructor_csrf")
    lesson.browser.cookies.clear()
    principal = InstructorPrincipal("ta", "ta", "TA", "assistant", 1, frozenset({COURSE}))
    lesson.browser.web.identities = SimpleNamespace(
        browser_auth=False, authenticate=lambda authorization, *, touch_session=True: principal)
    page = lesson.browser.get(path)
    assert page.status == 200 and 'name="browser_check"' not in page.body
    with pytest.raises(PlatformAPIError) as denial:
        lesson.browser.post(path + "/publish", **params)
    assert (denial.value.status, denial.value.code) == (403, "instructor_read_only")
    grants(lesson, assignment, ready=False, browser=False)


@pytest.mark.parametrize("cause", ["runtime", "documents", "web_limit", "recheck", "start", "partial"])
def test_publication_rolls_back_or_stays_private(lesson, monkeypatch, cause):
    path, params, assignment, runtime = prepared(
        lesson, monkeypatch, extra=cause == "documents", future=cause == "start",
        source=("#" + "한" * 11000).encode() if cause == "web_limit" else None)
    if cause == "runtime":
        runtime.unlink()
    if cause == "start":
        monkeypatch.setattr(policy, "utc_iso", lambda: "2099-12-15T02:00:00Z")
    if cause == "recheck":
        # A valid same-version check is normally reused. A legacy preview
        # without its feedback is eligible for a new check on the same revision.
        _replace_recorded_preview(lesson, lesson.admin.get_check(COURSE, params["browser_check"]), None)
        assert lesson.browser.post(path + "/checks", revision=params["revision"], trusted_code="yes").status == 303
        assert lesson.admin.run_one()
        current = lesson.admin.get_draft(COURSE, path.split("/")[-1])
        assert str(current["revision"]) == params["revision"] and current["can_publish"]
        assert current["latest_check"]["job_id"] != params["browser_check"]
    seen = []
    if cause == "partial":
        original = lesson.admin._event

        def fail(db, course, draft, action, key=None):
            if action == policy._ALLOW:
                seen.append(sharing._status(db, COURSE, assignment)[1])
                raise PlatformConflict("simulated write conflict")
            original(db, course, draft, action, key)
        monkeypatch.setattr(lesson.admin, "_event", fail)
    reply = lesson.browser.post(path + "/publish", **params)
    assert reply.status == 409 and "#draft-publish" in reply.body
    assert "PRIVATE_" not in reply.body
    grants(lesson, assignment, ready=False, browser=False)
    if cause == "partial":
        assert seen == [True]
