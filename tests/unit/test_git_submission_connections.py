"""One activity write per Git submission, with fresh authorization after pinning."""
from collections import Counter
from contextlib import nullcontext
import hashlib
import json

import pytest

from autograde.platform_service import PlatformAPIError, SubmissionPolicy
from autograde.platform_state import PlatformStateStore
from test_platform_service import COURSE, SHA, platform, register_assignment, sign_in  # noqa: F401


PAYLOAD = {"assignment_id": "asn_lab01", "github_repository_id": 9001, "head_sha": SHA}


@pytest.mark.parametrize("scoped", [False, True], ids=["per-call", "per-request"])
def test_submission_and_replay_keep_checks_but_coalesce_activity(platform, monkeypatch, scoped):
    state, service, _, notifications, student = platform
    register_assignment(state, student)
    _, tokens = sign_in(service)
    token = tokens["access_token"]
    service.submission_policy = SubmissionPolicy(max_daily_per_student=1)
    if not scoped:
        # Measure the old per-call behavior against the same workload.
        monkeypatch.setattr(state, "request_connections", nullcontext)

    counts = Counter()
    activity_writes = set()
    enter = state._enter_sqlite

    def trace(sql):
        if sql.startswith("BEGIN IMMEDIATE"):
            counts["writes"] += 1
        if sql.startswith("UPDATE platform_sessions SET last_seen_at"):
            # SQLite repeats the statement in the trace when triggers run.
            activity_writes.add(counts["writes"])

    def observe(db, *, opening):
        if opening:
            counts["opens"] += 1
            db.set_trace_callback(trace)
        return enter(db, opening=opening)

    monkeypatch.setattr(state, "_enter_sqlite", observe)
    accepted = service.submit(token, "first", PAYLOAD)
    sid = accepted["submission"]["submission_id"]
    assert not accepted["replayed"]
    assert len(activity_writes) == (1 if scoped else 4)
    assert counts["writes"] == (3 if scoped else 6)
    if scoped:
        assert counts["opens"] == 1
    for key in ("first", "same-sha"):
        counts.clear()
        activity_writes.clear()
        replay = service.submit(token, key, PAYLOAD)
        assert replay["replayed"] and replay["submission"]["submission_id"] == sid
        assert len(activity_writes) == (1 if scoped else 3)
        assert counts["writes"] == (2 if scoped else 4)
        if scoped:
            assert counts["opens"] == 1

    changed = dict(PAYLOAD, head_sha="d" * 40)
    with pytest.raises(PlatformAPIError) as conflict:
        service.submit(token, "first", changed)
    assert conflict.value.code == "idempotency_conflict"
    with pytest.raises(PlatformAPIError) as limited:
        service.submit(token, "next", changed)
    assert limited.value.code == "submission_limit_exceeded"
    canonical = json.dumps(PAYLOAD, sort_keys=True, separators=(",", ":")).encode()
    assert state.get_submission(sid).request_hash == hashlib.sha256(canonical).hexdigest()
    assert state.get_receipt(sid).commit_sha == SHA
    assert service.submission_pinner.calls == 1
    assert notifications == [sid]


def test_git_pin_holds_no_transaction_and_revocation_blocks_receipt(platform, monkeypatch):
    state, service, clock, notifications, student = platform
    register_assignment(state, student)
    _, tokens = sign_in(service)
    session, = state.list_student_sessions(student_id=student.id, course_key=COURSE)
    other = PlatformStateStore(state.database, initialize=False, busy_timeout_ms=0)
    pin = service.submission_pinner.pin

    def revoke_while_pinning(**kwargs):
        with state._connection() as db:
            assert not db.in_transaction
        # A second SQLite connection must be able to commit without waiting.
        other.revoke_session(session_id=session.session_id, course_key=COURSE, at=clock.now())
        return pin(**kwargs)

    monkeypatch.setattr(service.submission_pinner, "pin", revoke_while_pinning)
    with pytest.raises(PlatformAPIError) as denied:
        service.submit(tokens["access_token"], "first", PAYLOAD)
    assert denied.value.code == "access_denied"
    assert service.submission_pinner.calls == 1
    assert notifications == []
    with state._connection() as db:
        assert db.execute("SELECT attempts FROM submission_admission_counters").fetchone()[0] == 1
        for table in ("submission_requests", "submission_receipts", "submission_idempotency_keys"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
