"""Current requirements exclude validation artifacts without losing submissions."""
from datetime import timedelta

import pytest

from autograde.assignment_admin import AssignmentAdminService
from autograde.course_admin import CourseAdminService
from autograde.classroom_state import ClassroomState
from autograde.domain import utc_iso
from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog, has_results_view
from autograde.instructor_results_query import CourseResultsQuery
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import BundleSubmissionState, PlatformStateStore
from autograde.settings import AppPaths
from test_bundle_platform_state import BundleFixture, COURSE, NOW


@pytest.fixture
def dashboard(tmp_path):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    with state._write() as db:
        db.execute(
            "INSERT INTO admin_courses "
            "(course_key,code,status,created_at,updated_at) VALUES (?,?,'active',?,?)",
            (COURSE, COURSE, NOW.isoformat(), NOW.isoformat()),
        )
    return BundleFixture(state), CourseAdminService(state), AssignmentAdminService(state, paths)


def overview(courses, course=COURSE):
    return next(item for item in courses.management_overview() if item["course_key"] == course)


def test_interruption_counts_and_snapshot_distinguish_superseded_attempts(dashboard):
    student, _, _ = dashboard
    store = student.store
    assignment = student.assignment().assignment_id
    other = student.assignment(assignment_id="other", assignment_key="other")
    reader = CourseResultsQuery(store)
    watch = {"progress_only": "1", "assignment_id": assignment}
    base = NOW + timedelta(minutes=1)

    def interrupt(sid, reason):
        store.transition_bundle_submission(sid, "queued", at=base)
        store.transition_bundle_submission(sid, "running", at=base)
        store.transition_bundle_submission(sid, "infra_failed", failure_code=reason,
                                           failure_message="private-diagnostic", at=base)

    older = student.submit(at=base).request.submission_id
    interrupt(older, "worker_interrupted")
    first = reader.read(COURSE, {"assignment_id": assignment})
    assert first["rows"][0]["interrupted"] is True
    assert first["grading_progress"]["interrupted"] == {"latest": 1, "earlier": 0}
    assert "private-diagnostic" not in str(first) and "worker_interrupted" not in str(first)
    latest = student.submit(submission_id="latest", receipt_id="latest-r", key="second",
                            source_digest="c"*64, at=base).request.submission_id
    interrupt(latest, "sandbox_execution_failed")
    progress = reader.read(COURSE, watch)["grading_progress"]
    assert progress["interrupted"] == {"latest": 1, "earlier": 1}
    assert progress["submitted"] == 1 and progress["waiting"] == progress["running"] == 0
    empty = reader.read(COURSE, {"student": "no-match", "activity": "1"})
    assert not empty["rows"] and empty["grading_progress"]["interrupted"] == progress["interrupted"]
    assert "interrupted" not in reader.read(COURSE, {**watch, "assignment_id": other.assignment_id})["grading_progress"]
    assert "interrupted" not in reader.read("empty", {"progress_only": "1"})["grading_progress"]
    # The generic failure state is unchanged. Its recovery classification changed.
    with store._write() as db:
        db.execute("UPDATE bundle_submission_requests SET failure_code='other' WHERE submission_id=?", (latest,))
    changed = reader.read(COURSE, {})
    assert changed["version"] != empty["version"] and "interrupted" not in changed["rows"][0]
    assert changed["grading_progress"]["interrupted"] == {"latest": 0, "earlier": 1}
    assert not set(changed["summary"]).intersection({"latest_interrupted", "earlier_interrupted"})


def test_progress_activity_ages_retries_and_counts_prior_jobs_once(dashboard, monkeypatch):
    from autograde import grading_recovery, instructor_results_query
    from autograde.operations import active_grading_times

    student, _, _ = dashboard
    store = student.store
    assignment = student.assignment().assignment_id
    other = student.assignment(assignment_id="other", assignment_key="other")
    base = NOW + timedelta(minutes=1)
    now = base + timedelta(hours=1)
    monkeypatch.setattr(instructor_results_query, "utc_iso", lambda value=None: utc_iso(value or now))
    reader = CourseResultsQuery(store)
    watch = {"progress_only": "1", "assignment_id": assignment, "activity": "1"}
    older = student.submit(at=base).request.submission_id
    store.transition_bundle_submission(older, "queued", at=base)
    store.transition_bundle_submission(older, "running", at=base)
    latest = student.submit(submission_id="latest", receipt_id="latest-r", key="second", source_digest="c"*64,
                            at=base + timedelta(seconds=1)).request.submission_id
    store.transition_bundle_submission(latest, "queued", at=base + timedelta(seconds=2))
    receipt = store.get_bundle_receipt(older)
    for delay in (301, 3):
        retry = now - timedelta(seconds=delay)
        failure = store.transition_bundle_submission(older, "infra_failed", failure_code="worker_interrupted",
            failure_message="interrupted", at=retry - timedelta(seconds=1))
        monkeypatch.setattr(grading_recovery, "utc_iso", lambda: utc_iso(retry))
        grading_recovery.retry_interrupted(store, course_key=COURSE, submission_id=older,
                                           failure_at=failure.updated_at, actor_id="private-actor")
        if delay == 301:
            store.transition_bundle_submission(older, "running", at=retry + timedelta(seconds=1))
    store.transition_bundle_submission(latest, "running", at=now-timedelta(seconds=1))
    first = reader.read(COURSE, watch)
    snapshot = first["grading_progress"]
    assert snapshot["waiting"] == 0 and snapshot["running"] == 1
    assert snapshot["oldest_pending_at"] == utc_iso(base + timedelta(seconds=1))
    assert snapshot["activity"] == {
        "waiting": {"count": 1, "oldest_seconds": 3, "delayed": 0, "unknown": 0},
        "running": {"count": 1, "oldest_seconds": 1, "delayed": 0, "unknown": 0},
        "unconfirmed": 0, "finished_last_120s": 0}
    assert store.get_bundle_receipt(older) == receipt
    with store._connection() as db:
        operations = active_grading_times(db, now)
    assert (operations["oldest_wait_seconds"], operations["oldest_running_seconds"]) == (3, 1)
    assert "activity" not in reader.read(COURSE, {"assignment_id": assignment})["grading_progress"]
    assert "activity" not in reader.read(COURSE, {**watch, "assignment_id": other.assignment_id})["grading_progress"]
    assert reader.read(COURSE, {"activity": "1", "student": "no-match"})["grading_progress"]["activity"] == snapshot["activity"]
    now += timedelta(seconds=117)
    second = reader.read(COURSE, watch)
    assert second["version"] == first["version"]
    assert second["grading_progress"]["activity"]["waiting"]["delayed"] == 1
    assert second["grading_progress"]["activity"]["running"]["delayed"] == 0
    store.record_bundle_graded_result(latest, result_id="done", score=9, max_score=10, at=now)
    active = reader.read(COURSE, watch)["grading_progress"]
    assert active["awaiting_publication"] == 1 and active["waiting"] == active["running"] == 0
    assert active["activity"]["waiting"]["count"] == active["activity"]["finished_last_120s"] == 1
    now += timedelta(seconds=120)
    store.publish_bundle_result(latest, at=now)
    assert reader.read(COURSE, watch)["grading_progress"]["activity"]["finished_last_120s"] == 0
    with store._write() as db:
        db.execute("UPDATE platform_enrollments SET active=0 WHERE course_key=?", (COURSE,))
    assert "activity" not in reader.read(COURSE, watch)["grading_progress"]


def test_progress_activity_reports_unknown_clocks_without_fabricating_duration(dashboard, monkeypatch):
    student, _, _ = dashboard
    student.assignment()
    store = student.store
    sid = student.submit().request.submission_id
    store.transition_bundle_submission(sid, "queued", at=NOW+timedelta(minutes=1))
    store.transition_bundle_submission(sid, "running", at=NOW+timedelta(minutes=5))
    monkeypatch.setattr("autograde.instructor_results_query.utc_iso",
                        lambda value=None: utc_iso(value or NOW+timedelta(minutes=3)))
    reader = CourseResultsQuery(store)
    for clock in [utc_iso(NOW+timedelta(minutes=5)), "invalid-time"]:
        with store._write() as db:
            db.execute("UPDATE bundle_submission_requests SET updated_at=? WHERE submission_id=?", (clock, sid))
        p = reader.read(COURSE, {"progress_only": "1", "activity": "1"})["grading_progress"]
        assert p["activity"]["running"] == {"count": 1, "oldest_seconds": None, "delayed": 0, "unknown": 1}


def test_open_boundary_refreshes_results_without_a_write_and_keeps_closed_work(dashboard, monkeypatch):
    student, courses, _ = dashboard
    state = student.store
    opened = student.assignment(assignment_id="first", assignment_key="first", opens_at=None)
    start = NOW + timedelta(days=8)
    future = student.assignment(assignment_id="next", assignment_key="next", opens_at=start,
                                due_at=start + timedelta(hours=2))
    selected = {"assignment_id": future.assignment_id}
    moment = start - timedelta(microseconds=1)
    for module in ("course_admin", "instructor_assignment_catalog", "instructor_results_query"):
        monkeypatch.setattr("autograde." + module + ".utc_iso", lambda: utc_iso(moment))
    results = CourseResultsQuery(state)
    catalog = InstructorAssignmentCatalog(state)

    def verify(ids):
        counts = overview(courses)
        assert (counts["active_assignments"], counts["expected"], counts["not_submitted"]) == (len(ids),) * 3
        page = results.read(COURSE, {"status": "unsubmitted"})
        assert page["summary"]["unsubmitted"] == page["total"] == len(ids)
        assert [a["assignment_id"] for a in page["assignments"]] == ids
        assert [r.assignment_id for r in state.list_bundle_dashboard_rows(course_key=COURSE, at=moment)] == ids
        room = ClassroomState(state).snapshot(COURSE, at=moment)
        assert [a["assignment_id"] for a in room["assignments"]] == ids
        assert has_results_view(catalog.get_release(COURSE, future.assignment_id)) == (len(ids) == 2)
        assert results.read(COURSE, {"progress_only": "1"})["version"] == page["version"]
        return page["version"]

    before = verify([opened.assignment_id])
    assert state.list_bundle_dashboard_rows(course_key=COURSE, at=moment, **selected) == []
    for query in (selected, {**selected, "progress_only": "1"}):
        with pytest.raises(PlatformAPIError) as denied:
            results.read(COURSE, query)
        assert denied.value.code == "not_found"
    moment = start
    after = verify([opened.assignment_id, future.assignment_id])
    assert after != before
    with pytest.raises(PlatformAPIError) as stale:
        results.read(COURSE, {"version": before, "page": "2"})
    assert stale.value.code == "result_set_changed"
    assert results.read(COURSE, selected)["summary"]["unsubmitted"] == 1
    moment = start + timedelta(hours=3)
    assert verify([opened.assignment_id, future.assignment_id]) == after


def test_clock_rollback_keeps_recorded_history_without_a_missing_student(dashboard, monkeypatch):
    student, courses, _ = dashboard
    state = student.store
    assignment = student.assignment()
    BundleFixture(state, student_key="s002", token_character="2", suffix="2")
    receipt = student.submit().request
    earlier = NOW - timedelta(seconds=1)
    for module in ("course_admin", "instructor_results_query"):
        monkeypatch.setattr("autograde." + module + ".utc_iso", lambda: utc_iso(earlier))
    counts = overview(courses)
    assert counts["submitted"] == counts["expected"] == counts["not_submitted"] == 0
    row, = state.list_bundle_dashboard_rows(course_key=COURSE, at=earlier)
    assert row.latest_submission_id == receipt.submission_id
    result = CourseResultsQuery(state).read(COURSE, {"assignment_id": assignment.assignment_id})
    assert result["total"] == 1 and result["summary"]["unsubmitted"] == 0
    assert result["assignments"][0]["unsubmitted"] is None
    assert result["rows"][0]["submission_id"] == receipt.submission_id


def test_repeated_web_validation_creates_only_one_published_requirement(dashboard):
    student, courses, admin = dashboard
    draft = admin.create_draft(COURSE, language="c")
    first = admin.queue_check(COURSE, draft["draft_id"], draft["revision"], True)
    assert admin.run_one()
    assert admin.get_check(COURSE, first["job_id"])["status"] == "succeeded"
    assert student.store.list_bundle_dashboard_rows(course_key=COURSE) == []
    assert overview(courses)["expected"] == 0

    revised = admin.update_draft(COURSE, draft["draft_id"], draft["revision"], title="Rechecked")
    second = admin.queue_check(COURSE, draft["draft_id"], revised["revision"], True)
    assert admin.run_one()
    assert admin.get_check(COURSE, second["job_id"])["status"] == "succeeded"
    assert student.store.list_bundle_dashboard_rows(course_key=COURSE) == []
    assert overview(courses)["active_assignments"] == 0

    published = admin.publish(COURSE, draft["draft_id"], revised["revision"])
    rows = student.store.list_bundle_dashboard_rows(course_key=COURSE)
    assert [(row.student_key, row.assignment_id, row.submission_count) for row in rows] == [
        (student.student.student_key, published.assignment_id, 0)
    ]
    counts = overview(courses)
    assert (counts["active_assignments"], counts["expected"], counts["not_submitted"]) == (1, 1, 1)
    assert counts["submitted"] == counts["completed"] == 0


def test_hidden_assignment_keeps_only_actual_latest_submissions(dashboard):
    student, courses, _ = dashboard
    state = student.store
    assignment = student.assignment()
    BundleFixture(state, student_key="s002", token_character="2", suffix="2")
    first = student.submit().request
    state.transition_bundle_submission(first.submission_id, "queued", at=NOW)
    state.transition_bundle_submission(first.submission_id, "running", at=NOW)
    state.record_bundle_graded_result(first.submission_id, result_id="result", score=10, max_score=10, at=NOW)
    state.publish_bundle_result(first.submission_id, at=NOW)
    assert overview(courses)["completed"] == 1

    latest = student.submit(submission_id="latest", receipt_id="receipt-latest", key="latest",
                            at=NOW + timedelta(minutes=2)).request
    assert overview(courses)["submitted"] == 1
    assert overview(courses)["waiting"] == 1
    state.set_bundle_assignment_availability(assignment.assignment_id, course_key=COURSE, ready=False)

    rows = state.list_bundle_dashboard_rows(course_key=COURSE)
    assert len(rows) == 1
    assert rows[0].student_key == "s001"
    assert rows[0].submission_count == 2
    assert rows[0].latest_submission_id == latest.submission_id
    assert rows[0].latest_state == BundleSubmissionState.ACCEPTED
    assert state.get_bundle_submission(first.submission_id).state == BundleSubmissionState.PUBLISHED
    counts = overview(courses)
    assert all(counts[key] == 0 for key in (
        "active_assignments", "expected", "submitted", "completed", "waiting", "not_submitted"
    ))

    # A newly visible requirement does not inherit completion from hidden work.
    student.assignment(assignment_id="current", assignment_key="current")
    rows = state.list_bundle_dashboard_rows(course_key=COURSE)
    assert len(rows) == 3
    counts = overview(courses)
    assert (counts["active_assignments"], counts["expected"], counts["not_submitted"]) == (1, 2, 2)
    assert counts["submitted"] == counts["completed"] == 0


def test_assignment_selection_and_inactive_opt_in_preserve_review_scope(dashboard):
    student, _, _ = dashboard
    state = student.store
    assignment = student.assignment()
    BundleFixture(state, student_key="s002", token_character="2", suffix="2")
    student.submit()
    state.set_bundle_assignment_availability(assignment.assignment_id, course_key=COURSE, ready=False)
    selected = dict(course_key=COURSE, assignment_id=assignment.assignment_id)
    assert len(state.list_bundle_dashboard_rows(**selected)) == 2
    state.set_bundle_assignment_availability(assignment.assignment_id, course_key=COURSE, active=False)
    assert state.list_bundle_dashboard_rows(course_key=COURSE) == []
    assert state.list_bundle_dashboard_rows(**selected) == []
    assert len(state.list_bundle_dashboard_rows(course_key=COURSE, include_inactive_assignments=True)) == 1
    assert len(state.list_bundle_dashboard_rows(**selected, include_inactive_assignments=True)) == 2


def test_latest_submitted_students_precede_unsubmitted_before_limit(dashboard):
    student, _, _ = dashboard
    state = student.store
    student.assignment()
    earlier = BundleFixture(state, student_key="s002", token_character="2", suffix="2")
    latest = BundleFixture(state, student_key="s999", token_character="3", suffix="3")
    earlier.submit(submission_id="earlier", receipt_id="receipt-earlier", key="earlier",
                   at=NOW + timedelta(minutes=1))
    latest.submit(submission_id="latest", receipt_id="receipt-latest", key="latest",
                  at=NOW + timedelta(minutes=2))
    assert [row.student_key for row in state.list_bundle_dashboard_rows(course_key=COURSE)] == [
        "s999", "s002", "s001"
    ]
    assert [row.student_key for row in state.list_bundle_dashboard_rows(course_key=COURSE, limit=1)] == ["s999"]


def test_current_requirements_and_history_do_not_leak_across_courses(dashboard):
    student, courses, _ = dashboard
    state = student.store
    assignment = student.assignment()
    student.submit()
    state.set_bundle_assignment_availability(assignment.assignment_id, course_key=COURSE, ready=False)
    state.upsert_enrollment(student_id=student.student.id, course_key="come2201", at=NOW)
    fields = (
        "assignment_key", "title", "starter_path", "starter_digest", "starter_size_bytes",
        "assessment_path", "assessment_digest", "runner_image", "rubric_version", "max_score", "result_policy",
    )
    state.register_bundle_assignment_release(
        assignment_id="other-course", course_key="come2201", release_id="other-v1", ready=True,
        **{field: getattr(assignment, field) for field in fields},
    )
    rows = state.list_bundle_dashboard_rows(course_key="come2201")
    assert [(row.assignment_id, row.submission_count) for row in rows] == [("other-course", 0)]
    assert overview(courses)["expected"] == overview(courses)["submitted"] == 0
    other = overview(courses, "come2201")
    assert (other["expected"], other["not_submitted"], other["submitted"]) == (1, 1, 0)
    assert state.list_bundle_dashboard_rows(course_key="come2201", assignment_id=assignment.assignment_id) == []

    state.upsert_enrollment(student_id=student.student.id, course_key=COURSE, active=False)
    assert state.list_bundle_dashboard_rows(course_key=COURSE) == []
    assert len(state.list_bundle_dashboard_rows(course_key="come2201")) == 1
