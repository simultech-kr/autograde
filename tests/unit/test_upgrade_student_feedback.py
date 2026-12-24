"""Exercise the R10.27 → R10.23 offline check against real bundle tables."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
import sqlite3
import sys

import pytest

if sys.platform == 'win32':
    pytest.skip('Institution upgrades run in Linux on WSL2', allow_module_level=True)

from autograde.assignment_admin import initialize_assignment_admin
from autograde.domain import utc_iso
from autograde.platform_state import PlatformStateStore, ResultPolicy
import test_bundle_platform_state as bundle
from test_upgrade_release import _intact, _switch, campus, change


PRIVATE = 'PRIVATE990001'
SID = 'submission_' + PRIVATE
START = datetime(2020, 2, 1, tzinfo=timezone.utc)
DUE = START + timedelta(days=1)
EXTENDED = DUE + timedelta(hours=1)
BACKWARD = {'reviewed_transition': 'student-feedback-r10.23-r10.27', 'requires_feedback_check': True,
            'student_rollback_notice': 'R10.23에서는 직전 결과 비교를 사용할 수 없습니다.'}


@pytest.fixture(autouse=True)
def _historical_session(monkeypatch):
    monkeypatch.setattr(bundle, 'NOW', START)


def _sql(root, statement, args=()):
    with closing(sqlite3.connect(root / 'data/state.sqlite3')) as db, db:
        db.execute(statement, args)


def _seed(root, policy='immediate', *, publish=True):
    state = PlatformStateStore(root / 'data/state.sqlite3')
    initialize_assignment_admin(state)
    student = bundle.BundleFixture(state, student_key=PRIVATE)
    student.assignment(opens_at=START, due_at=DUE, result_policy=ResultPolicy(policy))
    student.submit(submission_id=SID, at=START + timedelta(minutes=1))
    for step in ('queued', 'running'):
        state.transition_bundle_submission(SID, step, at=START + timedelta(minutes=2))
    state.record_bundle_graded_result(
        SID, result_id='result_' + PRIVATE, score=3, max_score=10,
        rubric={'test': {'score': 3, 'max_score': 10, 'feedback': PRIVATE}},
        diagnostics=[{'message': PRIVATE}], at=START + timedelta(minutes=3))
    if policy == 'after_deadline':
        state.extend_bundle_deadline('bundle_asn_01', course_key=bundle.COURSE, due_at=EXTENDED,
                                     actor='instructor', reason='extra time', at=START + timedelta(minutes=4))
    if publish:
        state.publish_bundle_result(SID, at=EXTENDED if policy == 'after_deadline' else START + timedelta(minutes=5))
    return student


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'data').mkdir(mode=0o700)
    return tmp_path


def _reject(root):
    with pytest.raises(ValueError, match='feedback') as error:
        change._verify_legacy_feedback(root)
    assert PRIVATE not in str(error.value) and str(root) not in str(error.value)


@pytest.mark.parametrize('policy', ['immediate', 'manual', 'score_only', 'after_deadline'])
def test_published_results_pass_without_changing_files(site, policy):
    _seed(site, policy)
    db = site / 'data/state.sqlite3'
    before = db.read_bytes(), db.stat().st_mtime_ns
    change._verify_legacy_feedback(site)
    assert (db.read_bytes(), db.stat().st_mtime_ns) == before
    assert list(db.parent.glob('state.sqlite3*')) == [db]


@pytest.mark.parametrize('damage', [
    "requests SET source_digest='other'", 'requests SET source_size_bytes=0',
    "requests SET updated_at='2020-02-01T00:06:00.000000Z'",
    "results SET source_digest='other'", 'results SET max_score=11', 'results SET score=11',
    "results SET created_at='2019-02-01T00:00:00.000000Z'",
    "results SET created_at='2020-02-01T00:06:00.000000Z'",
    "receipts SET result_policy='manual'", "receipts SET release_id='other'",
    "receipts SET assignment_key='other'",
])
def test_public_result_must_match_receipt_and_release(site, damage):
    _seed(site)
    if damage.startswith('receipts'):
        # Simulate a damaged import without weakening the real schema.
        _sql(site, 'DROP TRIGGER trg_bundle_submission_receipt_immutable')
    _sql(site, 'UPDATE bundle_submission_' + damage)
    _reject(site)


@pytest.mark.parametrize('policy,published', [
    ('immediate', '2020-02-01T00:05:00Z'), ('immediate', '2020-02-30T00:05:00.000000Z'),
    ('immediate', '2099-02-01T00:05:00.000000Z'),
    ('after_deadline', utc_iso(DUE - timedelta(seconds=1))), ('after_deadline', utc_iso(DUE)),
    ('after_deadline', utc_iso(EXTENDED - timedelta(microseconds=1))),
])
def test_publication_requires_canonical_time_and_current_deadline(site, policy, published):
    _seed(site, policy)
    _sql(site, 'UPDATE bundle_submission_results SET published_at=?', (published,))
    _sql(site, 'UPDATE bundle_submission_requests SET updated_at=?', (published,))
    _reject(site)


@pytest.mark.parametrize('field,value', [
    ('rubric_json', '{'), ('rubric_json', '[]'), ('diagnostics_json', '{}'),
    ('rubric_json', '{"test":{"score":1,"score":2}}'), ('diagnostics_json', '[{"id":1,"id":2}]'),
    ('rubric_json', b'{}'), ('diagnostics_json', 'oversize'),
])
def test_invalid_detail_payload_blocks_only_when_exposed(site, field, value):
    if value == 'oversize':
        value = '["' + '점' * 175000 + '"]'
    _seed(site)
    _sql(site, f'UPDATE bundle_submission_results SET {field}=?', (value,))
    _reject(site)


def test_score_only_never_decodes_details_but_still_validates_receipt(site):
    _seed(site, 'score_only')
    _sql(site, "UPDATE bundle_submission_results SET rubric_json='{', diagnostics_json='invalid'")
    change._verify_legacy_feedback(site)
    _sql(site, "UPDATE bundle_submission_results SET source_digest='other'")
    _reject(site)


def test_unpublished_grade_and_pending_resubmission_do_not_block(site):
    student = _seed(site, publish=False)
    student.submit(submission_id='next', receipt_id='next_receipt', key='next-key', request_hash='1' * 64,
                   at=START + timedelta(minutes=6))
    student.store.transition_bundle_submission('next', 'queued', at=START + timedelta(minutes=6))
    _sql(site, "UPDATE bundle_submission_results SET source_digest='other'")
    change._verify_legacy_feedback(site)
    student.store.publish_bundle_result(SID, at=START + timedelta(minutes=7))
    # A newer queued attempt must not mask a bad published receipt.
    _reject(site)


@pytest.mark.parametrize('hidden', ["requests SET state='graded'", 'results SET published_at=NULL'])
def test_publication_requires_both_request_and_result(site, hidden):
    _seed(site)
    _sql(site, "UPDATE bundle_submission_results SET diagnostics_json='broken'")
    _sql(site, 'UPDATE bundle_submission_' + hidden)
    change._verify_legacy_feedback(site)


def test_discarded_draft_distinguished_from_legacy_hidden_release(site):
    _seed(site)
    _sql(site, """INSERT INTO instructor_assignment_drafts
        (draft_id,course_key,revision,document_json,created_at,updated_at,deleted_at)
        VALUES ('draft',?,1,'{}',?,?,?)""", (bundle.COURSE,) + (utc_iso(EXTENDED),) * 3)
    change._verify_legacy_feedback(site)
    _sql(site, "UPDATE instructor_assignment_drafts SET published_assignment_id='bundle_asn_01'")
    _reject(site)
    _sql(site, 'UPDATE bundle_assignment_releases SET active=0, ready=0')
    _sql(site, "INSERT INTO instructor_assignment_deletions VALUES ('bundle_asn_01',?,?)",
         (bundle.COURSE, utc_iso(EXTENDED)))
    change._verify_legacy_feedback(site)


@pytest.mark.parametrize('hidden', ['active=0', 'ready=0'])
def test_unavailable_releases_are_out_of_scope(site, hidden):
    _seed(site)
    _sql(site, "UPDATE bundle_submission_results SET diagnostics_json='broken'")
    _sql(site, 'UPDATE bundle_assignment_releases SET ' + hidden)
    change._verify_legacy_feedback(site)


@pytest.mark.parametrize('kind', ['-wal', '-journal', 'symlink', 'hardlink', 'linked-shm', 'missing', 'partial'])
def test_unverifiable_database_fails_closed(site, kind):
    db = site / 'data/state.sqlite3'
    if kind == 'partial':
        _sql(site, 'CREATE TABLE unrelated(id INTEGER)')
    elif kind != 'missing':
        _seed(site)
        if kind in ('-wal', '-journal'):
            db.with_name(db.name + kind).write_bytes(b'pending')
        elif kind == 'symlink':
            db.symlink_to(db.rename(site / PRIVATE))
        elif kind == 'linked-shm':
            db.with_name(db.name + '-shm').symlink_to(site / PRIVATE)
        else:
            os.link(db, site / PRIVATE)
    _reject(site)
    if kind == 'missing':
        assert not db.exists()


@pytest.mark.parametrize('command', ['upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'])
def test_reject_before_changing_programs_or_backing_up(campus, monkeypatch, command):
    root, _, _ = campus
    (root / 'run/supervisor.lock').touch()
    if command.startswith('rollback'):
        _switch(campus)
    _seed(root)
    _sql(root, "UPDATE bundle_submission_results SET source_digest='other'")
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BACKWARD)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must reject before backup'))
    with pytest.raises(ValueError, match='feedback'):
        _switch(campus, command)
    _intact(campus, 'new' if command.startswith('rollback') else 'old')


def test_rollback_after_new_submission_preserves_score_and_explains_change(campus, monkeypatch):
    root, _, _ = campus
    forward = _switch(campus)
    _seed(root)
    before = (root / 'data/state.sqlite3').read_bytes()
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BACKWARD)
    plan = _switch(campus, 'rollback-plan')
    assert plan['compatibility'] == BACKWARD
    assert (root / 'data/state.sqlite3').read_bytes() == before
    _intact(campus, 'new')
    rollback = _switch(campus, 'rollback')
    assert rollback['status'] == 'rolled-back'
    assert rollback['next_steps'] == [BACKWARD['student_rollback_notice'], *forward['next_steps']]
    assert (root / 'data/state.sqlite3').read_bytes() == before
    _intact(campus)


def test_rollback_rechecks_feedback_before_commit_and_recovers_new_release(campus, monkeypatch):
    root, _, _ = campus
    _switch(campus)
    _seed(root)
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: BACKWARD)
    monkeypatch.setattr(change, '_runtime_check', lambda *_: _sql(
        root, "UPDATE bundle_submission_results SET rubric_json='broken'"))
    with pytest.raises(RuntimeError, match='feedback'):
        _switch(campus, 'rollback')
    _intact(campus, 'new')
    _reject(root)
