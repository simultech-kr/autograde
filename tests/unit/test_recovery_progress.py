"""A recovery link follows its original audited set, not the current course queue."""
from datetime import timedelta
import re

import pytest

from autograde import grading_recovery as recovery
from autograde.platform_state import PlatformNotFound, PlatformStateStore, ResultPolicy
from test_grading_recovery import prepare, interrupt, COURSE, NOW
from test_platform_bundle_worker import RUNNER_IMAGE, ASSESSMENT_DIGEST, SOURCE_DIGEST, STARTER_DIGEST


def another(h, name, assignment='bundle_asn_01'):
    return h.state.create_accepted_bundle_submission(
        submission_id=name, receipt_id='receipt_' + name, access_token_hash=h.token,
        course_key=COURSE, assignment_id=assignment, idempotency_key='bundle-request-' + name,
        request_hash='9' * 64, source_path='/test/' + name, source_digest=SOURCE_DIGEST,
        source_size_bytes=123, at=NOW + timedelta(minutes=1)).request


def group(tmp_path):
    h = prepare(tmp_path)
    first = interrupt(h)
    h.state.register_bundle_assignment_release(
        assignment_id='lab2', course_key=COURSE, assignment_key='lab2', release_id='lab2-v1',
        title='Lab 02', starter_path='/test/starter.zip', starter_digest=STARTER_DIGEST, starter_size_bytes=123,
        assessment_path='/test/private', assessment_digest=ASSESSMENT_DIGEST, runner_image=RUNNER_IMAGE,
        rubric_version='v1', max_score=10, result_policy='manual', ready=True, at=NOW)
    second = another(h, 'bsub_lab02', 'lab2')
    h.state.transition_bundle_submission(second.submission_id, 'queued')
    failed = h.state.transition_bundle_submission(second.submission_id, 'infra_failed',
        failure_code='sandbox_execution_failed', failure_message='PRIVATE')
    ids = recovery.retry_interrupted_batch(h.state, course_key=COURSE, actor_id='teacher',
        selections={second.submission_id: failed.updated_at, h.submission_id: first['failure_at']})
    return h, ids, recovery.retry_receipt(h.state, COURSE, ids)


def test_original_selection_survives_reopen_and_new_submission(tmp_path):
    h, ids, token = group(tmp_path)
    assert re.fullmatch(recovery.RECEIPT_TOKEN, token)
    assert recovery.retry_receipt(h.state, COURSE, ids[::-1]) == token
    state = PlatformStateStore(h.state.database)
    initial = recovery.recovery_progress(state, COURSE, token)
    assert recovery.recent_recoveries(state, COURSE) == [
        dict(token=token, requested_at=initial['requested_at'], count=2)]
    assert [r['submission_id'] for r in initial['rows']] == ['bsub_lab02', h.submission_id]
    assert {r['state'] for r in initial['rows']} == {'waiting'}
    assert all(set(r) == {'submission_id', 'student_key', 'received_at', 'title', 'state', 'has_newer'}
               and r['has_newer'] is False for r in initial['rows'])
    assert all(value not in str(initial) for value in ('PRIVATE', 'teacher', *ids))
    assert not recovery.recent_recoveries(state, 'elsewhere')
    assert h.processor.process(h.submission_id).state == 'published'
    another(h, 'bsub_later')
    state.transition_bundle_submission('bsub_lab02', 'running')
    progress = recovery.recovery_progress(state, COURSE, token)
    assert [(r['state'], r['has_newer']) for r in progress['rows']] == [('running', False), ('published', True)]
    state.transition_bundle_submission('bsub_lab02', 'assessment_failed',
                                       failure_code='assessment_execution_failed', failure_message='PRIVATE')
    progress = recovery.recovery_progress(state, COURSE, token)
    assert progress['rows'][0]['state'] == 'attention' and 'PRIVATE' not in str(progress)


def test_hold_then_release_and_inconsistent_result(tmp_path):
    h = prepare(tmp_path, result_policy=ResultPolicy.MANUAL)
    identifier = recovery.retry_interrupted(h.state, **interrupt(h))
    token = recovery.retry_receipt(h.state, COURSE, [identifier])
    assert h.processor.process(h.submission_id).state == 'graded'
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'held'
    h.state.publish_bundle_result(h.submission_id, at=NOW + timedelta(minutes=10))
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'published'
    with h.state._write() as db:
        db.execute("UPDATE bundle_submission_results SET source_digest='unrelated'")
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'attention'


@pytest.mark.parametrize('change', [
    "UPDATE bundle_submission_results SET score=max_score+1",
    "UPDATE bundle_submission_results SET created_at='2020-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_results SET created_at='2030-01-01T00:00:00.000000Z'",
    "UPDATE bundle_submission_requests SET updated_at=received_at",
    "UPDATE bundle_submission_results SET published_at='unconfirmed'",
])
def test_recovery_does_not_claim_publication_without_a_releasable_grade(tmp_path, change):
    h = prepare(tmp_path)
    key = recovery.retry_interrupted(h.state, **interrupt(h))
    token = recovery.retry_receipt(h.state, COURSE, [key])
    assert h.processor.process(h.submission_id).state == 'published'
    with h.state._write() as db:
        db.execute(change)
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'attention'


def test_invalid_held_score_is_not_counted_as_completed(tmp_path):
    h = prepare(tmp_path, result_policy=ResultPolicy.MANUAL)
    key = recovery.retry_interrupted(h.state, **interrupt(h))
    token = recovery.retry_receipt(h.state, COURSE, [key])
    assert h.processor.process(h.submission_id).state == 'graded'
    with h.state._write() as db:
        db.execute("UPDATE bundle_submission_results SET score=max_score+1")
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'attention'


def test_clock_collision_and_superseded_attempt(tmp_path, monkeypatch):
    h = prepare(tmp_path)
    monkeypatch.setattr(recovery, 'utc_iso', lambda: '2026-09-02T03:07:59.999999Z')
    first = recovery.retry_interrupted(h.state, **interrupt(h))
    token = recovery.retry_receipt(h.state, COURSE, [first])
    h.state.transition_bundle_submission(h.submission_id, 'running')
    h.processor._now = lambda: NOW + timedelta(minutes=8)
    args = interrupt(h)
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'interrupted'
    second = recovery.retry_interrupted(h.state, **args)
    second_token = recovery.retry_receipt(h.state, COURSE, [second])
    assert second_token != token
    assert recovery.recent_recoveries(h.state, COURSE, 1) == [
        dict(token=second_token, requested_at='2026-09-02T03:08:00.000000Z', count=1)]
    assert h.processor.process(h.submission_id).state == 'published'
    assert recovery.recovery_progress(h.state, COURSE, token)['rows'][0]['state'] == 'superseded'
    assert recovery.recovery_progress(h.state, COURSE, second_token)['rows'][0]['state'] == 'attention'
    monkeypatch.setattr(recovery, 'utc_iso', lambda: '2026-09-02T03:08:00.000000Z')
    assert recovery.recovery_progress(h.state, COURSE, second_token)['rows'][0]['state'] == 'published'
    with pytest.raises(PlatformNotFound):
        recovery.retry_receipt(h.state, COURSE, [first, second])


def test_unknown_or_partial_group_is_not_a_locator(tmp_path):
    h, ids, token = group(tmp_path)
    for supplied in (ids[:1], [], [ids[0]] * 2, ids[0], ['missing'], [None], [ids[0]] * 51):
        with pytest.raises(PlatformNotFound):
            recovery.retry_receipt(h.state, COURSE, supplied)
    with pytest.raises(PlatformNotFound):
        recovery.retry_receipt(h.state, 'elsewhere', ids)
    with pytest.raises(PlatformNotFound):
        recovery.recovery_progress(h.state, 'elsewhere', token)
    for invalid in (None, '', token + '/', token + '\n', '0' * 20 + token[20:],
                    token[:-1] + ('0' if token[-1] != '0' else '1')):
        with pytest.raises(PlatformNotFound):
            recovery.recovery_progress(h.state, COURSE, invalid)
    for invalid in (0, -1, True, 11, None):
        with pytest.raises(ValueError):
            recovery.recent_recoveries(h.state, COURSE, invalid)
    with h.state._write() as db:
        db.execute('DELETE FROM bundle_grading_retries WHERE retry_id=?', (ids[0],))
    with pytest.raises(PlatformNotFound):
        recovery.recovery_progress(h.state, COURSE, token)
    with pytest.raises(PlatformNotFound):
        recovery.retry_receipt(h.state, COURSE, ids)


@pytest.mark.parametrize('change', [
    "DELETE FROM bundle_submission_receipts WHERE submission_id='bsub_lab02'",
    "UPDATE bundle_submission_requests SET source_digest='wrong' WHERE submission_id='bsub_lab02'",
    "UPDATE bundle_grading_retries SET actor_id='different' WHERE submission_id='bsub_lab02'",
    "UPDATE bundle_grading_retries SET requested_at='invalid'",
    "UPDATE bundle_grading_retries SET requested_at='2026-09-01 01:02:03+00:00'",
    "UPDATE bundle_grading_retries SET actor_id=X'1234'",
    "UPDATE bundle_grading_retries SET failure_at=''",
    "UPDATE bundle_grading_retries SET retry_id='damaged' WHERE submission_id='bsub_lab02'",
])
def test_missing_anchor_or_incoherent_group_is_rejected(tmp_path, change):
    h, ids, token = group(tmp_path)
    with h.state._write() as db:
        db.execute(change)
    with pytest.raises(PlatformNotFound):
        recovery.recovery_progress(h.state, COURSE, token)
    with pytest.raises(PlatformNotFound):
        recovery.retry_receipt(h.state, COURSE, ids)
    assert not recovery.recent_recoveries(h.state, COURSE)
