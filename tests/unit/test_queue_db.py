"""Exercise the read-only operator against real worker transactions and SQLite WAL."""
from datetime import timedelta
import os
import sqlite3

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu operator", allow_module_level=True)

from scripts.portal_setup import queue_db as q
from test_grading_recovery import prepare, interrupt, retry_interrupted, COURSE, NOW, ResultPolicy


def setup_db(path, **kwargs):
    path = path.resolve()
    path.chmod(0o700)
    h = prepare(path, **kwargs)
    return h, h.state.database, q.Observer(COURSE)


def run_sql(h, text):
    with h.state._write() as db:
        db.execute(text)


@pytest.mark.parametrize("manual", [True, False])
def test_only_original_receipt_and_audited_retry_can_complete(tmp_path, manual):
    h, path, watch = setup_db(tmp_path, result_policy=ResultPolicy.MANUAL if manual else ResultPolicy.IMMEDIATE)
    assert watch.sample(path)[0]["running"] == 1
    first = interrupt(h)
    counts, follow = watch.sample(path)
    assert counts["latest"] == sum(counts.values()) == 1 and follow["unresolved"] == 1
    retry_interrupted(h.state, **first)
    assert watch.sample(path)[0]["waiting"] == 1
    h.state.transition_bundle_submission(h.submission_id, "running")
    h.processor._now = lambda: NOW + timedelta(minutes=8)
    second = interrupt(h)
    assert watch.sample(path)[0]["latest"] == 1
    retry_interrupted(h.state, **second)
    h.processor.process(h.submission_id)
    counts, follow = watch.sample(path)
    assert not any(counts.values())
    assert follow == dict(tracked=1, completed=1, held=int(manual), published=int(not manual), unresolved=0)
    assert q.Observer().sample(path)[1]["tracked"] == 0  # A new check cannot claim a recovery.
    if manual:
        h.state.publish_bundle_result(h.submission_id, at=NOW + timedelta(minutes=9))
        assert watch.sample(path)[1]["published"] == 1
    assert h.grader.calls == 1


def test_later_answer_with_same_timestamp_never_clears_previous_interruption(tmp_path):
    h, path, watch = setup_db(tmp_path)
    original = interrupt(h)
    assert watch.sample(path)[0]["latest"] == 1
    h.state.create_accepted_bundle_submission(
        submission_id="bundle_sub_02", receipt_id="bundle_rcp_02", access_token_hash=h.token,
        course_key=COURSE, assignment_id="bundle_asn_01", idempotency_key="bundle-idempotency-02",
        request_hash="a"*64, source_path="/immutable/submissions/bundle_sub_02.tar.gz",
        source_digest="b"*64, source_size_bytes=4321, at=NOW + timedelta(minutes=1))
    counts, follow = watch.sample(path)
    assert counts["older"] == counts["waiting"] == 1 and not counts["latest"]
    assert follow["tracked"] == 2
    h.state.transition_bundle_submission("bundle_sub_02", "queued")
    h.state.transition_bundle_submission("bundle_sub_02", "running")
    h.state.record_bundle_graded_result("bundle_sub_02", result_id="res_02", score=5, max_score=10,
                                        rubric={}, diagnostics=[], at=NOW + timedelta(minutes=3))
    counts, follow = watch.sample(path)
    assert counts["older"] == 1 and follow["unresolved"] == 1 and follow["held"] == 1
    retry_interrupted(h.state, **original)
    h.processor.process(h.submission_id)
    assert watch.sample(path)[1] == dict(tracked=2, completed=2, published=1, held=1, unresolved=0)


@pytest.mark.parametrize("sql", [
    "DELETE FROM bundle_submission_receipts",
    "UPDATE bundle_submission_requests SET failure_code='submission_receipt_missing'",
    "UPDATE bundle_submission_requests SET source_digest='another'",
    "UPDATE bundle_submission_requests SET state='queued'",
    "UPDATE bundle_submission_requests SET state='published'",
    "INSERT INTO bundle_grading_retries SELECT 'retry',submission_id,'"+COURSE+
    "',updated_at,'sandbox_execution_failed',' ',updated_at FROM bundle_submission_requests",
    """INSERT INTO bundle_submission_results SELECT 'r',submission_id,student_id,source_digest,
       10,10,'{}','[]','now',NULL FROM bundle_submission_requests""",
])
def test_missing_receipt_or_preexisting_confirmation_fails_closed(tmp_path, sql):
    h, path, watch = setup_db(tmp_path)
    interrupt(h)
    watch.sample(path)
    run_sql(h, sql)
    with pytest.raises(q.Failure, match="mismatch"):
        watch.sample(path)


@pytest.mark.parametrize("sql", [
    "DELETE FROM bundle_grading_retries",
    "UPDATE bundle_grading_retries SET actor_id='   '",
    "UPDATE bundle_grading_retries SET failure_code='sandbox_execution_failed'",
    "UPDATE bundle_grading_retries SET retry_id='changed'",
    "UPDATE bundle_submission_results SET published_at=NULL",
    "UPDATE bundle_submission_results SET max_score=20",
    "UPDATE bundle_submission_results SET source_digest='different'",
    "UPDATE bundle_submission_results SET result_id='other'",
    "DELETE FROM bundle_submission_results",
])
def test_result_replacement_or_audit_failure_never_counts_as_completed(tmp_path, sql):
    h, path, watch = setup_db(tmp_path)
    request = interrupt(h)
    watch.sample(path)
    retry_interrupted(h.state, **request)
    h.processor.process(h.submission_id)
    assert watch.sample(path)[1]["completed"] == 1
    run_sql(h, sql)
    with pytest.raises(q.Failure, match="mismatch"):
        watch.sample(path)


@pytest.mark.parametrize("sql", [
    "UPDATE admin_courses SET status='preparation'",
    "UPDATE bundle_assignment_releases SET active=0",
])
def test_not_eligible_for_instructor_confirmation(tmp_path, sql):
    h, path, watch = setup_db(tmp_path)
    interrupt(h)
    run_sql(h, sql)
    counts, follow = watch.sample(path)
    assert counts["blocked"] == sum(counts.values()) == follow["unresolved"] == 1


def test_scope_age_bounds_and_sanitized_failure(tmp_path, monkeypatch):
    h, path, watch = setup_db(tmp_path)
    interrupt(h)
    run_sql(h, "UPDATE bundle_submission_requests SET failure_code='PRIVATE', failure_message='not for operator'")
    with pytest.raises(q.Failure, match="configuration"):
        q.Observer("unregistered").sample(path)
    run_sql(h, """INSERT INTO admin_courses(course_key,code,status,created_at,updated_at)
                 VALUES('other','other','active','now','now')""")
    assert not any(q.Observer("other").sample(path, NOW)[0].values())
    result = watch.sample(path, NOW)
    assert result[0]["other_failures"] == 1 and not result[1]["tracked"]
    assert "PRIVATE" not in str(result) and "operator" not in str(result)
    assert not any(watch.sample(path, NOW + timedelta(days=2))[0].values())
    monkeypatch.setattr(q, "LIMIT", 0)
    with pytest.raises(q.Failure, match="limit"):
        q.Observer().sample(path, NOW)


@pytest.mark.parametrize("fault", ["db_link", "alias", "parent", "missing", "journal", "shm", "wal",
                                   "index", "version", "replace", "corrupt"])
def test_no_repair_or_creation_on_storage_fault(tmp_path, fault):
    h, path, watch = setup_db(tmp_path)
    watch.sample(path)
    backup = path.parent / "saved"
    if fault == "index":
        run_sql(h, "DROP INDEX idx_bundle_submission_student_assignment")
    elif fault == "version":
        run_sql(h, "INSERT INTO platform_schema_migrations VALUES(29,'now')")
    elif fault == "parent":
        path.parent.chmod(0o755)
    elif fault == "alias":
        os.link(path, backup)
    elif fault in ("wal", "shm", "journal"):
        alias = path.with_name(path.name + "-" + fault)
        alias.unlink(missing_ok=True)
        alias.symlink_to(backup)
    elif fault == "corrupt":
        path.write_bytes(b"not a database"*100)
    else:
        path.rename(backup)
        if fault == "db_link":
            path.symlink_to(backup)
        if fault == "replace":
            path.write_bytes(backup.read_bytes())
    with pytest.raises(q.Failure, match="changed" if fault == "replace" else "database"):
        watch.sample(path)
    if fault == "missing":
        assert not path.exists()


def test_read_only_sees_committed_wal_and_releases_snapshot(tmp_path, monkeypatch):
    h, path, watch = setup_db(tmp_path)
    original = sqlite3.connect
    with h.state._connection() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        calls = []

        def connect(database, **kwargs):
            assert database == path.as_uri() + "?mode=ro" and kwargs["uri"]
            reader = original(database, **kwargs)
            calls.append(reader)
            return reader

        monkeypatch.setattr(q.sqlite3, "connect", connect)
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE bundle_submission_requests SET state='queued'")
        assert watch.sample(path)[0]["running"] == 1
        db.commit()
        assert watch.sample(path)[0]["waiting"] == 1
        previous = db.execute("PRAGMA data_version").fetchone()[0]
        assert watch.sample(path)[0]["waiting"] == 1 and len(calls) == 3
        assert db.execute("PRAGMA data_version").fetchone()[0] == previous
        assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
        for reader in calls:
            with pytest.raises(sqlite3.ProgrammingError):
                reader.execute("SELECT 1")
