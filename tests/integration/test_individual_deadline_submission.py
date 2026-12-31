"""Real local IDE HTTP requests, immutable receipts and per-student publication timing."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

import pytest

from autograde.domain import utc_iso
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PilotLocalGrader
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformPublicationPending
from autograde.semester_results import semester_report
from autograde.student_deadlines import extend, history
from autograde.workspace import WorkspaceBuilder
from test_accepted_assignment_catalog import COURSE, accept, catalog, clone_release
from test_course_portal import portal, register_member, request

ASSIGNMENT = "asn_makeup"
KEY = "20260001"
OTHER = "20260002"
SECRET_NOTE = "시험용 장비 점검으로 인한 연장"


def grant(state, when, **values):
    fields = dict(course_key=COURSE, assignment_id=ASSIGNMENT, student_key=KEY,
                  actor="teacher", reason=SECRET_NOTE, due_at=when)
    return extend(state, **(fields | values))


def submit(portal, tokens, source, key):
    status, _, raw = request(portal[1], f"/v1/assignments/{ASSIGNMENT}/submissions",
                             token=tokens["access_token"], method="POST", raw=source, idempotency_key="submission-" + key)
    return status, json.loads(raw)


def answer(portal, tmp_path):
    source = tmp_path / "answer"
    source.mkdir()
    (source / "answer.txt").write_text("my solution")
    return portal[4].create_from_directory(source, kind="submission").path.read_bytes()


def grade(state, tmp_path, *submissions, clock):
    grader = PilotLocalGrader()
    try:
        worker = BundleSubmissionProcessor(state=state, course_key=COURSE, grader=grader,
            workspace_builder=WorkspaceBuilder(tmp_path / "graded"), now=lambda: clock)
        return [worker.process(sid).state.value for sid in submissions]
    finally:
        grader.close()


def test_ide_reopens_for_just_one_student_and_receipt_survives_later_extension(portal, tmp_path):
    service = portal[2][COURSE]
    state = service.state
    register_member(state, OTHER, [COURSE])
    due = datetime.now(timezone.utc) - timedelta(minutes=1)
    clone_release(portal, ASSIGNMENT, due_at=due)
    with pytest.raises(PlatformAPIError, match="claim"):
        accept(portal, ASSIGNMENT)
    extra = due + timedelta(minutes=4)
    grant(state, extra)
    with pytest.raises(PlatformAPIError, match="claim"):
        accept(portal, ASSIGNMENT, student=OTHER)
    tokens = accept(portal, ASSIGNMENT)
    entry, = catalog(portal, tokens)
    assert entry["can_submit"] and entry["status"] == "available"
    code, _, raw = request(portal[1], "/v1/assignments", token=tokens["access_token"])
    assert code == 200
    assignment, = json.loads(raw)["assignments"]
    assert assignment["due_at"] == utc_iso(extra)
    assert SECRET_NOTE not in str(assignment)
    assert state.get_bundle_assignment(ASSIGNMENT).due_at == utc_iso(due)
    source = answer(portal, tmp_path)
    status, result = submit(portal, tokens, source, "one")
    assert status == 202, result
    sid = result["submission"]["submission_id"]
    receipt = state.get_bundle_receipt(sid)
    assert utc_iso(due) <= receipt.received_at < receipt.due_at == utc_iso(extra)
    assert grade(state, tmp_path, sid, clock=datetime.now(timezone.utc)) == ["published"]
    rows = semester_report(state, COURSE, student_keys=[KEY])
    assert any(c["score"] == 10 for c in rows["students"][0]["cells"])
    more = extra + timedelta(minutes=2)
    grant(state, more)
    assert state.get_bundle_receipt(sid) == receipt
    assert state.get_bundle_assignment(ASSIGNMENT).due_at == utc_iso(due)
    service._now = lambda: more
    assert catalog(portal, tokens)[0]["status"] == "closed"
    status, replay = submit(portal, tokens, source, "one")
    assert status in (200, 202) and replay["replayed"] and replay["submission"]["submission_id"] == sid
    status, error = submit(portal, tokens, source, "two")
    assert status == 403 and error["error"]["code"] == "assignment_closed"


def test_after_deadline_keeps_grades_private_until_each_students_cutoff(portal, tmp_path):
    service = portal[2][COURSE]
    state = service.state
    register_member(state, OTHER, [COURSE])
    clock = datetime.now(timezone.utc)
    due, extra = clock + timedelta(minutes=1), clock + timedelta(minutes=3)
    clone_release(portal, ASSIGNMENT, due_at=due, result_policy="after_deadline")
    users = [accept(portal, ASSIGNMENT, student=k) for k in [KEY, OTHER]]
    source = answer(portal, tmp_path)
    sids = [submit(portal, user, source, "one")[1]["submission"]["submission_id"] for user in users]
    assert grade(state, tmp_path, *sids, clock=datetime.now(timezone.utc)) == ["graded", "graded"]
    grant(state, extra)
    assert {r.submission_id for r in state.list_publishable_bundle_submissions(course_key=COURSE, at=due)} == {sids[1]}
    with pytest.raises(PlatformPublicationPending):
        state.publish_bundle_result(sids[0], at=due)
    assert grade(state, tmp_path, *sids, clock=due) == ["graded", "published"]
    with pytest.raises(PlatformConflict, match="공개"):
        grant(state, extra + timedelta(minutes=1), at=due)
    service._now = lambda: due
    assert catalog(portal, users[0])[0]["can_submit"]
    assert not catalog(portal, users[1])[0]["can_submit"]
    assert submit(portal, users[1], source, "new-attempt")[0] == 403
    assert grade(state, tmp_path, sids[0], clock=extra - timedelta(microseconds=1)) == ["graded"]
    assert grade(state, tmp_path, sids[0], clock=extra) == ["published"]
    for user, expected in zip(users, (extra, due)):
        rows = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=ASSIGNMENT, at=extra)
        assert sorted(row.due_at for row in rows) == [utc_iso(due), utc_iso(extra)]
        service._now = lambda: extra
        status, _, raw = request(portal[1], "/v1/assignments", token=user["access_token"])
        assert status == 200
        assert json.loads(raw)["assignments"][0]["due_at"] == utc_iso(expected)


def test_concurrent_extension_never_shortens_deadline_or_duplicates_history(portal):
    state = portal[2][COURSE].state
    due = datetime.now(timezone.utc) + timedelta(hours=1)
    clone_release(portal, ASSIGNMENT, due_at=due)
    first, second, final = [due + timedelta(days=d) for d in (1, 2, 3)]
    with pytest.raises(PlatformNotFound):
        grant(state, first, course_key="come2201")
    with pytest.raises(ValueError):
        grant(state, first, student_key="other")
    for reason in ("", "a\nb", "x"*201):
        with pytest.raises(ValueError):
            grant(state, first, reason=reason)

    def race(d):
        try:
            grant(state, d)
            return True
        except PlatformConflict:
            return False

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert sum(pool.map(race, [first, first, first])) == 1
    grant(state, final)
    state.extend_bundle_deadline(ASSIGNMENT, course_key=COURSE, due_at=second, reason="all", actor="teacher")
    with pytest.raises(PlatformConflict):
        grant(state, second)
    log = history(state, course_key=COURSE, assignment_id=ASSIGNMENT)
    assert [(row["old_due_at"], row["new_due_at"]) for row in log] == [
        (utc_iso(first), utc_iso(final)), (utc_iso(due), utc_iso(first))]
    assert not history(state, course_key="come2201", assignment_id=ASSIGNMENT)
    assert state.get_bundle_assignment(ASSIGNMENT).due_at == utc_iso(second)
    rows = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=ASSIGNMENT)
    assert [row.due_at for row in rows] == [utc_iso(final)]
    later = final + timedelta(hours=1)
    state.extend_bundle_deadline(ASSIGNMENT, course_key=COURSE, due_at=later, reason="all", actor="teacher")
    assert state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=ASSIGNMENT)[0].due_at == utc_iso(later)
