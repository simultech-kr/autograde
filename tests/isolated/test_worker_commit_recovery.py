"""Kill the real shared worker at SQLite commit boundaries, not a mock queue.

No container, TCP listener or student code is started. A deterministic grader
returns a public score for two known fixture files. The API, archive store,
workspace, queue, admission counters, transactions and recovery are real.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from io import BytesIO
import multiprocessing
import os
from pathlib import Path
import signal
import threading
import time

import pytest

import autograde
from autograde.course_admin import CourseAdminService
from autograde.course_runtime import CourseRuntimeRegistry, SharedCourseWorker
from autograde.grading_recovery import retry_interrupted, retry_interrupted_batch
from autograde.grading_slots import GradingSlots
from autograde.platform_bundle import BundleStore
from autograde.platform_bundle_worker import BundleSubmissionProcessor
from autograde.platform_grader import PublicGradeResult
from autograde.platform_service import PlatformAPIError, StudentPlatformService
from autograde.platform_state import PlatformConflict, PlatformStateStore, utc_iso
from autograde.workspace import WorkspaceBuilder
from test_fixed_stdio_capacity import COURSE, SECRET, create_session

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX worker termination exercise")
IMAGE = "registry.example.invalid/fixture@sha256:" + "e" * 64
ASSIGNMENT = "basn_recovery"
TOKEN = "synthetic-worker-commit-recovery"
GOOD = b"print(42)\n"
PARTIAL = b"print(40)\n"


def _check_import():
    expected = os.environ.get("AUTOGRADE_WORKER_TEST_ROOT")
    if expected:
        assert Path(autograde.__file__).resolve().parent == Path(expected).resolve() / "autograde"


def _consumer(root, submission, boundary, pipe, retry):
    """Only the parent can release a paused commit, by killing this child."""
    _check_import()
    def suspend(phase, row):
        if row is not None and (phase, row["state"]) == boundary:
            pipe.send((phase, row["state"], row["result_id"], row["published_at"] is not None))
            threading.Event().wait()

    class ObservedStore(PlatformStateStore):
        @contextmanager
        def _write(self):
            with super()._write() as db:
                yield db
                if not boundary:
                    return
                row = db.execute("""
                    SELECT r.state,g.result_id,g.published_at
                    FROM bundle_submission_requests r LEFT JOIN bundle_submission_results g
                    ON g.submission_id=r.submission_id WHERE r.submission_id=?
                """, (submission,)).fetchone()
                suspend("before", row)
            suspend("after", row)

    class FixtureGrader:
        def grade(self, *, workspace, runner_image, max_score):
            assert runner_image == IMAGE and max_score == 100
            source = (workspace.submission_path / "main.py").read_bytes()
            score = {GOOD: 100, PARTIAL: 60}[source]
            # The log is closed before entering either commit. A new process
            # can distinguish an unexpected rerun even if its DB write fails.
            with (root / "fixture-calls").open("a") as log:
                print(workspace.workspace_key, score, file=log)
            return PublicGradeResult(score, max_score, {}, ())

    state = ObservedStore(root / "state.sqlite3")
    if retry:
        retry_interrupted(state, **retry)
        raise AssertionError("recovery transaction missed the requested checkpoint")

    def factory(course):
        return None, BundleSubmissionProcessor(
            state=state, course_key=course, workspace_builder=WorkspaceBuilder(root / "workspaces"),
            grader=FixtureGrader(), discard_completed_workspaces=True,
        )

    registry = CourseRuntimeRegistry(CourseAdminService(state), factory)
    worker = SharedCourseWorker(state, registry, worker_count=2, grading_slots=GradingSlots(1),
                                recovery_interval_seconds=0.05)
    worker.start()
    try:
        pipe.recv()
    finally:
        assert worker.stop(timeout=10)


@contextmanager
def _worker(root, submission, boundary=None, *, retry=None):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=_consumer, args=(root, submission, boundary, child, retry))
    process.start()
    child.close()
    try:
        if boundary:
            assert parent.poll(20), f"worker failed to reach {boundary}"
            transaction = parent.recv()
            assert transaction[:2] == boundary
            process.kill()
            process.join(10)
            assert process.exitcode == -signal.SIGKILL
            yield transaction
        else:
            yield process
            parent.send("stop")
            process.join(15)
            assert process.exitcode == 0
    finally:
        parent.close()
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()


def _classroom(root):
    _check_import()
    state = PlatformStateStore(root / "state.sqlite3")
    with state._write() as db:
        now = utc_iso()
        db.execute("""INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                      VALUES(?,?,'active',?,?)""", (COURSE, COURSE, now, now))
    create_session(state, 1, TOKEN)
    store = BundleStore(root / "bundles")

    def archive(name, data):
        folder = root / name
        folder.mkdir()
        (folder / "main.py").write_bytes(data)
        return store.create_from_directory(folder, kind="starter" if name == "starter" else "submission")

    starter = archive("starter", b"# implement\n")
    assessment = root / "assessment"
    assessment.mkdir()
    (assessment / "fixture.txt").write_bytes(b"synthetic only")
    digest = WorkspaceBuilder(root / "workspaces").digest_instructor_tree(assessment, label="assessment")
    state.register_bundle_assignment_release(
        assignment_id=ASSIGNMENT, course_key=COURSE, assignment_key="recovery",
        release_id="recovery-v1", title="Commit recovery",
        starter_path=str(starter.path), starter_digest=starter.digest,
        starter_size_bytes=starter.compressed_bytes,
        assessment_path=str(assessment), assessment_digest=digest.sha256,
        runner_image=IMAGE, rubric_version="v1", max_score=100, result_policy="immediate",
        due_at=datetime.now(timezone.utc) + timedelta(hours=1), ready=True,
    )
    api = StudentPlatformService(
        state=state, server_secret=SECRET, course_key=COURSE,
        public_base_url="http://127.0.0.1:8000", bundle_store=store,
    )
    return api, archive("good", GOOD).path.read_bytes(), archive("partial", PARTIAL).path.read_bytes()


def _submit(api, body, key, *, replay=False):
    reply = api.submit_bundle(TOKEN, key, ASSIGNMENT, BytesIO(body), len(body))
    assert reply["replayed"] is replay
    return reply["submission"]["submission_id"]


def _wait(state, process, sid, status):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        assert process.is_alive(), process.exitcode
        row = state.get_bundle_submission(sid)
        if row.state == status:
            return row
        time.sleep(0.02)
    pytest.fail(f"expected {status}, observed {row.state} with {row.failure_code}")


@pytest.mark.parametrize("phase,transition,visible", [
    ("before", "graded", "running"),
    ("after", "graded", "graded"),
    ("before", "published", "graded"),
    ("after", "published", "published"),
])
def test_restart_before_and_after_sqlite_commit(tmp_path, phase, transition, visible):
    api, good, partial = _classroom(tmp_path)
    first = _submit(api, good, "first-attempt")
    state = api.state
    receipt = state.get_bundle_receipt(first)
    with _worker(tmp_path, first, (phase, transition)) as interrupted:
        _, _, result_id, publication_written = interrupted
        assert result_id and publication_written == (transition == "published")
    assert state.get_bundle_submission(first).state == visible
    with state._connection() as db:
        results = db.execute("SELECT result_id,published_at FROM bundle_submission_results").fetchall()
        if visible == "running":
            assert not results
        else:
            [result] = results
            assert result["result_id"] == result_id
            assert (result["published_at"] is not None) == (visible == "published")
    if visible == "published":
        assert api.get_result(TOKEN, first)["result"]["published_at"] == result["published_at"]
    else:
        with pytest.raises(PlatformAPIError) as error:
            api.get_result(TOKEN, first)
        assert error.value.status == 404 and error.value.code == "result_not_available"

    assert _submit(api, good, "first-attempt", replay=True) == first
    with pytest.raises(PlatformAPIError) as error:
        _submit(api, partial, "first-attempt")
    assert error.value.status == 409 and error.value.code == "idempotency_conflict"
    second = _submit(api, partial, "second-attempt")
    expected = [(first, "100"), (second, "60")]
    with _worker(tmp_path, first) as worker:
        _wait(state, worker, second, "published")
        if visible == "running":
            failure = _wait(state, worker, first, "infra_failed")
            assert failure.failure_code == "worker_interrupted"
            assert api.get_result(TOKEN, second)["result"]["previous_best"] is None
            assert _submit(api, good, "first-attempt", replay=True) == first
            with pytest.raises(PlatformConflict):
                retry_interrupted_batch(state, course_key=COURSE, selections={first: failure.updated_at},
                                        actor_id="synthetic_teacher")

            def confirm(_):
                try:
                    return retry_interrupted(state, course_key=COURSE, submission_id=first,
                                             failure_at=failure.updated_at, actor_id="synthetic_teacher")
                except PlatformConflict:
                    return None

            with ThreadPoolExecutor(4) as confirmations:
                [retry] = filter(None, confirmations.map(confirm, range(4)))
            assert retry.startswith("bretry_")
            expected.append((retry, "100"))
        _wait(state, worker, first, "published")

    original = api.get_result(TOKEN, first)["result"]
    assert original["score"] == 100 and original["previous_best"] is None
    assert (original["result_id"] == result_id) == (visible != "running")
    if visible == "published":
        assert original["published_at"] == result["published_at"]
    latest = api.get_result(TOKEN, second)["result"]
    assert latest["score"] == 60
    assert latest["previous_best"]["score"] == 100 and latest["previous_best"]["submission_id"] == first
    assert _submit(api, good, "first-attempt", replay=True) == first
    assert _submit(api, partial, "second-attempt", replay=True) == second
    assert state.get_bundle_receipt(first) == receipt
    assert api.get_bundle_source(TOKEN, first).path.read_bytes() == good
    assert api.get_bundle_source(TOKEN, second).path.read_bytes() == partial
    attempts = api.get_bundle_history(TOKEN, ASSIGNMENT)["submissions"]
    assert [row["submission_id"] for row in attempts] == [second, first]
    [student] = state.list_bundle_dashboard_rows(course_key=COURSE, assignment_id=ASSIGNMENT)
    assert (student.latest_submission_id, student.latest_score, student.submission_count) == (second, 60, 2)
    with state._connection() as db:
        for table in ("bundle_submission_receipts", "bundle_submission_results"):
            counts = db.execute(f"SELECT submission_id,count(*) FROM {table} GROUP BY submission_id")
            assert dict(counts) == {first: 1, second: 1}
        assert db.execute("SELECT sum(attempts) FROM bundle_submission_admission_counters").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM bundle_grading_retries").fetchone()[0] == len(expected) - 2
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert not state.list_bundle_submissions_for_processing(course_key=COURSE)
    assert not state.list_publishable_bundle_submissions(course_key=COURSE)
    assert [tuple(line.split()) for line in (tmp_path / "fixture-calls").read_text().splitlines()] == expected


@pytest.mark.parametrize("phase", ["before", "after"])
def test_restart_while_authorizing_retry(tmp_path, phase):
    api, good, _ = _classroom(tmp_path)
    state = api.state
    sid = _submit(api, good, "only-attempt")
    receipt = state.get_bundle_receipt(sid)
    with _worker(tmp_path, sid, ("before", "graded")):
        pass
    with _worker(tmp_path, sid) as process:
        failed = _wait(state, process, sid, "infra_failed")
        assert failed.failure_code == "worker_interrupted"
    args = dict(course_key=COURSE, submission_id=sid, failure_at=failed.updated_at,
                actor_id="synthetic_teacher")
    # Kill a separate instructor process just before or after the retry and
    # audit row become visible. No worker is allowed to consume it yet.
    with _worker(tmp_path, sid, (phase, "queued"), retry=args):
        pass
    with state._connection() as db:
        count = db.execute("SELECT count(*) FROM bundle_grading_retries").fetchone()[0]
    current = state.get_bundle_submission(sid)
    if phase == "before":
        assert count == 0 and current == failed
        retry_interrupted(state, **args)
    else:
        assert count == 1 and current.state == "queued"
    with pytest.raises(PlatformConflict):
        retry_interrupted(state, **args)
    with _worker(tmp_path, sid) as process:
        _wait(state, process, sid, "published")
    assert _submit(api, good, "only-attempt", replay=True) == sid
    assert state.get_bundle_receipt(sid) == receipt
    assert api.get_result(TOKEN, sid)["result"]["score"] == 100
    with state._connection() as db:
        [record] = db.execute("SELECT * FROM bundle_grading_retries")
        assert all(record[key] == value for key, value in args.items())
        assert db.execute("SELECT count(*) FROM bundle_submission_results").fetchone()[0] == 1
        assert db.execute("SELECT sum(attempts) FROM bundle_submission_admission_counters").fetchone()[0] == 1
    assert (tmp_path / "fixture-calls").read_text().splitlines() == [f"{sid} 100", f"{record['retry_id']} 100"]
