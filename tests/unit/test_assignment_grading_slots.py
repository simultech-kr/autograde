"""The authoring worker must wait for OCI capacity before claiming a durable job."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import sqlite3
import threading

import pytest

from autograde.assignment_admin import AssignmentAdminService, initialize_assignment_admin
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


class Slots:
    def __init__(self):
        self.waiting = threading.Event()
        self.available = threading.Event()
        self.cancel = None
        self.held = False

    @contextmanager
    def acquire(self, *, cancel):
        self.cancel = cancel
        self.waiting.set()
        while not cancel.is_set() and not self.available.wait(0.01):
            pass
        self.held = not cancel.is_set()
        try:
            yield self.held
        finally:
            self.held = False


@pytest.fixture
def admin(tmp_path):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    state = PlatformStateStore(paths.database)
    initialize_assignment_admin(state)
    return AssignmentAdminService(state, paths, grading_slots=Slots())


def enqueue(admin):
    draft = admin.create_draft("come2201", language="c")
    return admin.queue_check("come2201", draft["draft_id"], draft["revision"], True)


def test_empty_poll_does_not_queue_behind_students_or_acquire_write_lock(admin, monkeypatch):
    monkeypatch.setattr(admin.grading_slots, "acquire", lambda **kw: pytest.fail("unnecessary wait"))
    monkeypatch.setattr(admin.state, "_write", lambda: pytest.fail("unnecessary write"))
    assert admin.run_one() is False


def test_shutdown_while_waiting_preserves_queued_job_without_locking_sqlite(admin, monkeypatch):
    job = enqueue(admin)
    slots = admin.grading_slots
    admin.start()
    try:
        assert slots.waiting.wait(5) and slots.cancel is admin._stop
        with closing(sqlite3.connect(admin.state.database, timeout=0)) as other_writer:
            other_writer.execute("BEGIN IMMEDIATE")
            assert other_writer.execute(
                "SELECT status,started_at FROM instructor_assignment_jobs WHERE job_id=?", (job["job_id"],)
            ).fetchone() == ("queued", None)
        assert admin.stop(timeout=2)
    finally:
        slots.available.set()
        admin.stop()
    assert admin.get_check("come2201", job["job_id"]) == job
    # A fresh service can resume the same job, without an interrupted attempt.
    resumed = AssignmentAdminService(admin.state, admin.paths, grading_slots=slots)
    monkeypatch.setattr(resumed, "_validate", lambda claimed: (None, {}))
    assert resumed.run_one() is True
    assert resumed.get_check("come2201", job["job_id"])["status"] == "succeeded"


@pytest.mark.parametrize("fails", [False, True])
def test_validation_runs_inside_slot_and_releases_it_on_error(admin, monkeypatch, fails):
    job = enqueue(admin)
    slots = admin.grading_slots
    slots.available.set()
    observed = []

    def validate(claimed):
        observed.append((claimed["job_id"], slots.held, admin.get_check("come2201", job["job_id"])["status"]))
        if fails:
            raise OSError("grader unavailable")
        return None, {}

    monkeypatch.setattr(admin, "_validate", validate)
    assert admin.run_one() is True
    assert observed == [(job["job_id"], True, "running")]
    assert not slots.held
    assert admin.get_check("come2201", job["job_id"])["status"] == ("failed" if fails else "succeeded")


def test_committed_queue_is_rechecked_after_slot_wait(admin, monkeypatch):
    job = enqueue(admin)
    slots = admin.grading_slots
    monkeypatch.setattr(admin, "_validate", lambda *_: pytest.fail("cancelled job was claimed"))
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(admin.run_one)
        try:
            assert slots.waiting.wait(5)
            with admin.state._write() as conn:
                conn.execute("UPDATE instructor_assignment_jobs SET status='interrupted' WHERE job_id=?",
                             (job["job_id"],))
        finally:
            slots.available.set()
        assert pending.result(timeout=5) is False
    assert not slots.held
    assert admin.get_check("come2201", job["job_id"])["started_at"] is None
