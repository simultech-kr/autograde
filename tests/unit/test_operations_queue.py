"""Exercise active grading state with actual receipts, recovery and interleaved WAL writes."""
from datetime import datetime, timedelta
import json
from types import SimpleNamespace

import pytest

from autograde import grading_recovery, operations
from autograde.course_runtime import SharedCourseWorker
from autograde.domain import utc_iso
from autograde.operations import OperationsService
from autograde.operations_live_view import overview
from autograde.operations_web import request
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from test_bundle_platform_state import BundleFixture, COURSE, NOW


@pytest.fixture
def classroom(tmp_path, monkeypatch):
    return _classroom(tmp_path, monkeypatch, NOW + timedelta(hours=3))


@pytest.fixture
def active_classroom(tmp_path, monkeypatch):
    return _classroom(tmp_path, monkeypatch, NOW + timedelta(minutes=10))


def _classroom(tmp_path, monkeypatch, observed):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return observed.astimezone(tz)

    monkeypatch.setattr(operations, 'datetime', Clock)
    paths = AppPaths(tmp_path / 'data').ensure()
    store = PlatformStateStore(paths.database)
    student = BundleFixture(store, student_key='private-student')
    student.assignment()
    service = OperationsService(paths, workers=[SimpleNamespace(healthy=True)], cache_seconds=0)

    def submit(number, phase, started_at):
        sid = f'private-submission-{number}'
        student.submit(submission_id=sid, key=f'private-key-{number}', receipt_id=f'private-receipt-{number}',
                       source_digest=str(number) * 64, at=started_at, max_outstanding=10)
        if phase in ('queued', 'running'):
            store.transition_bundle_submission(sid, 'queued', at=started_at)
        if phase == 'running':
            store.transition_bundle_submission(sid, 'running', at=started_at)
        return sid

    return service, store, submit, observed


def worker_card(report):
    return next(card for card in report['readiness']['checks'] if card['id'] == 'workers')


def test_board_separates_receipts_slots_and_http_waiters_across_refreshes(active_classroom, monkeypatch):
    service, store, submit, now = active_classroom
    submit(1, 'queued', now - timedelta(seconds=55))
    slots = dict(in_use=4, limit=4, waiting=3, other='private-slot')
    worker = SharedCourseWorker(store, {}, worker_count=6)
    worker.pool_status = lambda: (True, 6, 6)
    worker.grading_slots = SimpleNamespace(snapshot=lambda: slots)
    service.workers.append(worker)
    transport = dict(active=8, limit=8, waiting=5, wait_limit=8, rejected=1, slow=0, completed=9, timeouts=0)
    service.http_overview = lambda: dict(transport='uvicorn-asgi', web=transport,
                                         api={**transport, 'waiting': 0, 'extra': 'private-api'})
    service.cache_seconds = 15
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=service)
    path = '/instructor/operations'

    def board():
        payload = request(web, 'GET', path + '/status', {}, {}).body
        assert 'private-' not in payload
        return json.loads(payload)['overview']

    _, html = request(web, 'GET', path, {}, {})
    assert 'data-ops-flow data-tone="info">동시 채점 한도 사용 중' in html
    assert '기본 15초간 같은 집계' in html and '조회할 때마다' in html
    assert 'private-' not in html
    monkeypatch.setattr(service, '_read', lambda: pytest.fail('must not bypass the database cache'))
    full = board()
    assert full['metrics'][:2] == [['채점 대기', '1건'], ['최장 대기', '55초']]
    assert '4개를 모두 사용' in full['flow']['guidance'] and '다시 제출할 필요가 없' in full['flow']['guidance']
    assert '웹 5건' in full['request_wait'] and 'IDE' not in full['request_wait']
    assert ['동시 채점 실행 대기', '3건'] in full['health']
    assert not any(item['key'] in {'queue_wait_high', 'workers_unavailable'} for item in full['alerts'])
    slots.update(in_use=2, waiting=0)
    transport.update(waiting=0)
    spare = board()
    assert spare['flow']['label'] == '채점 시작 대기'
    assert spare['request_wait'] == ''
    assert spare['metrics'] == full['metrics'] and spare['observed'] == full['observed']
    worker.pool_status = lambda: (False, 2, 6)
    reduced = board()
    assert reduced['flow']['tone'] == 'error' and reduced['flow']['label'] == '채점 작업자 부족'
    assert '6개 중 2개' in reduced['flow']['guidance']
    assert any(item['key'] == 'workers_unavailable' for item in reduced['alerts'])
    assert 'flow' not in service.diagnostics()


@pytest.mark.parametrize('wait,run,label', [
    (301, 301, '대기·실행 지연'), (301, 300, '채점 시작 지연'), (300, 301, '채점 실행 지연'),
    (300, 300, '동시 채점 한도 사용 중'),
])
def test_duration_warnings_take_priority_over_full_slots(active_classroom, wait, run, label):
    service, _, submit, now = active_classroom
    submit(1, 'queued', now - timedelta(seconds=wait))
    submit(2, 'running', now - timedelta(seconds=run))
    report = service.snapshot()
    report['grading_slots'] = dict(in_use=4, limit=4, waiting=0)
    flow = overview(report, True)['flow']
    assert flow['label'] == label
    assert flow['tone'] == ('warning' if max(wait, run) > 300 else 'info')
    report['alerts'].append('database_unavailable')
    assert overview(report, True)['flow']['label'] == '집계 불가'


def test_validation_and_unknown_time_are_not_reported_as_capacity_pressure(active_classroom):
    service, _, submit, now = active_classroom
    report = service.snapshot()
    report['grading_slots'] = dict(in_use=1, limit=1, waiting=1)
    assert overview(report, True)['flow']['label'] == '대기 없음'
    submit(1, 'accepted', now - timedelta(seconds=10))
    report = service.snapshot()
    report['grading_slots'] = dict(in_use=True, limit=1, waiting=0)
    assert overview(report, True)['flow']['label'] == '채점 시작 대기'
    report['alerts'].append('grading_time_unknown')
    assert overview(report, True)['flow']['label'] == '채점 시간 확인 필요'
    report['alerts'].append('workers_unavailable')
    assert overview(report, True)['flow']['label'] == '채점 서비스 점검 필요'


def test_wal_observation_sees_a_single_snapshot_while_work_finishes(classroom, monkeypatch):
    service, store, submit, now = classroom
    sid = submit(1, 'queued', NOW + timedelta(minutes=1))
    original = operations.active_grading_times

    def finish_on_another_connection(db, stamp):
        assert db.execute('PRAGMA journal_mode').fetchone()[0].lower() == 'wal'
        store.transition_bundle_submission(sid, 'running', at=now - timedelta(seconds=20))
        store.record_bundle_graded_result(sid, result_id='private-result', score=9, max_score=10, at=now)
        return original(db, stamp)

    with monkeypatch.context() as patch:
        patch.setattr(operations, 'active_grading_times', finish_on_another_connection)
        before = service.snapshot()
    after = service.snapshot()
    assert before['grading']['queued'] == 1
    assert before['grading']['oldest_wait_seconds'] == 3 * 3600 - 60
    assert before['grading']['completed_24h'] == before['grading']['receipt_to_graded_24h']['samples'] == 0
    assert 'queue_wait_high' in before['alerts']
    assert after['grading']['queued'] == 0 and after['grading']['oldest_wait_seconds'] is None
    assert after['grading']['completed_24h'] == after['grading']['receipt_to_graded_24h']['samples'] == 1
    assert 'queue_wait_high' not in after['alerts']


def test_recovery_resets_only_current_wait_and_preserves_original_latency(classroom, monkeypatch):
    service, store, submit, now = classroom
    start = NOW + timedelta(minutes=1)
    sid = submit(1, 'running', start)
    original = store.get_bundle_receipt(sid)
    with store._write() as db:
        db.execute("INSERT INTO admin_courses(course_key, code, status, created_at, updated_at) "
                   "VALUES (?,?,'active','now','now')", (COURSE, COURSE))
    for delay in (301, 12):
        retry = now - timedelta(seconds=delay)
        failed = store.transition_bundle_submission(
            sid, 'infra_failed', failure_code='worker_interrupted', failure_message='interrupted',
            at=retry - timedelta(seconds=5))
        monkeypatch.setattr(grading_recovery, 'utc_iso', lambda: utc_iso(retry))
        grading_recovery.retry_interrupted(store, course_key=COURSE, submission_id=sid,
                                           failure_at=failed.updated_at, actor_id='private-actor')
        queued = service.diagnostics()
        assert queued['grading']['queued'] == 1 and queued['grading']['oldest_wait_seconds'] == delay
        assert ('queue_wait_high' in queued['alerts']) == (delay > 300)
        assert 'private-' not in json.dumps(queued)
        store.transition_bundle_submission(sid, 'running', at=retry + timedelta(seconds=2))
        active = service.snapshot()
        assert active['grading']['oldest_wait_seconds'] is None
        assert active['grading']['oldest_running_seconds'] == delay - 2
        assert 'queue_wait_high' not in active['alerts'] and 'grading_running_long' not in active['alerts']
    store.record_bundle_graded_result(sid, result_id='private-result', score=9, max_score=10, at=now)
    finished = service.diagnostics()['grading']
    assert finished['receipt_to_graded_24h']['mean_seconds'] == (now - start).total_seconds()
    assert store.get_bundle_receipt(sid) == original


@pytest.mark.parametrize('delay', [300, 301])
def test_running_duration_uses_started_time_and_never_retries(classroom, delay):
    service, store, submit, now = classroom
    sid = submit(1, 'queued', NOW + timedelta(minutes=3))
    store.transition_bundle_submission(sid, 'running', at=now - timedelta(seconds=delay))
    report = service.diagnostics()
    assert report['grading']['queued'] == 0
    assert report['grading']['oldest_running_seconds'] == delay
    assert 'queue_wait_high' not in report['alerts']
    assert ('grading_running_long' in report['alerts']) == (delay > 300)
    worker = worker_card(report)
    assert worker['state'] == ('warning' if delay > 300 else 'ok')
    assert any(f'{delay}초' in text for text in worker['details'])
    if delay > 300:
        assert any('다시 제출' in action for action in worker['actions'])
    assert store.get_bundle_submission(sid).state == 'running'


@pytest.mark.parametrize('invalid', ['private-stamp', '2026-10-12T09:00:15', '2050-01-01T01:00:00Z'])
def test_mixed_timing_anomalies_do_not_mask_valid_delays_or_expose_text(classroom, invalid):
    service, store, submit, now = classroom
    started = NOW + timedelta(minutes=3)
    waiting = submit(1, 'accepted', started)
    running = submit(2, 'running', started)
    with store._write() as db:
        db.execute("UPDATE bundle_submission_requests SET received_at=? WHERE submission_id=?", (invalid, waiting))
        db.execute("UPDATE bundle_submission_requests SET updated_at=? WHERE submission_id=?", (invalid, running))
    partial = service.diagnostics()
    assert 'grading_time_unknown' in partial['alerts']
    assert worker_card(partial)['state'] == 'warning'
    grading = partial['grading']
    assert grading['oldest_wait_seconds'] is grading['oldest_running_seconds'] is None
    assert grading['wait_time_unavailable'] == grading['running_time_unavailable'] == 1
    submit(3, 'queued', started)
    submit(4, 'running', started)
    mixed = service.diagnostics()
    assert {'grading_time_unknown', 'grading_running_long', 'queue_wait_high'} <= set(mixed['alerts'])
    grading = mixed['grading']
    assert grading['oldest_wait_seconds'] == grading['oldest_running_seconds'] == (now - started).total_seconds()
    assert grading['wait_time_unavailable'] == grading['running_time_unavailable'] == 1
    assert sum('측정한 1건' in detail for detail in worker_card(mixed)['details']) == 2
    assert 'private-' not in json.dumps(mixed)
