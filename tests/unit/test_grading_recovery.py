"""The instructor recovery path cannot become a general-purpose regrade."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import sqlite3

import pytest

from autograde import platform_state
from autograde.grading_recovery import interrupted_submissions, recovery_details, retry_interrupted
from autograde.platform_grader import InfrastructureGradingError
from autograde.platform_state import PlatformConflict, PlatformNotFound, PlatformStateStore, ResultPolicy
from autograde.workspace import workspace_staging_name
from test_platform_bundle_worker import make_harness, COURSE, NOW
from test_course_privacy_archive import setup  # synthetic managed data root


def active_course(tmp_path, **kwargs):
    h = make_harness(tmp_path, **kwargs)
    with h.state._write() as db:
        db.execute("INSERT INTO admin_courses(course_key,code,status,created_at,updated_at) VALUES(?,?,'active','now','now')",
                   (COURSE, COURSE))
    return h


def prepare(tmp_path, **kwargs):
    h = active_course(tmp_path, **kwargs)
    for step in ('queued', 'running'):
        h.state.transition_bundle_submission(h.submission_id, step)
    return h


def interrupt(h):
    assert h.processor.process(h.submission_id).state == 'infra_failed'
    row = h.state.get_bundle_submission(h.submission_id)
    assert row.failure_code == 'worker_interrupted'
    return dict(submission_id=h.submission_id, course_key=COURSE, actor_id='ins_01', failure_at=row.updated_at)


def test_interrupted_v26_upgrade_without_resubmission(tmp_path, monkeypatch):
    with monkeypatch.context() as context:
        context.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 26)
        h = prepare(tmp_path, result_policy=ResultPolicy.MANUAL)
        args = interrupt(h)
        assert h.state.schema_version() == 26
    receipt = h.state.get_bundle_receipt(h.submission_id)
    state = PlatformStateStore(h.state.database)
    assert state.schema_version() == PlatformStateStore.LATEST_SCHEMA_VERSION
    assert state.list_bundle_submissions_for_processing(course_key=COURSE) == []
    assert interrupted_submissions(state, COURSE)[0]['submission_id'] == h.submission_id
    assert not interrupted_submissions(state, 'come2201')
    retry_id = retry_interrupted(state, **args)
    assert state.bundle_grading_inputs(h.submission_id) == (receipt, retry_id)
    assert h.processor.process(h.submission_id).state == 'graded'
    assert h.grader.calls == 1 and not h.processor.process(h.submission_id).changed
    assert state.get_bundle_receipt(h.submission_id) == receipt
    with state._connection() as db:
        assert db.execute('SELECT published_at FROM bundle_submission_results').fetchone()[0] is None
        assert db.execute('SELECT attempts FROM bundle_submission_admission_counters').fetchone()[0] == 1
    with pytest.raises(PlatformConflict):
        retry_interrupted(state, **args)


@pytest.mark.parametrize('code,phase', [
    ('sandbox_create_failed', 'bundle_sandbox_create_failed'),
    ('PRIVATE_unknown', 'bundle_sandbox_execution_failed'),
])
def test_sandbox_outage_preserves_receipt_and_redacts_logs(tmp_path, capsys, code, phase):
    h = active_course(tmp_path, grader_error=InfrastructureGradingError(code, 'PRIVATE message'))
    receipt = h.state.get_bundle_receipt(h.submission_id)
    assert h.processor.process(h.submission_id).state == 'infra_failed'
    failed = h.state.get_bundle_submission(h.submission_id)
    assert failed.failure_code == 'sandbox_execution_failed'
    log = capsys.readouterr().err
    assert phase in log and 'PRIVATE' not in log and 'PRIVATE' not in failed.failure_message
    assert interrupted_submissions(h.state, COURSE)[0]['submission_id'] == h.submission_id
    h.grader.error = None
    assert not h.processor.process(h.submission_id).changed and h.grader.calls == 1
    retry_interrupted(h.state, course_key=COURSE, submission_id=h.submission_id,
                      failure_at=failed.updated_at, actor_id='ins_01')
    assert h.processor.process(h.submission_id).state == 'published'
    assert h.grader.calls == 2 and h.state.get_bundle_receipt(h.submission_id) == receipt
    with h.state._connection() as db:
        assert db.execute('SELECT failure_code FROM bundle_grading_retries').fetchone()[0] == failed.failure_code
        assert db.execute('SELECT COUNT(*) FROM bundle_submission_results').fetchone()[0] == 1
        assert db.execute('SELECT attempts FROM bundle_submission_admission_counters').fetchone()[0] == 1


def test_repeated_failure_tick_requires_a_fresh_confirmation_after_restart(tmp_path):
    h = prepare(tmp_path)
    first = interrupt(h)
    retry_interrupted(h.state, **first)
    for tick in (1, 2):
        # The worker restarts at exactly the same wall time. Earlier forms
        # stay stale, while the newly confirmed failure is still recoverable.
        h.state.transition_bundle_submission(h.submission_id, 'running')
        current = interrupt(h)
        assert current['failure_at'] == f'2026-09-02T03:02:00.{tick:06d}Z'
        reopened = platform_state.PlatformStateStore(h.state.database)
        with pytest.raises(PlatformConflict):
            retry_interrupted(reopened, **first)
        retry_interrupted(reopened, **current)
    h.state.transition_bundle_submission(h.submission_id, 'running')
    h.processor._now = lambda: NOW + timedelta(minutes=1)
    earlier = interrupt(h)
    assert earlier['failure_at'] == '2026-09-02T03:01:00.000000Z'
    retry_interrupted(h.state, **earlier)
    assert h.processor.process(h.submission_id).state == 'published'
    assert h.grader.calls == 1


def test_double_click_then_second_interruption_requires_fresh_confirmation(tmp_path):
    h = prepare(tmp_path)
    args = interrupt(h)

    def request(_):
        try:
            return retry_interrupted(h.state, **args)
        except PlatformConflict:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        [first] = filter(None, pool.map(request, range(6)))
    assert first.startswith('bretry_')
    h.state.transition_bundle_submission(h.submission_id, 'running')
    assert request(None) is None
    h.processor._now = lambda: NOW + timedelta(minutes=8)
    second = interrupt(h)
    assert request(None) is None
    new_id = retry_interrupted(h.state, **second)
    assert first != new_id
    assert recovery_details(h.state, COURSE, h.submission_id)['retries'] == 2
    assert h.processor.process(h.submission_id).state == 'published'
    assert (h.builder.root / new_id).is_dir() and h.grader.calls == 1
    assert request(None) is None
    with h.state._connection() as db:
        assert db.execute('SELECT COUNT(*) FROM bundle_submission_results').fetchone()[0] == 1


@pytest.mark.parametrize('change', [
    "UPDATE admin_courses SET status='preparation'",
    "UPDATE bundle_assignment_releases SET active=0,ready=0",
    "UPDATE bundle_submission_requests SET failure_code='assessment_execution_failed'",
    "UPDATE bundle_submission_requests SET state='running'",
    "UPDATE bundle_submission_requests SET state='published'",
    "UPDATE bundle_submission_requests SET source_digest='mismatch'",
    "DELETE FROM bundle_submission_receipts",
    """INSERT INTO bundle_submission_results SELECT 'r',submission_id,student_id,source_digest,
       10,10,'{}','[]','now',NULL FROM bundle_submission_requests""",
])
def test_ineligible_submission_is_never_executed(tmp_path, change):
    h = prepare(tmp_path)
    args = interrupt(h)
    with pytest.raises(PlatformNotFound):
        retry_interrupted(h.state, **{**args, 'course_key': 'come2201'})
    with h.state._write() as db:
        db.execute(change)
    with pytest.raises(PlatformConflict):
        retry_interrupted(h.state, **args)
    with h.state._connection() as db:
        assert not db.execute('SELECT * FROM bundle_grading_retries').fetchall()
    assert h.grader.calls == 0


def test_queue_and_audit_share_a_transaction(tmp_path):
    h = prepare(tmp_path)
    args = interrupt(h)
    with h.state._write() as db:
        db.execute("""CREATE TRIGGER synthetic_failure BEFORE UPDATE ON bundle_submission_requests
                      BEGIN SELECT RAISE(ABORT,'synthetic'); END""")
    with pytest.raises(sqlite3.IntegrityError, match='synthetic'):
        retry_interrupted(h.state, **args)
    details = recovery_details(h.state, COURSE, h.submission_id)
    assert details['interrupted'] and not details['retries']


@pytest.mark.parametrize('operation', ['archive', 'delete'])
def test_forget_retries_and_unpublished_extractions_with_course(setup, operation):
    from test_course_privacy_archive import close_course, put, receipt, release, student

    paths, state, courses, _ = setup
    submission = 'bsub_original'
    receipt(setup, submission, student(setup, 'learner-1'), release(setup))
    retry_id = 'bretry_synthetic'
    with state._write() as db:
        db.execute("INSERT INTO bundle_grading_retries VALUES (?,?,'come2201','earlier','worker_interrupted','teacher','now')",
                   (retry_id, submission))
    retained = put(paths, 'workspaces/' + workspace_staging_name('bsub_unrelated') + '/submission/main.py', 'retain')
    removed = [put(paths, 'workspaces/' + name + '/submission/main.py', 'private')
               for key in (submission, retry_id) for name in (key, workspace_staging_name(key))]
    close_course(courses, operation)
    assert all(not path.exists() for path in removed)
    assert retained.read_text() == 'retain'
    with state._connection() as db:
        assert not db.execute('SELECT * FROM bundle_grading_retries').fetchall()
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
