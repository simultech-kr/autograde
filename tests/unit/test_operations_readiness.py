from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from types import SimpleNamespace

import pytest

from autograde.operations import OperationsService
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths
from autograde.submission_guard import GUARD_PATH, parse_submission, probe_result


OK = {'state': 'ok', 'code': 'ok', 'http_status': 200}


class Clock:
    def __init__(self):
        self.seconds = 0.0
        self.base = datetime(2026, 10, 31, tzinfo=timezone.utc)

    def __call__(self):
        return self.seconds

    def now(self):
        return self.base + timedelta(seconds=self.seconds)

    def advance(self, seconds):
        self.seconds += seconds


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def healthy(clock):
    timestamp = clock.now().isoformat().replace('+00:00', 'Z')
    return {
        'observed_at': timestamp,
        'workers': {'registered': 2, 'healthy': 2},
        'backup': {'status': 'verified', 'last_success_at': timestamp, 'age_seconds': 0},
    }


def readiness(clock, probe=None, **kwargs):
    return ClassroomReadiness(
        public_api_url='https://api.example:20000',
        public_web_url='https://web.example:20010',
        next_port=18090,
        probe=probe or (lambda *args, **kwargs: dict(OK)),
        clock=clock,
        now=clock.now,
        **kwargs,
    )


@pytest.mark.parametrize('live, size, state', [
    (7, 8, 'error'), (8, 8, 'ok'), (0, 4, 'error'), (9, 8, 'unknown'),
    (False, 4, 'unknown'), (4, 'private', 'unknown'), (0, 0, 'unknown'),
])
def test_submission_workers_measured_separately_from_service_health(clock, healthy, live, size, state):
    healthy['submission_pool'] = {'live': live, 'configured': size}
    worker = cards(readiness(clock).snapshot(healthy))['workers']
    assert worker['state'] == state
    if state == 'unknown':
        assert worker['summary'] == '정상 서비스 2 / 2'
        assert 'private' not in str(worker)
    else:
        assert f'{live} / {size}개 가동' in worker['summary']
        assert '정상 서비스 2 / 2' in worker['details']


def cards(snapshot):
    return {card['id']: card for card in snapshot['checks']}


def finish(service, report):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        result = service.snapshot(report)
        if not result['checking']:
            return result
        threading.Event().wait(.002)
    pytest.fail('bounded readiness job did not finish')


@pytest.fixture
def measured(healthy):
    return {**healthy, 'schema': 'autograde-operations-v1', 'alerts': [], 'database': 'readable',
            'storage': {'free_bytes': 1024**3, 'total_bytes': 10 * 1024**3},
            'grading': {'queued': 1, 'oldest_wait_seconds': 300, 'running': 0}}


@pytest.mark.parametrize('change,level,message', [
    ({'database': 'unavailable'}, 'error', '제출 기록 DB'),
    ({'storage': None}, 'warning', '남은 저장 공간'),
    ({'storage': {'total_bytes': 0, 'free_bytes': 0}}, 'warning', '남은 저장 공간'),
    ({'storage': {'total_bytes': 10**12, 'free_bytes': True}}, 'warning', '남은 저장 공간'),
    ({'storage': {'total_bytes': 10**12, 'free_bytes': 2**100}}, 'warning', '남은 저장 공간'),
    ({'storage': {'total_bytes': 2 * 1024**3, 'free_bytes': 1024**3 - 1}}, 'error', '저장 공간이 부족'),
    ({'storage': {'total_bytes': 20 * 1024**3, 'free_bytes': 2 * 1024**3 - 1}}, 'error', '저장 공간이 부족'),
    ({'grading': {'queued': 1, 'oldest_wait_seconds': 301}}, 'warning', '5분 넘게'),
    ({'grading': {'queued': 1, 'oldest_wait_seconds': None}}, 'warning', '채점 대기 상태'),
    ({'grading': {'queued': False, 'oldest_wait_seconds': 0}}, 'warning', '채점 대기 상태'),
    ({'grading': {'queued': 1, 'oldest_wait_seconds': 'private-value'}}, 'warning', '채점 대기 상태'),
    ({'alerts': ['database_unavailable']}, 'error', '제출 기록 DB'),
    ({'alerts': ['storage_low']}, 'error', '저장 공간이 부족'),
    ({'alerts': ['storage_unknown']}, 'warning', '남은 저장 공간'),
    ({'alerts': ['queue_wait_high']}, 'warning', '5분 넘게'),
])
def test_acceptance_risk_overrides_healthy_workers_during_cached_network_check(clock, measured, change, level, message):
    calls = []
    service = readiness(clock, lambda *args, **kwargs: calls.append(args) or OK)
    assert service.start()
    initial = finish(service, measured)
    assert initial['state'] == 'ready'  # Exactly 1 GiB, 10% and 300 seconds.
    bad = service.snapshot({**measured, **change})
    assert bad['state'] == 'attention' and tuple(cards(bad)) == tuple(cards(initial))
    worker = cards(bad)['workers']
    assert worker['state'] == level and message in worker['summary']
    assert worker['actions'] and 'private-value' not in json.dumps(bad)
    if change.get('storage') and change['storage']['total_bytes'] == 20 * 1024**3:
        assert '9.9%' in ' '.join(worker['details'])
    recovered = service.snapshot({**measured, 'alerts': ['grading_failures', 'seat_reporting_attention']})
    assert recovered['state'] == 'ready' and len(calls) == 7


@pytest.mark.parametrize('field', ['database', 'storage', 'grading'])
def test_missing_operational_observations_block_ready(clock, measured, field):
    service = readiness(clock)
    measured.pop(field)
    assert service.start()
    result = finish(service, measured)
    assert result['state'] == 'attention'
    assert cards(result)['workers']['state'] in {'warning', 'error'}


@pytest.mark.parametrize('changes', [
    {'running': 1}, {'running': 1, 'oldest_running_seconds': 301},
    {'running': 2, 'oldest_running_seconds': 18, 'running_time_unavailable': 1},
    {'running': 1, 'oldest_running_seconds': 'private-value'},
    {'running': 1, 'oldest_running_seconds': True},
    {'running': 1, 'oldest_running_seconds': -1},
    {'running': 1, 'oldest_running_seconds': 2**63},
    {'running': 1, 'oldest_running_seconds': 12, 'running_time_unavailable': False},
    {'running': 0, 'oldest_running_seconds': 30},
    {'running': 'private-value'}, {'running': False}, {'running': -1},
    {'wait_time_unavailable': 1}, {'wait_time_unavailable': 'private-value'},
])
def test_unobserved_and_long_running_jobs_cannot_appear_ready(clock, measured, changes):
    service = readiness(clock)
    assert service.start()
    assert finish(service, measured)['state'] == 'ready'
    measured['grading'].update(changes)
    result = service.snapshot(measured)
    worker = cards(result)['workers']
    assert result['state'] == 'attention' and worker['state'] == 'warning'
    assert worker['actions'] and 'private-value' not in json.dumps(result)


@pytest.mark.parametrize('alert', ['grading_running_long', 'grading_time_unknown'])
def test_running_alerts_survive_normal_counts_and_clear_after_recovery(clock, measured, alert):
    service = readiness(clock)
    measured['grading'].update(running=1, oldest_running_seconds=300)
    assert service.start()
    assert finish(service, measured)['state'] == 'ready'
    worker = cards(service.snapshot({**measured, 'alerts': [alert]}))['workers']
    assert worker['state'] == 'warning' and worker['actions']
    assert service.snapshot(measured)['state'] == 'ready'


def test_storage_and_queue_problems_do_not_hide_a_failed_engine(clock, measured, monkeypatch):
    service = readiness(clock, grading_runtime='docker')
    failure = dict(code='unavailable', summary='엔진 확인 실패', action='엔진 확인 필요')
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', lambda _: failure)
    measured.update(database='unavailable', storage=None, grading=None,
                    alerts=['database_unavailable', 'queue_wait_high', 'storage_unknown', 'private-value'])
    assert service.start()
    result = finish(service, measured)
    worker = cards(result)['workers']
    assert result['state'] == 'attention' and worker['state'] == 'error'
    assert worker['summary'] == failure['summary'] and failure['action'] in worker['actions']
    assert all(s in ' '.join(worker['details']) for s in ('제출 기록 DB', '저장 공간', '5분 넘게'))
    assert 'private-value' not in json.dumps(worker)


def test_readiness_consumes_real_db_and_disk_observations(tmp_path, clock, healthy, monkeypatch):
    paths = AppPaths(tmp_path / 'data').ensure()
    PlatformStateStore(paths.database)
    service = readiness(clock)
    operations = OperationsService(paths, workers=[SimpleNamespace(healthy=True)], cache_seconds=0, readiness=service)
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=10 * 1024**3, free=2 * 1024**3))
    assert service.start()
    live = operations.snapshot()
    assert finish(service, {**live, 'backup': healthy['backup']})['state'] == 'ready'
    paths.database.rename(tmp_path / 'stopped.sqlite3')
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=10 * 1024**3, free=512))
    failed = operations.snapshot()
    assert {'database_unavailable', 'storage_low'} <= set(failed['alerts'])
    assert failed['readiness']['state'] == 'attention'
    worker = cards(failed['readiness'])['workers']
    assert worker['state'] == 'error' and '제출 기록 DB' in worker['summary']
    assert '저장 공간이 부족' in ' '.join(worker['details'])
    assert 'stopped.sqlite3' not in json.dumps(failed['readiness'])


@pytest.mark.parametrize(('seconds', 'expected'), [
    (14 * 86400 + 1, 'ok'), (14 * 86400, 'warning'), (1, 'warning'), (0, 'error'), (-1, 'error'),
])
def test_routes_share_earliest_verified_expiry_per_listener(clock, healthy, seconds, expected):
    def probe(url, kind, **kwargs):
        if not url.startswith('https:'):
            return OK
        seconds_left = seconds if kind == 'ide_api' else 30 * 86400
        return dict(OK, tls_not_after=int(clock.now().timestamp()) + seconds_left,
                    common_name='sensitive.example')

    service = readiness(clock, probe)
    assert service.start()
    snapshot = finish(service, healthy)
    card = cards(snapshot)['external']
    assert card['state'] == expected
    assert snapshot['state'] == ('ready' if expected == 'ok' else 'attention')
    notices = [s for s in card['details'] if '인증서 만료 시각' in s]
    assert len(notices) == 2 and all(' KST' in s for s in notices)
    assert '학생 포털' in notices[0] and '30일' in notices[0]
    assert '채점 API' in notices[1]
    if expected != 'ok':
        assert '채점 API' in card['summary'] and '학생 포털' not in card['summary']
        assert 'nginx -t' in card['actions'][0]
    assert 'sensitive' not in json.dumps(snapshot)


def test_checked_certificate_can_expire_while_observation_is_cached(clock, healthy):
    calls = []
    def probe(url, *a, **kw):
        calls.append(url)
        return dict(OK, tls_not_after=int(clock.now().timestamp()) + 5)
    service = readiness(clock, probe)
    assert service.start()
    assert cards(finish(service, healthy))['external']['state'] == 'warning'
    clock.advance(6)
    card = cards(service.snapshot(healthy))['external']
    assert card['state'] == 'error' and '만료' in card['summary']
    assert len(calls) == 7


def test_initial_views_do_not_start_a_probe(clock, healthy):
    calls = []
    service = readiness(clock, lambda *args, **kwargs: calls.append(args))
    for _ in range(3):
        result = service.snapshot(healthy)
        assert result['schema'] == 'autograde-classroom-readiness-v1'
        assert result['state'] == 'not_checked'
        assert result['checked_at'] is None
        assert not result['checking'] and not result['stale']
        assert result['retry_after_seconds'] == result['fresh_for_seconds'] == 0
        assert {key: card['state'] for key, card in cards(result).items()} == {
            'next': 'unknown', 'external': 'unknown', 'workers': 'ok', 'backup': 'ok',
        }
    assert calls == []


def test_misrouted_ide_path_overrides_green_generic_health(clock, healthy):
    def probe(url, expected, *, timeout):
        if url.endswith('/v1/healthz'):
            return dict(state='error', code='not_found', http_status=404)
        return dict(OK)
    service = readiness(clock, probe)
    assert service.start()
    snapshot = finish(service, healthy)
    assert snapshot['state'] == 'attention'
    external = cards(snapshot)['external']
    assert external['state'] == 'error' and any('IDE API 포트' in a for a in external['actions'])
    assert any('/v1/healthz' in d and '404' in d for d in external['details'])


def test_python_check_is_opt_in_and_an_image_check_cannot_clear_a_failed_run(clock, healthy, monkeypatch):
    pin = 'private.example/fixed-stdio@sha256:' + 'a' * 64
    worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=pin, python_enabled=True)
    service = readiness(clock, grading_runtime='docker')
    service.register_validation_worker(worker, runner_image=pin)
    normal = dict(code='ok', summary='이미지 확인', action='')
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', lambda _: normal)
    monkeypatch.setattr('autograde.operations_readiness.check_instructor_image', lambda *_: normal)
    runs = []

    def exercise(runtime, image):
        runs.append((runtime, image))
        if len(runs) == 1:
            return dict(code='python_score_mismatch', summary='결과 불일치', action='예제 확인')
        return dict(code='ok', summary='채점 성공', elapsed_ms=5100)

    monkeypatch.setattr('autograde.operations_readiness.exercise_python', exercise)
    assert service.start()
    assert finish(service, healthy)['python_available'] and not runs
    assert not service.start(with_python=True)
    clock.advance(31)
    assert service.start(with_python=True)
    failed = finish(service, healthy)
    assert cards(failed)['validation']['summary'] == '결과 불일치' and failed['state'] == 'attention'
    clock.advance(31)
    assert service.start()
    assert cards(finish(service, healthy))['validation']['state'] == 'warning'
    assert runs == [('docker', pin)]
    clock.advance(31)
    assert service.start(with_python=True)
    recovered = finish(service, healthy)
    assert '5.1초' in str(cards(recovered)['validation']) and recovered['state'] == 'ready'
    assert pin not in str(recovered) and len(runs) == 2
    clock.advance(31)
    worker.runner_image = 'other'
    assert service.start(with_python=True)
    assert cards(finish(service, healthy))['validation']['state'] == 'error' and len(runs) == 2
    worker.python_enabled = False
    assert not service.snapshot(healthy)['python_available']
    with pytest.raises(ValueError):
        service.start(with_python=True)


@pytest.mark.parametrize('previous_failure', [False, True])
def test_python_check_skips_busy_slots_without_changing_previous_result(clock, healthy, monkeypatch, previous_failure):
    from autograde.grading_slots import GradingSlots

    slots = GradingSlots(1)
    pin = 'private.example/fixed-stdio@sha256:' + 'a' * 64
    worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=pin,
                             python_enabled=True, grading_slots=slots)
    service = readiness(clock, grading_runtime='docker')
    service.register_validation_worker(worker, runner_image=pin)
    normal = dict(code='ok', summary='이미지 확인', action='')
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', lambda _: normal)
    monkeypatch.setattr('autograde.operations_readiness.check_instructor_image', lambda *_: normal)
    runs = []

    def exercise(runtime, image):
        runs.append(slots.snapshot())
        if previous_failure and len(runs) == 1:
            return dict(code='python_score_mismatch', summary='결과 불일치', action='예제 확인')
        return dict(code='ok', summary='채점 성공', elapsed_ms=1000)

    monkeypatch.setattr('autograde.operations_readiness.exercise_python', exercise)
    if previous_failure:
        assert service.start(with_python=True)
        assert cards(finish(service, healthy))['validation']['state'] == 'error'
        clock.advance(31)
    with slots.acquire() as admitted:
        assert admitted
        assert service.start(with_python=True)
        result = finish(service, healthy)
        card = cards(result)['validation']
        assert card['state'] == 'warning' and '진행 중' in card['summary']
        assert '다시 시도' in card['actions'][0] and pin not in str(result)
        assert cards(result)['workers']['state'] == 'ok'
        assert len(runs) == int(previous_failure)
        assert slots.snapshot() == dict(limit=1, in_use=1, waiting=0)

    # Image-only checks must retain a real failure, but a busy slot does not create one.
    clock.advance(31)
    assert service.start()
    assert cards(finish(service, healthy))['validation']['state'] == ('warning' if previous_failure else 'ok')
    clock.advance(31)
    assert service.start(with_python=True)
    assert finish(service, healthy)['state'] == 'ready'
    assert runs == [dict(limit=1, in_use=1, waiting=0)] * (1 + int(previous_failure))
    assert slots.snapshot() == dict(limit=1, in_use=0, waiting=0)


@pytest.mark.parametrize('runtime', ['docker', 'podman', 'pilot-local'])
def test_workers_card_tracks_isolated_engine_and_manual_recovery(clock, healthy, monkeypatch, runtime):
    calls = []
    def probe(name):
        calls.append(name)
        if len(calls) == 1:
            return {'runtime': name, 'code': 'unavailable', 'summary': '엔진 연결 실패', 'action': '소켓을 확인하세요.'}
        return {'runtime': name, 'code': 'ok', 'summary': '엔진 정상', 'action': ''}
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', probe)
    service = readiness(clock, grading_runtime=runtime)
    isolated = runtime != 'pilot-local'
    assert cards(service.snapshot(healthy))['workers']['state'] == ('unknown' if isolated else 'ok')
    assert not calls
    assert service.start()
    first = finish(service, healthy)
    if isolated:
        assert first['state'] == 'attention'
        worker = cards(first)['workers']
        assert worker['state'] == 'error' and worker['summary'] == '엔진 연결 실패'
        assert '소켓을 확인하세요.' in worker['actions']
    else:
        assert first['state'] == 'ready'
    clock.advance(31)
    assert service.start()
    second = finish(service, healthy)
    assert second['state'] == 'ready'
    assert cards(second)['workers']['state'] == 'ok'
    assert calls == ([runtime, runtime] if isolated else [])


def test_validation_worker_status_does_not_trust_aggregate_health_or_override_pin(clock, healthy, monkeypatch):
    inspected = []
    pin = 'private.example/workshop@sha256:' + 'a' * 64
    def inspect(runtime, image):
        inspected.append((runtime, image))
        return {'code': 'ok', 'summary': '지정된 이미지 확인', 'action': ''}
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine',
                        lambda runtime: {'code': 'ok', 'summary': '정상'})
    monkeypatch.setattr('autograde.operations_readiness.check_instructor_image', inspect)
    service = readiness(clock, grading_runtime='podman')
    worker = SimpleNamespace(healthy=True, grading_runtime='podman', runner_image='unexpected:latest')
    service.register_validation_worker(worker, runner_image=pin)
    assert cards(service.snapshot(healthy))['validation']['state'] == 'error'
    assert not inspected
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'attention'
    assert cards(result)['workers']['state'] == 'ok'
    assert '설정과 다릅니다' in cards(result)['validation']['summary']
    assert 'private.example' not in json.dumps(result) and 'unexpected' not in json.dumps(result)
    worker.runner_image = pin
    worker.grading_runtime = 'docker'
    assert cards(service.snapshot(healthy))['validation']['state'] == 'error'
    worker.grading_runtime = 'podman'
    assert service.snapshot(healthy)['state'] == 'ready'
    worker.healthy = False
    assert '응답하지 않습니다' in cards(service.snapshot(healthy))['validation']['summary']
    assert service.snapshot(healthy)['state'] == 'attention'
    assert inspected == [('podman', pin)]


def test_failed_engine_skips_image_inspection_and_reports_recovery(clock, healthy, monkeypatch):
    engine = {'code': 'unavailable', 'summary': '엔진 연결 실패', 'action': '엔진 상태 확인'}
    pin = 'private.example/instructor@sha256:' + 'a' * 64
    service = readiness(clock, grading_runtime='docker')
    worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=pin)
    service.register_validation_worker(worker, runner_image=pin)
    calls = []
    def inspect(runtime, image):
        calls.append(image)
        if len(calls) == 1:
            return {'code': 'runner_image_missing', 'summary': '이미지 없음', 'action': '이미지 준비'}
        return {'code': 'ok', 'summary': '지정된 이미지 확인', 'action': ''}
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', lambda runtime: dict(engine))
    monkeypatch.setattr('autograde.operations_readiness.check_instructor_image', inspect)
    assert cards(service.snapshot(healthy))['validation']['state'] == 'unknown'
    assert service.start()
    result = finish(service, healthy)
    assert cards(result)['validation']['state'] == 'error'
    assert not calls
    engine.update(code='ok', summary='정상')
    clock.advance(31)
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'attention'
    assert cards(result)['validation']['actions'] == ['이미지 준비']
    clock.advance(31)
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'ready'
    assert '정답 100점과 오답 0점' in ' '.join(cards(result)['validation']['actions'])
    assert calls == [pin, pin]


def test_concurrent_starts_are_single_flight_and_live_state_is_still_visible(clock, healthy):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def probe(url, expected, *, timeout):
        calls.append((url, expected, timeout))
        if len(calls) == 1:
            entered.set()
            assert release.wait(2), 'test did not release first probe'
        return dict(OK)

    service = readiness(clock, probe)
    barrier = threading.Barrier(8)

    def start():
        barrier.wait(timeout=2)
        return service.start()

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(start) for _ in range(8)]
            started = [future.result(timeout=2) for future in futures]
        assert started.count(True) == 1
        assert entered.wait(1)
        clock.advance(31)
        assert service.start() is False  # Expired cooldown never permits an overlapping job.
        pending = service.snapshot(healthy)
        assert pending['state'] == 'checking'
        assert pending['fresh_for_seconds'] == 0
        assert cards(pending)['next']['state'] == cards(pending)['external']['state'] == 'checking'
        broken = deepcopy(healthy)
        broken['workers']['healthy'] = 0
        broken['backup']['status'] = 'failed'
        assert cards(service.snapshot(broken))['workers']['state'] == 'error'
        assert cards(service.snapshot(broken))['backup']['state'] == 'error'
    finally:
        release.set()
    result = finish(service, healthy)
    assert result['state'] == 'ready'
    assert result['fresh_for_seconds'] == 300
    assert calls == [
        ('http://127.0.0.1:18090/app/healthz', 'next', 3.0),
        ('https://web.example:20010/app/healthz', 'next', 3.0),
        ('https://web.example:20010/readyz', 'ready', 3.0),
        ('https://api.example:20000/readyz', 'ready', 3.0),
        ('https://api.example:20000/v1/healthz', 'ide_api', 3.0),
        ('https://api.example:20000' + GUARD_PATH, 'submission_initial', 3.0),
        ('https://api.example:20000' + GUARD_PATH, 'submission_guard', 3.0),
    ]


def test_cooldown_freshness_expiry_and_manual_refresh_use_deterministic_clock(clock, healthy):
    calls = []

    def probe(*args, **kwargs):
        calls.append(args)
        return dict(OK)

    service = readiness(clock, probe)
    assert service.start()
    completed = finish(service, healthy)
    assert completed['state'] == 'ready'
    assert completed['checked_at'] == '2026-10-31T00:00:00Z'
    assert completed['retry_after_seconds'] == 30
    assert completed['fresh_for_seconds'] == 300
    clock.advance(29.1)
    assert service.snapshot(healthy)['retry_after_seconds'] == 1
    assert service.start() is False
    clock.advance(.9)
    assert service.start()
    completed = finish(service, healthy)
    assert completed['checked_at'] == '2026-10-31T00:00:30Z'
    clock.advance(299.1)
    assert service.snapshot(healthy)['fresh_for_seconds'] == 1
    clock.advance(.9)
    stale = service.snapshot(healthy)
    assert stale['state'] == 'stale' and stale['stale']
    assert stale['fresh_for_seconds'] == stale['retry_after_seconds'] == 0
    assert len(calls) == 14  # Reading expired results does not perform outbound work.
    assert service.start()
    refreshed = finish(service, healthy)
    assert refreshed['state'] == 'ready' and not refreshed['stale']
    assert refreshed['fresh_for_seconds'] == 300
    assert len(calls) == 21


@pytest.mark.parametrize('local_failure', [False, True])
def test_local_and_public_next_failures_provide_distinct_recovery_steps(clock, healthy, local_failure):
    def probe(url, expected, **kwargs):
        if url.startswith('http://127.') and local_failure:
            return {'state': 'error', 'code': 'connection_refused', 'http_status': None}
        if url == 'https://web.example:20010/app/healthz':
            return {'state': 'error', 'code': 'not_found', 'http_status': 404}
        return dict(OK)

    service = readiness(clock, probe)
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'attention'
    by_id = cards(result)
    assert by_id['next']['state'] == ('error' if local_failure else 'ok')
    assert by_id['external']['state'] == 'error'
    assert 'HTTP 404' in json.dumps(by_id['external'])
    assert any('Nginx' in action for action in by_id['external']['actions'])
    assert any('먼저 Next.js' in action for action in by_id['external']['actions']) is local_failure
    assert any('npm start' in action for action in by_id['next']['actions']) is local_failure
    if local_failure:
        steps = by_id['next']['actions']
        assert any('기관 설치판' in step and '직접 다시 설치' in step and '복원' in step for step in steps)
        assert any('Git' in step and '--check' in step and '--build' in step for step in steps)
        assert all('npm ci' not in step and 'npm run build' not in step for step in steps)


@pytest.mark.parametrize('response', [
    None, [], 'sensitive payload',
    {'state': 'ok', 'code': 'ok', 'http_status': True},
    {'state': 'ok', 'code': 'ok', 'http_status': '200'},
    {'state': 'ok', 'code': 'ok', 'http_status': 204},
    {'state': True, 'code': 'ok', 'http_status': 200},
    {'state': 'error', 'code': 'ok', 'http_status': 200},
    {'state': 'ok', 'code': 'secret response body', 'http_status': 200},
    {'state': 'ok', 'code': ['unhashable private value'], 'http_status': 200},
])
def test_invalid_probe_results_cannot_make_network_healthy_or_leak_payload(clock, healthy, response):
    service = readiness(clock, lambda *args, **kwargs: response)
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'attention'
    assert cards(result)['next']['state'] == cards(result)['external']['state'] == 'error'
    encoded = json.dumps(result)
    assert 'sensitive payload' not in encoded and 'secret response body' not in encoded
    assert 'private value' not in encoded
    assert 'api.example' not in encoded and 'web.example' not in encoded


def test_probe_exceptions_and_extra_fields_are_sanitized_and_other_checks_continue(clock, healthy):
    calls = []

    def probe(url, expected, **kwargs):
        calls.append(url)
        if len(calls) == 2:
            raise RuntimeError('Authorization: token secret-token https://private.example/student')
        return {**OK, 'body': 'secret-response', 'headers': {'Set-Cookie': 'session=secret-cookie'}}

    service = readiness(clock, probe)
    assert service.start()
    result = finish(service, healthy)
    assert len(calls) == 7
    assert cards(result)['next']['state'] == 'ok'
    assert cards(result)['external']['state'] == 'error'
    encoded = json.dumps(result)
    for private in ('secret-token', 'secret-response', 'secret-cookie', 'private.example'):
        assert private not in encoded


@pytest.mark.parametrize(('workers', 'state'), [
    ({'registered': 0, 'healthy': 0}, 'error'),
    ({'registered': 2, 'healthy': 1}, 'error'),
    ({'registered': 1, 'healthy': 2}, 'unknown'),
    ({'registered': -1, 'healthy': -1}, 'unknown'),
    ({'registered': True, 'healthy': True}, 'unknown'),
    ({'registered': 2, 'healthy': '2'}, 'unknown'),
    ({}, 'unknown'),
])
def test_absent_failed_and_invalid_workers_are_not_healthy(clock, healthy, workers, state):
    service = readiness(clock)
    healthy['workers'] = workers
    assert cards(service.snapshot(healthy))['workers']['state'] == state
    assert service.start()
    assert finish(service, healthy)['state'] == 'attention'


@pytest.mark.parametrize("delta", [
    None, "private-student", {}, dict(status="unknown", receipts=None, results=None, published=None),
    dict(status="same", receipts=1, results=0, published=0),
    dict(status="changed", receipts=0, results=0, published=0),
    dict(status="changed", receipts=False, results=1, published=0),
    dict(status="changed", receipts=0, results=0, published="private-student"),
    dict(status="changed", receipts=0, results=-1, published=0),
    dict(status="changed", receipts=2**63, results=0, published=0),
])
def test_unknown_backup_changes_do_not_claim_zero_or_echo_private_data(clock, healthy, delta):
    healthy["backup"].update(coverage="current", submission_delta=delta)
    card = cards(readiness(clock).snapshot(healthy))["backup"]
    assert card["state"] == "ok"  # the existing freshness check is separate
    assert "비교할 수 없습니다" in card["summary"]
    assert "접수 0건" not in str(card) and "private-student" not in str(card)


def test_post_backup_publication_is_shown_separately_from_new_receipts(clock, healthy):
    healthy["backup"].update(coverage="current", submission_delta=dict(
        status="changed", receipts=0, results=0, published=1, private="hidden-path"))
    service = readiness(clock)
    card = cards(service.snapshot(healthy))["backup"]
    assert "접수 0건 · 채점 0건 · 공개 1건" in card["summary"]
    assert "hidden-path" not in str(card) and card["state"] == "ok"
    healthy["backup"].update(coverage="closure_changed")
    closed = cards(service.snapshot(healthy))["backup"]
    assert closed["state"] == "error" and "공개 1건" not in str(closed)


@pytest.mark.parametrize(('backup', 'state'), [
    ({}, 'warning'),
    ({'status': 'failed', 'last_success_at': '2026-10-31T00:00:00Z', 'age_seconds': 0}, 'error'),
    ({'status': 'verified', 'last_success_at': '2026-10-29T00:00:00Z', 'age_seconds': 172800}, 'warning'),
    ({'status': 'verified', 'last_success_at': '2026-10-31T00:00:00Z', 'age_seconds': -1}, 'warning'),
    ({'status': 'verified', 'last_success_at': '2026-10-31T00:00:00Z', 'age_seconds': False}, 'warning'),
    ({'status': 'verified', 'last_success_at': '2026-10-31T00:00:00Z', 'age_seconds': '0'}, 'warning'),
    ({'status': 'verified', 'last_success_at': '2026-10-31T00:00:00', 'age_seconds': 0}, 'warning'),
    ({'status': 'verified', 'last_success_at': '2026-11-01T00:00:00Z', 'age_seconds': 0}, 'warning'),
    ({'status': 'verified', 'last_success_at': 'untrusted private backup path', 'age_seconds': 0}, 'warning'),
])
def test_missing_failed_stale_or_invalid_backups_are_not_healthy(clock, healthy, backup, state):
    service = readiness(clock)
    healthy['backup'] = backup
    snapshot = service.snapshot(healthy)
    assert cards(snapshot)['backup']['state'] == state
    assert 'untrusted private backup path' not in json.dumps(snapshot)
    assert service.start()
    assert finish(service, healthy)['state'] == 'attention'


@pytest.mark.parametrize('origins', [{}, {'public_web_url': 'https://web.example'}, {'public_api_url': 'https://api.example'}])
def test_unconfigured_service_does_no_io_and_does_not_report_ready(clock, healthy, origins):
    calls = []
    service = ClassroomReadiness(probe=lambda *args, **kwargs: calls.append(args), clock=clock, now=clock.now, **origins)
    assert service.start()
    result = finish(service, healthy)
    assert result['state'] == 'attention'
    assert cards(result)['next']['state'] == cards(result)['external']['state'] == 'unknown'
    assert calls == []


@pytest.mark.parametrize('port', [True, 0, -1, 65536, '18082', 18082.0])
def test_invalid_local_ports_are_rejected_before_any_probe(port):
    with pytest.raises(ValueError, match='valid port'):
        ClassroomReadiness(next_port=port)


def test_report_inputs_cannot_override_targets_and_snapshot_mutations_do_not_persist(clock, healthy):
    calls = []

    def probe(url, expected, **kwargs):
        calls.append(url)
        return {'state': 'error', 'code': 'not_found', 'http_status': 404}

    healthy.update(public_web_url='http://169.254.169.254', next_port=1234, target='http://untrusted.example')
    service = readiness(clock, probe)
    assert service.start()
    result = finish(service, healthy)
    assert all('169.254' not in target and 'untrusted' not in target and ':1234' not in target for target in calls)
    cards(result)['external']['actions'].append('injected display text')
    cards(result)['next']['state'] = 'ok'
    repeated = service.snapshot(healthy)
    assert 'injected display text' not in json.dumps(repeated)
    assert cards(repeated)['next']['state'] == 'error'
    assert len(calls) == 7


def test_operations_views_diagnostics_and_cache_expiry_never_trigger_network(tmp_path, clock):
    calls = []

    def probe(url, expected, **kwargs):
        calls.append(url)
        return {**OK, 'body': 'private-response'}

    service = readiness(clock, probe)
    paths = AppPaths(tmp_path / 'data').ensure()
    PlatformStateStore(paths.database)
    operations = OperationsService(paths, workers=[SimpleNamespace(healthy=True)], cache_seconds=0, readiness=service)
    for _ in range(3):
        assert operations.snapshot()['readiness']['state'] == 'not_checked'
        assert operations.diagnostics()['readiness']['state'] == 'not_checked'
    assert calls == []
    assert operations.check_readiness()
    finish(service, operations.snapshot())
    assert len(calls) == 7
    clock.advance(301)
    for _ in range(3):
        assert operations.snapshot(force=True)['readiness']['state'] == 'stale'
        diagnostics = operations.diagnostics()
        assert diagnostics['readiness']['state'] == 'stale'
        encoded = json.dumps(diagnostics)
        assert 'private-response' not in encoded
        assert 'web.example' not in encoded and 'api.example' not in encoded
    assert len(calls) == 7


@contextmanager
def health_server():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(self.path)
            assert self.path == GUARD_PATH and self.headers.get_all('Content-Length') == ['0']
            assert self.headers.get_all('Content-Type') == ['application/gzip']
            assert not any(k in self.headers for k in ('Cookie', 'Authorization', 'Proxy-Authorization'))
            key, baseline = parse_submission(self.headers, probe=True)
            assert (baseline == 'none') == (requests.count(GUARD_PATH) == 1)
            self.respond(probe_result(key, baseline))

        def do_GET(self):
            requests.append(self.path)
            payload = ({'ok': True, 'service': 'autograde-instructor-web', 'contract_version': '1'}
                       if self.path == '/app/healthz' else {'status': 'ready'})
            if self.path == '/v1/healthz':
                payload = {'status': 'ok', 'service': 'autograde-ide-api', 'contract_version': '1'}
            self.respond(payload)

        def respond(self, payload):
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
    thread.start()
    try:
        yield server.server_port, requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
        assert not thread.is_alive()


def test_real_loopback_next_web_and_api_services_are_checked(clock, healthy):
    with health_server() as (web_port, web_requests), health_server() as (api_port, api_requests):
        service = ClassroomReadiness(
            public_web_url=f'http://127.0.0.1:{web_port}', public_api_url=f'http://127.0.0.1:{api_port}',
            next_port=web_port, clock=clock, now=clock.now,
        )
        assert service.snapshot(healthy)['state'] == 'not_checked'
        assert web_requests == api_requests == []
        assert service.start()
        result = finish(service, healthy)
        assert result['state'] == 'ready'
        assert all(card['state'] == 'ok' for card in result['checks'])
        assert web_requests == ['/app/healthz', '/app/healthz', '/readyz']
        assert api_requests == ['/readyz', '/v1/healthz', GUARD_PATH, GUARD_PATH]
        assert '헤더 전달' in cards(result)['external']['summary']


def test_explicit_export_check_preserves_cached_result_until_rechecked(clock, healthy, tmp_path):
    root = tmp_path.resolve() / 'data' / 'cache' / 'restricted'
    root.parent.mkdir(parents=True)
    root.touch()
    service = readiness(clock, export_cache=root)
    initial = service.snapshot(healthy)
    assert cards(initial)['exports']['state'] == 'unknown'
    assert service.start()
    report = finish(service, healthy)
    assert report['state'] == 'attention'
    notice = cards(report)['exports']
    assert notice['state'] == 'error' and notice['actions']
    assert str(tmp_path) not in str(report)
    root.unlink()
    assert not service.start()
    assert cards(service.snapshot(healthy))['exports'] == notice
    clock.advance(31)
    assert service.start()
    recovered = finish(service, healthy)
    assert recovered['state'] == 'ready'
    assert cards(recovered)['exports']['state'] == 'ok'
    assert not root.exists()
