"""Exercise the Mac guide's course totals with real SQLite rosters, receipts, and case projections."""
from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from autograde.instructor_account_web import COOKIE
from autograde.instructor_case_insights import lesson_content, precheck_available
from autograde.platform_state import PlatformStateStore
from autograde.python_workshop import build_workshop
from test_bundle_platform_state import BundleFixture, COURSE, NOW, RUNNER_IMAGE

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_trial.trial_drafts import DraftShelf
    from scripts.portal_trial.trial_insights import class_summary
finally:
    sys.path.pop(0)


TASK = "bundle_asn_01"
COOKIES = {COOKIE: "private-token"}
NO_GRADES = dict(graded=None, perfect=None, improved=None, focus=None, missed=None, label=None, teachable=False)


@pytest.fixture
def room(tmp_path, request):
    options = getattr(request, "param", {})
    state = PlatformStateStore(tmp_path / "class.sqlite3")
    students = [BundleFixture(state, student_key=f"private-student-{n}", token_character=str(n), suffix=str(n))
                for n in range(1, 4)]
    document = build_workshop()["document"]
    document["description"] = "private-description"
    document["tests"][3].update(title="private-title", input="private-in", output="private-out", hint="private-hint")
    with state._write() as db:
        db.execute("""INSERT INTO admin_courses(course_key,code,name,year,semester,section,status,created_at,updated_at)
                      VALUES(?,?,?,2026,'2','01','active','now','now')""", (COURSE, "py101", "private-course"))
        db.execute("""INSERT INTO instructor_assignment_drafts
                      (draft_id,course_key,revision,document_json,published_assignment_id,created_at,updated_at)
                      VALUES('private-draft',?,1,?,?,'now','now')""", (COURSE, json.dumps(document), TASK))
    state.register_bundle_assignment_release(
        course_key=COURSE, assignment_id=TASK, assignment_key="lab", release_id="private-version",
        title="private-assignment", starter_path="private-starter", starter_digest="a" * 64, starter_size_bytes=123,
        assessment_path="private-assessment", assessment_digest="b" * 64, runner_image=RUNNER_IMAGE,
        environment_package=options.get("package", "python-3.12"), rubric_version="fixed-stdio-oci-v1", max_score=100,
        result_policy=options.get("policy", "immediate"), opens_at=options.get("opens"), ready=True, at=NOW)
    controller = Mock()
    scope = controller._scoped.return_value
    scope.principal = SimpleNamespace(role="instructor", username="faculty")
    scope.assignments.state = state
    shelf = DraftShelf(dict(course=COURSE, instructor=controller))
    return SimpleNamespace(state=state, shelf=shelf, students=students, controller=controller, scope=scope,
                           read=lambda: class_summary(shelf, COOKIES, TASK), document=document)


def submit(room, student, number, statuses="PPPPP", *, publish=True, precheck=False):
    sid = f"private-sub-{student}-{number}"
    room.students[student].submit(
        submission_id=sid, receipt_id="receipt-" + sid, key="key-" + sid,
        source_digest=sha256(sid.encode()).hexdigest(), at=NOW + timedelta(minutes=number))
    if not statuses:
        return
    cases = {f"case_{i}": {"status": {"P": "passed", "F": "failed", "B": "blocked"}[value],
                           "feedback": "private-feedback"} for i, value in enumerate(statuses, 1)}
    if precheck:
        cases["compile"] = {"status": "failed", "feedback": "private-code"}
    for action in ("queued", "running"):
        room.state.transition_bundle_submission(sid, action)
    room.state.record_bundle_graded_result(sid, result_id="private-result-" + sid,
                                          score=20 * statuses.count("P"), max_score=100, rubric=cases)
    if publish:
        room.state.publish_bundle_result(sid)


def test_mixed_cohort_counts_only_active_learners_once_and_uses_public_labels(room):
    assert room.read() == dict(enrolled=3, submitted=0, **NO_GRADES)
    assert room.controller._scoped.call_args_list == [call("InstructorSession private-token", touch_session=False)] * 2
    assert room.scope.courses.get_course.call_args_list == [call(COURSE)] * 2
    submit(room, 0, 1, "PPPFP")
    submit(room, 1, 1, "PPFFP")
    submit(room, 1, 2)
    value = room.read()
    assert value == dict(enrolled=3, submitted=2, graded=2, perfect=1, improved=1, focus=4, missed=1,
                         label=room.document["tests"][3]["evaluation"], teachable=True)
    assert "private" not in json.dumps(value)
    assert lesson_content(room.state, COURSE, TASK, value["focus"])
    room.state.upsert_enrollment(student_id=room.students[0].student.id, course_key=COURSE, active=False)
    after = room.read()
    assert after == dict(enrolled=2, submitted=1, graded=1, perfect=1, improved=1, focus=3, missed=0,
                         label=room.document["tests"][2]["evaluation"], teachable=True)
    room.state.set_student_active(student_id=room.students[1].student.id, active=False)
    assert room.read() == dict(enrolled=1, submitted=0, **NO_GRADES)


def test_pending_or_undisclosed_latest_does_not_reuse_old_result(room):
    submit(room, 0, 1)
    submit(room, 0, 2, None)
    submit(room, 1, 1, publish=False)
    submit(room, 2, 1, "PPF")
    assert room.read() == dict(enrolled=3, submitted=3, **NO_GRADES)


def test_new_grade_after_roster_count_appears_only_on_next_refresh(room, monkeypatch):
    import autograde.instructor_case_insights as insights

    submit(room, 0, 1, "PPFFP")
    original = insights.read_case_insights

    def interleave(db, course, assignment):
        assert db.in_transaction
        submit(room, 1, 1)
        return original(db, course, assignment)

    with monkeypatch.context() as patch:
        patch.setattr(insights, "read_case_insights", interleave)
        first = room.read()
    assert (first["submitted"], first["graded"], first["perfect"]) == (1, 1, 0)
    second = room.read()
    assert (second["submitted"], second["graded"], second["perfect"]) == (2, 2, 1)


def test_unreceipted_request_does_not_count_as_a_submission(room):
    submit(room, 0, 1, None)
    with room.state._write() as db:
        db.execute("DELETE FROM bundle_submission_receipts")
    assert room.read() == dict(enrolled=3, submitted=0, **NO_GRADES)


def test_syntax_special_case_is_distinct_from_unexecuted_tests(room):
    submit(room, 0, 1, "BBBBB")
    assert room.read() == dict(enrolled=3, submitted=1, graded=1, perfect=0, improved=0,
                               focus=None, missed=None, label=None, teachable=False)
    submit(room, 0, 2, "BBBBB", precheck=True)
    assert room.read() == dict(enrolled=3, submitted=1, graded=1, perfect=0, improved=0,
                               focus=0, missed=1, label="실행 전 문법 점검", teachable=True)
    assert precheck_available(room.state, COURSE, TASK)


@pytest.mark.parametrize("room", [{"policy": "score_only"}], indirect=True)
def test_no_grade_or_label_on_score_only_policy(room):
    submit(room, 0, 1, "FFFPP")
    assert room.read() == dict(enrolled=3, submitted=1, **NO_GRADES)


@pytest.mark.parametrize("room", [{"opens": "2999-01-01T00:00:00Z"}, {"package": None}], indirect=True)
def test_unopened_or_non_python_release_is_unavailable(room):
    assert room.read() is None


@pytest.mark.parametrize("problem", ["wrong-role", "expired", "revoked-at-end", "wrong-course", "missing"])
def test_access_must_still_hold_after_projection(room, problem):
    assert room.read()
    if problem == "wrong-role":
        room.scope.principal.role = "assistant"
    elif problem == "expired":
        room.controller._scoped.side_effect = ValueError("private")
    elif problem == "revoked-at-end":
        room.scope.courses.get_course.side_effect = [None, PermissionError("private")]
    elif problem == "wrong-course":
        room.shelf.room["course"] = "wrong"
    else:
        assert class_summary(room.shelf, COOKIES, "missing") is None
        assert class_summary(room.shelf, COOKIES, "../other") is None
        return
    assert room.read() is None


@pytest.mark.parametrize("change", [
    "UPDATE bundle_assignment_releases SET ready=0",
    "UPDATE bundle_assignment_releases SET active=0,ready=0",
    "UPDATE instructor_assignment_drafts SET document_json='{}'",
    "UPDATE instructor_assignment_drafts SET document_json=json_set(document_json,'$.language','cpp')",
    "INSERT INTO instructor_assignment_drafts SELECT 'other',course_key,revision,document_json,"
    "published_assignment_id,created_at,updated_at,deleted_at FROM instructor_assignment_drafts",
])
def test_hidden_ambiguous_or_malformed_coursework_is_not_shown(room, change):
    submit(room, 0, 1)
    with room.state._write() as db:
        db.execute(change)
    assert room.read() is None


def test_unusable_evaluation_never_falls_back_to_hidden_title_or_hint(room):
    submit(room, 0, 1, "PPPFP")
    room.document["tests"][3]["evaluation"] = "<i>private</i>"
    with room.state._write() as db:
        db.execute("UPDATE instructor_assignment_drafts SET document_json=?", (json.dumps(room.document),))
    value = room.read()
    assert value["label"] is None and value["teachable"] and "private" not in json.dumps(value)
