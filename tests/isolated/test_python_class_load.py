"""Check evidence semantics without starting Nginx or the grading runtime."""
from concurrent.futures import Future
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import threading
from types import SimpleNamespace

import pytest

from autograde.course_admin import CourseAdminService, EnrollmentAdminService
from autograde.platform_auth import verify_student_password
from autograde.platform_state import PlatformStateStore
from autograde.student_registration import StudentRegistration
from python_class_load import _answers, _enroll, _observe, _seconds, _setup_seats, exercise_python_class


def test_concurrent_login_keeps_student_order_despite_out_of_order_downloads():
    last_ready = threading.Event()

    def connect(web, api, course, student, pin, assignment):
        if student == "second":
            last_ready.set()
        else:
            assert last_ready.wait(timeout=3)
        return student, pin

    roster = {"first": "a", "second": "b"}
    clients, durations = _setup_seats(connect, None, None, "course", "assignment", roster, True)
    assert clients == tuple(roster.items())
    assert 0 <= durations["p95"] <= durations["max"]


@pytest.mark.parametrize("origin,prefix,n", [
    ("http://127.0.0.1:20010", "autograde-python-demo-", 20),
    ("https://grade.example.edu:20010", "autograde-python-demo-", 20),
    ("https://127.0.0.1:20010", "regular-install", 20),
    ("https://127.0.0.1:20010", "autograde-python-demo-", 19),
])
def test_load_requires_local_synthetic_course_before_enrollment(tmp_path, origin, prefix, n):
    server = SimpleNamespace(public_base_url=origin)
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path / prefix / "data"))
    session = (server, server, "example", "", {}, admin, None)
    with pytest.raises(ValueError, match="local HTTPS"):
        exercise_python_class(session, "assignment", students=n, connect=None)


def test_fixture_uses_matched_memberships_and_student_specific_archives(tmp_path):
    state = PlatformStateStore(tmp_path / "test.db")
    courses = CourseAdminService(state)
    key = courses.create_course(code="load", name="Synthetic", year=2026, semester="1")["course_key"]
    courses.set_status(key, "active")
    service = EnrollmentAdminService(state, b"fixture")
    pins = _enroll(service, key, 3, {})
    assert len(set(pins.values())) == 3
    members = StudentRegistration(state)
    assert members.eligibility(key) == sorted(pins)
    for student, pin in pins.items():
        account = members.authenticate(student, pin)
        assert account["verified"]
        course, = [item for item in members.summary(account) if item["course_key"] == key]
        assert course["enrolled"] and course["request_status"] == "matched"
        credential = state.get_student_password_credential(course_key=key, student_key=student)
        assert verify_student_password(pin, credential.password_hash)
    a, b = _answers(3)
    assert len(a) == len(b) == 3 and len({key for _, _, key in a + b}) == 6
    for data, digest, _ in a + b:
        assert digest == "sha256:" + hashlib.sha256(data).hexdigest()


def test_running_timestamps_are_observed_before_publication_and_not_inferred(monkeypatch):
    monkeypatch.setattr("python_class_load.time.sleep", lambda _: None)
    completed = Future()
    completed.set_result(None)
    row = dict(submission_id="fixture", state="running", updated_at="2026-12-15T09:00:00.000000Z")
    old = dict(submission_id="old", state="published")
    snapshots = iter([[old, row], [old, dict(row, state="published")], [old, dict(row, state="published")]])

    @contextmanager
    def read():
        yield SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: next(snapshots)))

    state = SimpleNamespace(_connection=read)
    observed = _observe(state, "fixture", {"old"}, [completed])
    assert observed == {"fixture": datetime(2026, 12, 15, 9, tzinfo=timezone.utc)}
    with pytest.raises(AssertionError, match="RUNNING"):
        _observe(state, "fixture", {"old"}, [completed])
    assert _seconds(list(range(20, 0, -1))) == {"p95": 19, "max": 20}
