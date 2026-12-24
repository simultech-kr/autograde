"""Scoping the SQLite handle must not cache auth, a queue snapshot or a grade."""
from io import BytesIO
import sqlite3

import pytest

from autograde.course_admin import CourseAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.platform_portal import CourseAPI
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import BundleSubmissionState, PlatformStateStore

from test_learning_checkpoints import accept, ASSIGNMENT
from test_platform_bundle_worker import make_harness
from test_platform_service_bundle import bundle_platform, COURSE, NOW


def _observe(monkeypatch):
    connections, touches, scans = [], [], []
    original = sqlite3.connect

    def trace(sql):
        # A session UPDATE can also appear in trigger traces. Count the
        # committed write scope, as in test_request_session_touches.
        if sql.startswith("BEGIN IMMEDIATE"):
            touches.append(1)
        if sql.startswith("SELECT * FROM admin_courses ORDER BY"):
            scans.append(1)

    def open_database(*args, **kwargs):
        db = original(*args, **kwargs)
        connections.append(db)
        db.set_trace_callback(trace)
        return db

    monkeypatch.setattr(sqlite3, "connect", open_database)
    return connections, touches, scans


def _assert_closed(db):
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        db.execute("SELECT 1")


@pytest.fixture
def accepted(bundle_platform):
    state, _, service, _, _, _, payload = bundle_platform
    token = accept(service)
    api = CourseAPI({COURSE: service}, b"s" * 32)
    reply = api.submit_bundle(token, "runtime-test-001", ASSIGNMENT, BytesIO(payload), len(payload))
    return state, service, api, token, reply["submission"]["submission_id"]


def test_poll_and_result_use_one_fresh_connection_and_one_touch_per_read(accepted, monkeypatch):
    state, _, api, token, sid = accepted
    connections, touches, _ = _observe(monkeypatch)
    assert api.get_submission(token, sid)["submission"]["state"] == "accepted"
    with pytest.raises(PlatformAPIError) as denied:
        api.get_result(token, sid)
    assert (denied.value.status, denied.value.code) == (404, "result_not_available")
    assert len(connections) == len(touches) == 2
    for db in connections:
        _assert_closed(db)

    for status in ("queued", "running"):
        state.transition_bundle_submission(sid, status, at=NOW)
    state.record_bundle_graded_result(sid, result_id="review-result", score=8, max_score=10, at=NOW)
    state.publish_bundle_result(sid, at=NOW)
    connections.clear()
    touches.clear()
    assert api.get_submission(token, sid)["submission"]["state"] == "published"
    assert api.get_result(token, sid)["result"]["score"] == 8
    assert len(touches) == 2
    assert len(connections) == 2 and connections[0] is not connections[1]
    for db in connections:
        _assert_closed(db)


@pytest.mark.parametrize("method", ["get_submission", "get_result"])
def test_poll_requires_assignment_acceptance(bundle_platform, method):
    _, _, service, unbound, _, _, _ = bundle_platform
    api = CourseAPI({COURSE: service}, b"s" * 32)
    with pytest.raises(PlatformAPIError) as denied:
        getattr(api, method)(unbound, "bsub_example")
    assert (denied.value.status, denied.value.code) == (403, "assignment_acceptance_required")


@pytest.mark.parametrize("method", ["get_submission", "get_result"])
def test_poll_rechecks_revocation_within_a_request(accepted, method, monkeypatch):
    state, service, api, token, sid = accepted
    read = getattr(api, method)
    session, _ = service._authorize(token)
    other = PlatformStateStore(state.database, initialize=False)
    original = service.require_assignment_acceptance

    def revoke_after_check(*args, **kwargs):
        scope = original(*args, **kwargs)
        other.revoke_session(session_id=session.session_id, course_key=COURSE, at=NOW)
        return scope

    monkeypatch.setattr(service, "require_assignment_acceptance", revoke_after_check)
    with pytest.raises(PlatformAPIError) as revoked:
        read(token, sid)
    assert (revoked.value.status, revoked.value.code) == (401, "invalid_token")


def test_shared_recovery_and_grading_are_separate_scopes_with_committed_transitions(tmp_path, monkeypatch):
    job = make_harness(tmp_path)
    state = job.state
    with state._write() as db:
        db.execute("INSERT INTO admin_courses(course_key,code,status,created_at,updated_at) "
                   "VALUES (?,?,'active','now','now')", (COURSE, COURSE))
    courses = CourseAdminService(state)
    assert len(courses.list_courses()) >= 2
    registry = CourseRuntimeRegistry(courses, lambda key: (object(), job.processor))
    pool = SharedCourseWorker(state, registry)
    original = job.grader.grade
    with state._connection() as observer:
        connections, _, scans = _observe(monkeypatch)

        def grade(**kwargs):
            assert not connections[-1].in_transaction
            assert observer.execute("SELECT state FROM bundle_submission_requests WHERE submission_id=?",
                                    (job.submission_id,)).fetchone()[0] == "running"
            observer.execute("BEGIN IMMEDIATE")
            observer.rollback()
            return original(**kwargs)

        monkeypatch.setattr(job.grader, "grade", grade)
        assert pool.recover() == 1
        assert len(connections) == len(scans) == 1
        _assert_closed(connections[0])
        assert pool.processor.process(job.submission_id).state == BundleSubmissionState.PUBLISHED
        assert len(connections) == 2
        _assert_closed(connections[1])
        assert pool.recover() == 0
        assert len(connections) == 3 and len(scans) == 2
        _assert_closed(connections[2])
