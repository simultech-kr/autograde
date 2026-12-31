"""An offline restore must keep the complete official history, even without feedback."""
from contextlib import closing
import sqlite3

import pytest

from autograde import platform_state
from autograde.backup_integrity import SnapshotCheckError, _offline
from autograde.grading_recovery import retry_interrupted
from autograde.platform_state import PlatformStateStore
from autograde.restore_students import check_students
from test_grading_recovery import interrupt, prepare
from test_platform_state import NOW, PlatformFixture
from test_python_web_submission import (  # noqa: F401
    KEY, classroom, enabled, encode, form, publish, submit,
)


def copy(source, target):
    with closing(sqlite3.connect(source)) as db, closing(sqlite3.connect(target)) as dest:
        db.backup(dest)
    return target


def compare(saved, reference):
    with _offline(saved) as old, _offline(reference) as latest:
        check_students(old, latest)


def mismatch(left, right, code="submission_history_mismatch"):
    before = left.read_bytes(), right.read_bytes()
    for saved, reference in ((left, right), (right, left)):
        with pytest.raises(SnapshotCheckError) as caught:
            compare(saved, reference)
        assert caught.value.code == code
        assert all(key not in str(caught.value) for key in (KEY, "bsub_", "private marker", str(left), str(right)))
    assert before == (left.read_bytes(), right.read_bytes())


def attempt(room, letter):
    fields = form(room) | {"request_id": letter * 32, "source": encode(f"print('{letter}')".encode())}
    response = submit(room, fields)
    assert response.status == 202 and not response.body["result"]["replayed"]
    return response.body["result"]["submission_id"]


def grade(state, sid, score):
    state.transition_bundle_submission(sid, "queued")
    state.transition_bundle_submission(sid, "running")
    state.record_bundle_graded_result(sid, result_id="result_" + sid, score=score, max_score=4)


def test_resubmission_receipt_grading_and_publication_are_three_distinct_changes(enabled, tmp_path):
    state = enabled.admin.state
    first = attempt(enabled, "a")
    grade(state, first, 2)
    state.publish_bundle_result(first)
    original = copy(state.database, tmp_path / "v1")
    second = attempt(enabled, "b")
    pending = copy(state.database, tmp_path / "pending")
    mismatch(original, pending)
    grade(state, second, 4)
    marked = copy(state.database, tmp_path / "unpublished")
    mismatch(pending, marked)
    state.publish_bundle_result(second)
    final = copy(state.database, tmp_path / "final")
    mismatch(marked, final)
    mismatch(original, final)
    compare(final, state.database)


@pytest.mark.parametrize("change", [
    "UPDATE bundle_submission_results SET score=1",
    "UPDATE bundle_submission_results SET published_at=NULL",
    "UPDATE bundle_submission_results SET diagnostics_json='private marker'",
    "UPDATE bundle_submission_requests SET source_digest='private marker'",
    "UPDATE bundle_submission_requests SET received_at='2002-02-02T00:00:00Z'",
    "DROP TABLE bundle_submission_documents",
    "DELETE FROM bundle_submission_receipts",
])
def test_same_number_of_attempts_does_not_prove_the_history_matches(enabled, tmp_path, change):
    state = enabled.admin.state
    sid = attempt(enabled, "a")
    grade(state, sid, 3)
    state.publish_bundle_result(sid)
    changed = copy(state.database, tmp_path / "changed")
    with closing(sqlite3.connect(changed)) as db, db:
        db.execute(change)
    mismatch(state.database, changed)


def test_version_order_for_simultaneous_attempts_not_absolute_rowids(enabled, tmp_path):
    state = enabled.admin.state
    attempts = [attempt(enabled, letter) for letter in "ab"]
    tied = copy(state.database, tmp_path / "ties")
    with closing(sqlite3.connect(tied)) as db, db:
        db.execute("UPDATE bundle_submission_requests SET received_at='2026-01-01T00:00:00Z'")
    reordered = copy(tied, tmp_path / "reordered")
    with closing(sqlite3.connect(reordered)) as db, db:
        db.execute("UPDATE bundle_submission_requests SET rowid=rowid+50")
    compare(tied, reordered)
    with closing(sqlite3.connect(reordered)) as db, db:
        db.execute("UPDATE bundle_submission_requests SET rowid=100 WHERE submission_id=?", (attempts[0],))
    mismatch(tied, reordered)


def test_v26_accepts_migration_but_cannot_drop_recovery_history(tmp_path, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(platform_state, "_LATEST_SCHEMA_VERSION", 26)
        harness = prepare(tmp_path)
        retry = interrupt(harness)
        original = copy(harness.state.database, tmp_path / "v26")
    state = PlatformStateStore(harness.state.database)
    compare(original, state.database)
    retry_interrupted(state, **retry)
    changed = copy(state.database, tmp_path / "changed")
    with closing(sqlite3.connect(changed)) as db, db:
        db.execute("DELETE FROM bundle_grading_retries")
    mismatch(state.database, changed)


def test_repository_submissions_are_protected_and_empty_optional_tables_can_be_missing(tmp_path):
    state = PlatformStateStore(tmp_path / "state.sqlite3")
    fixture = PlatformFixture(state)
    fixture.session()
    fixture.assignment()
    sid = fixture.accepted().request.submission_id
    state.transition_submission(sid, "queued", at=NOW)
    state.transition_submission(sid, "running", at=NOW)
    state.record_graded_result(sid, result_id="result", score=8, max_score=10, at=NOW)
    previous = copy(state.database, tmp_path / "previous")
    with closing(sqlite3.connect(previous)) as db, db:
        for table in ("submission_guidance", "bundle_submission_documents", "bundle_grading_retries",
                      "bundle_submission_receipts", "bundle_submission_requests", "bundle_submission_results"):
            db.execute(f"DROP TABLE {table}")
    compare(previous, state.database)
    with closing(sqlite3.connect(previous)) as db, db:
        db.execute("UPDATE submission_results SET score=9")
    mismatch(previous, state.database)
