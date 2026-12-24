"""Queue and grading latency must not depend on when a teacher releases scores."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from types import SimpleNamespace

from autograde.operations import OperationsService, recent_grading_latency
from autograde.operations_web import _grading_panel
from autograde.platform_state import PlatformStateStore, ResultPolicy
from autograde.settings import AppPaths
from test_bundle_platform_state import BundleFixture, NOW


def test_delayed_and_unpublished_scores_use_the_original_finish_time(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return (NOW + timedelta(hours=2)).astimezone(tz)

    monkeypatch.setattr('autograde.operations.datetime', Clock)
    paths = AppPaths(tmp_path / 'data').ensure()
    state = PlatformStateStore(paths.database)
    student = BundleFixture(state, student_key='private-student')
    student.assignment(result_policy=ResultPolicy.MANUAL)
    for i, elapsed in enumerate((2, 10, None), start=1):
        sid = f'private-submission-{i}'
        start = NOW + timedelta(minutes=i)
        student.submit(submission_id=sid, key=f'private-key-{i}', receipt_id=f'private-receipt-{i}',
                       source_digest=str(i) * 64, at=start)
        state.transition_bundle_submission(sid, 'queued', at=start)
        if elapsed is None:
            continue
        state.transition_bundle_submission(sid, 'running', at=start + timedelta(seconds=1))
        state.record_bundle_graded_result(sid, result_id=f'private-grade-{i}', score=9, max_score=10,
                                          at=start + timedelta(seconds=elapsed))
        if i == 1:
            state.publish_bundle_result(sid, at=start + timedelta(hours=1))
    service = OperationsService(paths, workers=[SimpleNamespace(healthy=True)])
    report = service.diagnostics()
    assert 'private-' not in json.dumps(report)
    grading = report['grading']
    assert grading['queued'] == 1 and grading['completed_24h'] == 2 and grading['graded_unpublished_24h'] == 1
    assert grading['receipt_to_graded_24h'] == dict(samples=2, limit=200, unavailable=0, mean_seconds=6, p95_seconds=10)
    html = _grading_panel(grading)
    assert '6.00초' in html and '10.00초' in html and '3600' not in html
    assert '수동 공개' in html and '다시 제출할 필요가 없' in html and 'private-' not in html


def test_recent_mixed_states_are_bounded_before_measuring_outliers():
    now = datetime(2026, 12, 15, 12, tzinfo=timezone.utc)
    since = (now - timedelta(hours=24)).isoformat()
    with sqlite3.connect(':memory:') as db:
        db.executescript('''
            CREATE TABLE bundle_submission_requests(submission_id, student_id, state, received_at);
            CREATE TABLE bundle_submission_receipts(submission_id, student_id, accepted_at);
            CREATE TABLE bundle_submission_results(submission_id, student_id, created_at);
        ''')
        def add(i, age, duration, status, *, owner=1):
            at = now - timedelta(seconds=age)
            end = (at + timedelta(seconds=duration)).isoformat() if isinstance(duration, int) else duration
            db.execute('INSERT INTO bundle_submission_requests VALUES(?,1,?,?)', (i, status, at.isoformat()))
            db.execute('INSERT INTO bundle_submission_receipts VALUES(?,1,?)', (i, at.isoformat()))
            db.execute('INSERT INTO bundle_submission_results VALUES(?,?,?)', (i, owner, end))

        assert recent_grading_latency(db, since, now)['p95_seconds'] is None
        add('too-old', 90000, 20000, 'published')
        add('queued', 40, 30, 'queued')
        add('partial', 500, 1, 'graded', owner=2)
        add('broken', 501, 'unparseable', 'published')
        add('early', 502, -1, 'graded')
        add('future', 503, 601, 'graded')
        add('naive', 504, '2026-12-15T11:59:59', 'published')
        invalid = recent_grading_latency(db, since, now)
        assert invalid == dict(samples=0, limit=200, unavailable=5, mean_seconds=None, p95_seconds=None)
        assert '5건은 측정에서 제외' in _grading_panel({'receipt_to_graded_24h': invalid})
        for i in range(200):
            add(i, 201 + i, i + 1, 'published' if i % 2 else 'graded')
        db.execute('PRAGMA query_only = ON')
        assert recent_grading_latency(db, since, now) == dict(
            samples=200, limit=200, unavailable=0, mean_seconds=100.5, p95_seconds=190)


def test_no_results_and_unavailable_database_are_distinct():
    empty = dict(samples=0, limit=200, unavailable=0, mean_seconds=None, p95_seconds=None)
    assert '끝난 건이 없습니다' in _grading_panel({'receipt_to_graded_24h': empty})
    assert '데이터베이스 상태' in _grading_panel({})
