from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import json
import hashlib
import os
import sqlite3
import threading
import uuid

import pytest

from autograde.operations import OperationsService, SeatRegistry, age_seconds
from autograde.platform_auth import new_public_id
from autograde.operations_web import request, _time
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore, PlatformAccessDenied
from autograde.settings import AppPaths


@pytest.fixture
def operations(tmp_path):
    paths = AppPaths(tmp_path / 'data').ensure()
    PlatformStateStore(paths.database)
    return OperationsService(paths, workers=[SimpleNamespace(healthy=True)], cache_seconds=0)


def payload(seat='lab-01'):
    return {'seat_id': seat, 'report_id': str(uuid.uuid4()), 'ide_version':'0.5.20', 'extension_version':'0.5.20',
            'platform':'darwin', 'architecture':'arm64', 'cleanup':'unknown', 'update':'unknown'}


def test_no_backup_and_unreported_seat_are_not_falsely_healthy(operations):
    issued = operations.seats.register('lab-01', '실습실 1')
    report = operations.snapshot()
    assert report['backup']['status'] == 'unknown'
    assert 'backup_attention' in report['alerts']
    assert report['seats'][0]['presence'] == 'unreported'
    assert 'seat_reporting_attention' in report['alerts']
    assert report['grading']['queued'] == 0 and report['grading']['failure_rate_24h'] is None
    assert issued['report_token'] not in json.dumps(report)


@pytest.fixture
def healthy_operations(operations, monkeypatch):
    backup = operations.paths.root / '.operations' / 'backup-status.json'
    backup.parent.mkdir(exist_ok=True)
    backup.write_text(json.dumps({'status': 'verified', 'last_success_at': datetime.now(timezone.utc).isoformat()}))
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(free=10 * 1024**3, total=100 * 1024**3))
    assert operations.snapshot()['status'] == 'ok'
    return operations


def test_active_unreported_stale_and_unknown_seats_need_attention_without_claiming_failure(healthy_operations):
    operations = healthy_operations
    token = operations.seats.register('lab-01', '01')['report_token']
    report = operations.snapshot()
    assert report['status'] == 'attention' and report['alerts'] == ['seat_reporting_attention']
    operations.report_seat_status(token, payload())
    report = operations.snapshot()
    assert report['status'] == 'attention' and report['alerts'] == ['seat_state_unknown']
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET last_seen_at=?', ((datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat(),))
    report = operations.snapshot()
    assert report['seats'][0]['presence'] == 'stale'
    assert report['alerts'] == ['seat_reporting_attention']
    operations.seats.revoke('lab-01')
    assert operations.snapshot()['status'] == 'ok'


@pytest.mark.parametrize('damaged', ['[]', 'null', '"private-sentinel"', '{invalid',
    json.dumps({'private-sentinel': 'secret'}), json.dumps({**payload(), 'cleanup': '<script>private-sentinel</script>'}),
    json.dumps({**payload(), 'seat_id': 'wrong-seat'}), ' ' * 8193, '[' * 1100 + ']' * 1100])
def test_one_damaged_retained_report_preserves_other_seats_and_policy_management(healthy_operations, damaged):
    operations = healthy_operations
    first = operations.seats.register('lab-01', '01')['report_token']
    second = operations.seats.register('lab-02', '02')['report_token']
    operations.report_seat_status(first, {**payload(), 'cleanup': 'ok', 'update': 'current'})
    operations.report_seat_status(second, {**payload('lab-02'), 'cleanup': 'ok', 'update': 'current'})
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET report_json=? WHERE seat_id=?', (damaged, 'lab-01'))
    report = operations.snapshot(force=True)
    seats = {row['seat_id']: row for row in report['seats']}
    assert seats['lab-01']['report_state'] == 'invalid'
    assert seats['lab-01']['cleanup'] == seats['lab-01']['ide_version'] == 'unknown'
    assert seats['lab-02']['report_state'] == 'valid' and seats['lab-02']['cleanup'] == 'ok'
    assert report['alerts'] == ['seat_reporting_attention']
    assert 'private-sentinel' not in json.dumps(report)
    assert 'private-sentinel' not in json.dumps(operations.diagnostics())
    operations.set_seat_policy('lab-01', 'next_start', actor='admin-id')
    assert operations.get_seat_policy(first, 'lab-01')['cleanup_mode'] == 'next_start'
    operations.seats.revoke('lab-01')
    assert operations.snapshot(force=True)['status'] == 'ok'


def test_status_report_invalidates_cached_snapshot_and_concurrent_policy_update(healthy_operations):
    from concurrent.futures import ThreadPoolExecutor
    operations = healthy_operations
    operations.cache_seconds = 300
    token = operations.seats.register('lab-01', '01')['report_token']
    assert operations.snapshot(force=True)['seats'][0]['presence'] == 'unreported'
    with ThreadPoolExecutor(max_workers=3) as pool:
        reporting = pool.submit(operations.report_seat_status, token,
                                {**payload(), 'platform': 'win32', 'cleanup_mode': 'on_exit', 'cleanup': 'ok', 'update': 'current'})
        policy = pool.submit(operations.set_seat_policy, 'lab-01', 'next_start', actor='admin-id')
        snapshot = pool.submit(operations.snapshot)
        assert reporting.result(timeout=5)['accepted']
        assert policy.result(timeout=5)['cleanup_mode'] == 'next_start'
        snapshot.result(timeout=5)
    report = operations.snapshot()
    assert report['status'] == 'attention' and report['alerts'] == ['seat_policy_pending']
    assert report['seats'][0]['presence'] == 'recent'
    assert report['seats'][0]['cleanup_mode'] == 'next_start'
    assert report['seats'][0]['reported_cleanup_mode'] == 'on_exit'
    assert report['seats'][0]['policy_state'] == 'pending_restart'


@pytest.mark.parametrize('platform,mode,expected', [
    ('win32', None, 'unknown'), ('win32', 'on_exit', 'matched'), ('win32', 'next_start', 'pending_restart'),
    ('darwin', None, 'not_applicable'), ('linux', None, 'not_applicable'), ('linux', 'on_exit', 'not_applicable'),
])
def test_reported_cleanup_policy_is_separate_from_server_setting_and_cleanup_result(healthy_operations, platform, mode, expected):
    operations = healthy_operations
    token = operations.seats.register('lab-01', '01')['report_token']
    assert operations.snapshot()['seats'][0]['policy_state'] == 'unknown'
    report = {**payload(), 'platform': platform, 'cleanup': 'failed', 'update': 'current'}
    if mode is not None:
        report['cleanup_mode'] = mode
    operations.report_seat_status(token, report)
    seat = operations.snapshot()['seats'][0]
    assert seat['cleanup_mode'] == 'on_exit' and seat['reported_cleanup_mode'] == mode
    assert seat['policy_state'] == expected
    assert SeatRegistry(operations.paths.root).list()[0]['policy_state'] == expected
    # Matching the selected policy cannot rewrite the independent failure result.
    assert seat['cleanup'] == 'failed'
    alerts = operations.snapshot()['alerts']
    assert 'seat_attention' in alerts
    assert ('seat_policy_pending' in alerts) == (expected == 'pending_restart')
    diagnostics = json.dumps(operations.diagnostics())
    assert 'reported_cleanup_mode' not in diagnostics and 'policy_state' not in diagnostics
    assert 'lab-01' not in diagnostics and token not in diagnostics
    operations.seats.revoke('lab-01')
    report = operations.snapshot(force=True)
    assert report['seats'][0]['policy_state'] == 'inactive' and report['alerts'] == []


@pytest.mark.parametrize('mode', [None, True, 1, '', [], {}, 'always', 'ON_EXIT', 'next-start'])
def test_reported_cleanup_policy_rejects_invalid_supplied_field_without_mutation(operations, mode):
    token = operations.seats.register('lab-01', '01')['report_token']
    with pytest.raises(PlatformAPIError) as invalid:
        operations.report_seat_status(token, {**payload(), 'platform': 'win32', 'cleanup_mode': mode})
    assert invalid.value.status == 400
    seat = operations.seats.list()[0]
    assert seat['report_state'] == 'unreported' and seat['reported_cleanup_mode'] is None
    assert seat['cleanup_mode'] == 'on_exit'


def test_policy_comparison_becomes_unknown_when_report_is_stale_or_corrupt(healthy_operations):
    operations = healthy_operations
    token = operations.seats.register('lab-01', '01')['report_token']
    latest = {**payload(), 'platform': 'win32', 'cleanup_mode': 'next_start', 'cleanup': 'ok', 'update': 'current'}
    operations.report_seat_status(token, latest)
    assert operations.snapshot()['seats'][0]['policy_state'] == 'pending_restart'
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET last_seen_at=?', ((datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat(),))
    report = operations.snapshot(force=True)
    assert report['seats'][0]['policy_state'] == 'unknown'
    assert report['seats'][0]['reported_cleanup_mode'] == 'next_start'  # Historical report only.
    assert report['alerts'] == ['seat_reporting_attention']
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET last_seen_at=?, report_json=?',
                   (datetime.now(timezone.utc).isoformat(), json.dumps({**latest, 'cleanup_mode': 'invalid'})))
    report = operations.snapshot(force=True)
    assert report['seats'][0]['report_state'] == 'invalid'
    assert report['seats'][0]['policy_state'] == 'unknown' and report['seats'][0]['reported_cleanup_mode'] is None
    assert report['alerts'] == ['seat_reporting_attention']


def test_policy_change_waits_for_new_device_report_and_updates_cached_comparison(healthy_operations):
    operations = healthy_operations
    operations.cache_seconds = 300
    token = operations.seats.register('lab-01', '01')['report_token']
    latest = {**payload(), 'platform': 'win32', 'cleanup_mode': 'on_exit', 'cleanup': 'ok', 'update': 'current'}
    operations.report_seat_status(token, latest)
    assert operations.snapshot()['seats'][0]['policy_state'] == 'matched'
    operations.set_seat_policy('lab-01', 'next_start', actor='admin-id')
    report = operations.snapshot()
    assert report['seats'][0]['policy_state'] == 'pending_restart' and 'seat_policy_pending' in report['alerts']
    assert report['seats'][0]['reported_cleanup_mode'] == 'on_exit'
    # A stale/replayed request must not pretend to acknowledge the changed setting.
    assert operations.report_seat_status(token, latest)['duplicate'] is True
    assert operations.snapshot()['seats'][0]['policy_state'] == 'pending_restart'
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET last_seen_at=?', ((datetime.now(timezone.utc) - timedelta(seconds=3)).isoformat(),))
    operations.report_seat_status(token, {**latest, 'report_id': str(uuid.uuid4()), 'cleanup_mode': 'next_start'})
    report = operations.snapshot()
    assert report['seats'][0]['policy_state'] == 'matched' and report['alerts'] == []
    assert operations.get_seat_policy(token, 'lab-01') == {'schema': 1, 'seat_id': 'lab-01', 'cleanup_mode': 'next_start'}


def test_separate_seat_credential_scope_replay_revocation_and_rate_limit(operations):
    issued = operations.seats.register('lab-01','실습실 1')
    issued2 = operations.seats.register('lab-02','실습실 2')
    report = payload()
    with pytest.raises(PlatformAPIError) as denial:
        operations.seats.report(issued2['report_token'], report)
    assert denial.value.status == 401
    assert not operations.seats.report(issued['report_token'], report)['duplicate']
    assert operations.seats.report(issued['report_token'], report)['duplicate']
    with pytest.raises(PlatformAPIError) as limited:
        operations.seats.report(issued['report_token'], payload())
    assert limited.value.status == 429
    assert operations.snapshot()['seats'][0]['presence'] == 'recent'
    operations.seats.revoke('lab-01')
    with pytest.raises(PlatformAPIError) as revoked:
        operations.seats.report(issued['report_token'], report)
    assert revoked.value.status == 401


@pytest.mark.parametrize('change', [{'source':'private-code'}, {'platform':'<script>'}, {'report_id':'bad'}, {'package_sha256':'secret'}, {'cleanup':'guaranteed'}])
def test_seat_reports_are_allowlisted_not_arbitrary_telemetry(operations, change):
    issued = operations.seats.register('lab-01','실습실 1')
    with pytest.raises(PlatformAPIError) as invalid:
        operations.seats.report(issued['report_token'], {**payload(), **change})
    assert invalid.value.status == 400


def test_stale_seat_is_not_assumed_disconnected_or_live(operations):
    issued = operations.seats.register('lab-01','실습실 1')
    operations.seats.report(issued['report_token'], payload())
    report = operations.seats.list(now=datetime.now(timezone.utc) + timedelta(minutes=4))
    assert report[0]['presence'] == 'stale'


def test_diagnostics_remove_seat_labels_ids_and_credentials(operations):
    issued = operations.seats.register('lab-01','private lab name')
    diagnostics = json.dumps(operations.diagnostics())
    assert 'private lab name' not in diagnostics and 'lab-01' not in diagnostics
    assert issued['report_token'] not in diagnostics
    assert str(operations.paths.root) not in diagnostics


def test_shared_grading_limit_is_live_without_reducing_worker_health(healthy_operations):
    from autograde.course_runtime import SharedCourseWorker

    ops = healthy_operations
    ops.cache_seconds = 300
    worker = SharedCourseWorker(PlatformStateStore(ops.paths.database), {}, worker_count=8)
    worker.pool_status = lambda: (True, 8, 8)
    ops.workers.append(worker)
    worker.grading_slots = None
    assert 'grading_slots' not in ops.snapshot()
    counters = dict(limit=4, in_use=4, waiting=3, extra='private-sentinel')
    ops.workers[0].grading_slots = worker.grading_slots = SimpleNamespace(snapshot=lambda: counters)
    full = ops.snapshot()
    assert full['grading_slots'] == dict(limit=4, in_use=4, waiting=3)
    assert full['workers'] == dict(registered=2, healthy=2)
    assert full['submission_pool'] == dict(live=8, configured=8)
    assert full['status'] == 'ok' and full['alerts'] == []
    assert 'private-sentinel' not in json.dumps(full)
    card = next(item for item in full['readiness']['checks'] if item['id'] == 'workers')
    assert card['state'] == 'ok' and '8 / 8개 가동' in card['summary']
    assert '동시 채점 상한 4건 · 사용 중 4건 · 실행 대기 3건' in card['details']
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=ops)
    page = request(web, 'GET', '/instructor/operations', {}, {})[1]
    assert '동시 채점 (사용 중 / 상한)</dt><dd>4 / 4</dd>' in page
    assert '동시 채점 실행 대기</dt><dd>3건</dd>' in page
    assert '교수자 과제 검증과 이 화면의 Python 점검' in page
    counters.update(in_use=1, waiting=0)
    refreshed = ops.diagnostics()
    assert refreshed['observed_at'] == full['observed_at']
    assert refreshed['grading_slots'] == dict(limit=4, in_use=1, waiting=0)
    assert full['grading_slots']['waiting'] == 3
    assert 'private-sentinel' not in json.dumps(refreshed)


@pytest.mark.parametrize('bad', [
    {'limit': 0}, {'in_use': 5}, {'in_use': True}, {'waiting': -1},
    {'waiting': 2**63}, {'waiting': 'private-sentinel'}, None,
])
def test_invalid_grading_slot_counters_do_not_affect_diagnostics(healthy_operations, bad):
    from autograde.course_runtime import SharedCourseWorker

    def snapshot():
        if bad is None:
            raise RuntimeError('private-sentinel')
        return {'limit': 4, 'in_use': 0, 'waiting': 0, **bad}

    worker = SharedCourseWorker(PlatformStateStore(healthy_operations.paths.database), {}, worker_count=8)
    worker.pool_status = lambda: (True, 8, 8)
    worker.grading_slots = SimpleNamespace(snapshot=snapshot)
    healthy_operations.workers.append(worker)
    report = healthy_operations.diagnostics()
    assert report['status'] == 'ok' and 'grading_slots' not in report
    assert 'private-sentinel' not in json.dumps(report)


def _listener_totals():
    return dict(active=4, limit=32, waiting=3, wait_limit=32, rejected=1, slow=7,
                completed=1083, timeouts=2)


@pytest.mark.parametrize('transport', ['builtin-pilot', 'uvicorn-asgi'])
def test_student_login_totals_are_from_the_web_only_and_refresh_outside_cache(healthy_operations, transport):
    service = healthy_operations
    service.cache_seconds = 300
    counts = dict(succeeded=1031, rejected=2, limited=3, auth_busy=4, service_busy=5, failed=6)
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=service)
    raw = dict(transport=transport, web=dict(_listener_totals(), student_login_requests=counts),
               api=dict(_listener_totals(), student_login_requests=dict(counts, failed=100)))
    service.http_overview = lambda: raw
    path = '/instructor/operations'
    report = service.diagnostics()
    assert report['http']['web']['student_login_requests'] == counts
    assert report['http']['api'] == _listener_totals()
    assert report['status'] == 'ok'
    page = request(web, 'GET', path, {}, {})[1]
    assert '<div data-ops-logins>' in page and 'POST /student/api/login' in page
    assert '로그인 성공 (200)</dt><dd>1,031건' in page
    assert 'Nginx에서 거절한 요청' in page and '인증 혼잡' in page and '데이터베이스 잠금' in page
    counts['auth_busy'] += 1
    refreshed = json.loads(request(web, 'GET', path + '/status', {}, {}).body)['overview']
    assert report['http']['web']['student_login_requests']['auth_busy'] == 4
    assert refreshed['student_login_requests'] == [
        ['로그인 성공 (200)', '1,031건'], ['요청 거부 (429 외 4xx)', '2건'], ['시도 제한 (429)', '3건'],
        ['인증 혼잡 (503)', '5건'], ['기타 서버 혼잡 (503)', '5건'], ['그 밖의 응답', '6건']]
    assert 'submission_requests' not in refreshed
    del raw['web']['student_login_requests']
    assert 'student_login_requests' not in json.dumps(service.diagnostics())
    assert '<div data-ops-logins hidden>' in request(web, 'GET', path, {}, {})[1]


@pytest.mark.parametrize('bad', [
    {'succeeded': True}, {'rejected': -1}, {'limited': 'private-sentinel'}, {'auth_busy': 0.5},
    {'service_busy': 2**63}, {'failed': None}, {'user': 'private-sentinel'}, None, [], 'missing',
])
def test_incomplete_or_unexpected_login_stats_do_not_hide_other_counters(healthy_operations, bad):
    counts = dict(succeeded=0, rejected=0, limited=0, auth_busy=0, service_busy=0, failed=0)
    if isinstance(bad, dict):
        counts.update(bad)
    elif bad == 'missing':
        del counts['rejected']
    else:
        counts = bad
    totals = dict(_listener_totals(), submission_requests=dict(waited=2, expired=1, full=0, busy=1))
    healthy_operations.http_overview = lambda: dict(
        transport='uvicorn-asgi', web=dict(totals, student_login_requests=counts), api=_listener_totals())
    report = healthy_operations.diagnostics()
    assert report['http']['web'] == totals and report['status'] == 'ok'
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=healthy_operations)
    status = request(web, 'GET', '/instructor/operations/status', {}, {}).body
    assert 'private-sentinel' not in status and 'student_login_requests' not in status
    assert 'submission_requests' in json.loads(status)['overview']


def test_listener_counters_read_outside_cache_and_limited_to_shareable_values(operations):
    operations.cache_seconds = 300
    baseline = operations.diagnostics()
    assert 'http' not in baseline
    counters = _listener_totals()
    raw = {'transport': 'builtin-pilot', 'web': counters,
           'api': {**counters, 'waiting': 0, 'wait_limit': 0, 'secret': 'private-sentinel'},
           'user': 'private-sentinel'}
    operations.http_overview = lambda: raw
    first = operations.snapshot()
    assert first['http'] == {'transport': 'builtin-pilot', 'web': _listener_totals(),
                             'api': {**_listener_totals(), 'waiting': 0, 'wait_limit': 0}}
    counters['rejected'] += 1
    assert first['http']['web']['rejected'] == 1
    refreshed = operations.diagnostics()
    assert first['observed_at'] == refreshed['observed_at']
    assert refreshed['http']['web']['rejected'] == 2
    assert 'private-sentinel' not in json.dumps(refreshed)
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=operations)
    page = request(web, 'GET', '/instructor/operations', {}, {})[1]
    assert '내장 파일럿 서버' in page and '대기 허용 안 함' in page
    assert 'data-ops-http aria-labelledby="operations-http">' in page
    assert 'private-sentinel' not in page
    operations.http_overview = None
    assert set(operations.diagnostics()) == set(baseline)
    # A live refresh can restore the panel. Retain only its hidden, empty
    # container until another valid pair of listener reports arrives.
    empty = request(web, 'GET', '/instructor/operations', {}, {})[1]
    assert 'data-ops-http aria-labelledby="operations-http" hidden>' in empty
    assert 'data-ops-group="listeners" hidden></dl>' in empty
    assert '내장 파일럿 서버' not in empty and '대기 허용 안 함' not in empty
    assert 'private-sentinel' not in empty


def test_web_submission_requests_update_independently_of_grades_and_hide_when_absent(healthy_operations):
    service = healthy_operations
    service.cache_seconds = 300
    counts = dict(waited=1082, expired=2, full=3, busy=7, user='private-sentinel')
    totals = {**_listener_totals(), 'submission_requests': counts}
    raw = dict(transport='uvicorn-asgi', web=totals, api=totals)
    service.http_overview = lambda: raw
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=service)
    path = '/instructor/operations'
    before = service.diagnostics()
    assert before['http']['web']['submission_requests'] == dict(waited=1082, expired=2, full=3, busy=7)
    assert before['http']['api'] == _listener_totals()
    assert before['status'] == 'ok' and 'private-sentinel' not in json.dumps(before)
    page = request(web, 'GET', path, {}, {})[1]
    assert '<div data-ops-submissions>' in page and '대기한 요청</dt><dd>1,082건' in page
    assert '접수번호만 조회' in page and 'Nginx' in page and 'private-sentinel' not in page

    def board():
        payload = request(web, 'GET', path + '/status', {}, {}).body
        assert 'private-sentinel' not in payload
        return json.loads(payload)['overview']

    counts.update(expired=5, busy=9)
    current = board()
    assert before['http']['web']['submission_requests']['expired'] == 2
    assert current['submission_requests'] == [
        ['대기한 요청', '1,082건'], ['그중 대기 시간 초과', '5건'],
        ['대기열이 가득 차 거절', '3건'], ['처리 중 503 응답', '9건']]
    for transport in ('builtin-pilot', 'uvicorn-asgi'):
        raw['transport'] = transport
        if transport == 'uvicorn-asgi':
            totals.pop('submission_requests')
        refreshed = board()
        assert 'submission_requests' not in refreshed
        assert refreshed['metrics'] == current['metrics'] and refreshed['listeners'] == current['listeners']
        assert '<div data-ops-submissions hidden>' in request(web, 'GET', path, {}, {})[1]


@pytest.mark.parametrize('bad', [
    {'waited': True}, {'expired': 5}, {'expired': -1}, {'busy': 2**63},
    {'full': 1.5}, {'busy': 'private-sentinel'}, None, [],
])
def test_invalid_submission_counts_leave_listener_totals_usable(healthy_operations, bad):
    totals = _listener_totals()
    counts = dict(waited=4, expired=0, full=0, busy=0)
    if isinstance(bad, dict):
        counts.update(bad)
    elif bad is None:
        del counts['full']
    else:
        counts = bad
    healthy_operations.http_overview = lambda: dict(
        transport='uvicorn-asgi', web={**totals, 'submission_requests': counts}, api=totals)
    report = healthy_operations.diagnostics()
    assert report['http'] == dict(transport='uvicorn-asgi', web=totals, api=totals)
    assert report['status'] == 'ok' and 'private-sentinel' not in json.dumps(report)


@pytest.mark.parametrize('bad', [
    {'active': True}, {'active': 33}, {'limit': 0}, {'waiting': 33}, {'completed': -1},
    {'slow': 2**63}, {'slow': 1.5}, {'timeouts': 'private-sentinel'}, {'rejected': None},
])
def test_invalid_http_statistics_cannot_damage_or_leak_into_operations(healthy_operations, bad):
    service = healthy_operations
    service.http_overview = lambda: {'transport': 'uvicorn-asgi', 'web': _listener_totals(),
                                     'api': {**_listener_totals(), **bad}}
    result = service.diagnostics()
    assert 'http' not in result and 'private-sentinel' not in json.dumps(result)
    assert result['status'] == 'ok' and result['grading']['queued'] == 0


def test_faulty_http_observer_is_optional_and_never_serializes_its_error(operations):
    def broken():
        raise RuntimeError('private-sentinel')
    for provider in (broken, lambda: {}, lambda: {'transport': 'private-sentinel',
                                                 'web': _listener_totals(), 'api': _listener_totals()}):
        operations.http_overview = provider
        assert 'http' not in operations.snapshot()
        assert 'private-sentinel' not in json.dumps(operations.diagnostics())


def test_admin_view_escapes_labels_and_limits_download_access(operations):
    operations.seats.register('lab-01','<script>alert(1)</script>')
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=operations)
    title, body = request(web,'GET','/instructor/operations',{}, {})
    assert '서버·실습실' in title and '&lt;script&gt;' in body and '<script>alert' not in body
    web.principal.role = 'instructor'
    with pytest.raises(PlatformAccessDenied):
        request(web,'GET','/instructor/operations/diagnostics.json',{}, {})


@pytest.mark.skipif(os.name != 'posix', reason='descriptor-relative checks require POSIX')
def test_empty_workspace_check_is_a_measured_zero_and_expires_only_on_explicit_recheck(operations, monkeypatch):
    clock = [100.0]
    from autograde import operations as module
    monkeypatch.setattr(module, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    assert operations.check_workspace_copies()
    empty = operations.snapshot()['workspace_check']
    assert empty['status'] == 'complete' and empty['folders'] == empty['logical_bytes'] == 0
    folder = operations.paths.workspaces / new_public_id('bretry')
    folder.mkdir(mode=0o700)
    (folder / 'private').write_bytes(b'a')
    clock[0] += module.WORKSPACE_CHECK_COOLDOWN - 1
    assert not operations.check_workspace_copies()
    clock[0] += 1
    assert operations.snapshot(force=True)['workspace_check'] == empty
    assert operations.check_workspace_copies()
    measured = operations.snapshot()['workspace_check']
    assert measured['status'] == 'complete' and measured['folders'] == measured['logical_bytes'] == 1


@pytest.mark.skipif(os.name != 'posix', reason='descriptor-relative checks require POSIX')
def test_workspace_check_only_counts_regular_files_in_published_service_owned_copies(operations, tmp_path, monkeypatch):
    from autograde import operations as module
    root = operations.paths.workspaces
    outside = tmp_path / 'private-file'
    outside.write_bytes(b'private-content')
    good = root / new_public_id('bsub')
    good.mkdir(mode=0o700)
    (good / 'source.py').write_bytes(b'valid')
    (good / 'file-link').symlink_to(outside)
    (good / 'directory-link').symlink_to(tmp_path, target_is_directory=True)
    os.link(outside, good / 'hard-link')
    os.mkfifo(good / 'pipe')
    (root / new_public_id('bretry')).symlink_to(tmp_path, target_is_directory=True)
    for name in ('wrong-device', 'wrong-owner', 'swapped-directory'):
        (good / name).mkdir(mode=0o700)
        (good / name / 'secret').write_bytes(b'not included')
    for name in ('bsub_short', 'bsub_' + 'a' * 25, '.staging-secret', new_public_id('teacher')):
        (root / name).mkdir()
        (root / name / 'secret').write_bytes(b'not included')
    opened = []
    real_open, real_stat = os.open, os.stat

    def inspect_open(name, flags, *args, **kwargs):
        if kwargs.get('dir_fd') is not None:
            opened.append(name)
            assert flags & os.O_NOFOLLOW and flags & os.O_DIRECTORY
            if name == 'swapped-directory':
                (good / name).rename(tmp_path / 'swapped')
                (good / name).symlink_to(tmp_path / 'swapped', target_is_directory=True)
        return real_open(name, flags, *args, **kwargs)

    def inspect_stat(name, *args, **kwargs):
        info = real_stat(name, *args, **kwargs)
        if name in ('wrong-owner', 'wrong-device'):
            return SimpleNamespace(st_dev=info.st_dev + (name == 'wrong-device'),
                                   st_uid=info.st_uid + (name == 'wrong-owner'))
        return info

    with monkeypatch.context() as patch:
        patch.setattr(module.os, 'open', inspect_open)
        patch.setattr(module.os, 'stat', inspect_stat)
        assert operations.check_workspace_copies()
    assert opened == ['workspaces', good.name, 'swapped-directory']
    check = operations.diagnostics()['workspace_check']
    assert check['status'] == 'partial' and check['folders'] == 1 and check['logical_bytes'] == 5
    assert outside.read_bytes() == b'private-content' and (good / 'hard-link').exists()
    assert (tmp_path / 'swapped' / 'secret').read_bytes() == b'not included'
    assert 'private' not in json.dumps(check) and str(tmp_path) not in json.dumps(check)


@pytest.mark.skipif(os.name != 'posix', reason='descriptor-relative checks require POSIX')
@pytest.mark.parametrize('limit', ['_WORKSPACE_ENTRIES', '_WORKSPACE_DEPTH', '_WORKSPACE_SECONDS'])
def test_workspace_check_limits_never_report_an_uninspected_tree_as_empty(operations, monkeypatch, limit):
    folder = operations.paths.workspaces / new_public_id('validation')
    folder.mkdir()
    (folder / 'private').write_bytes(b'not read')
    monkeypatch.setattr('autograde.operations.' + limit, 0)
    assert operations.check_workspace_copies()
    result = operations.snapshot()['workspace_check']
    assert result['status'] == 'partial' and result['checked_at']
    assert result['folders'] is None and result['logical_bytes'] is None
    web = SimpleNamespace(principal=SimpleNamespace(role='admin'), operations=operations)
    html = request(web, 'GET', '/instructor/operations', {}, {})[1].split('id="operations-workspaces"')[1].split('</section>')[0]
    assert '일부 확인' in html and '미확인' in html and '0개' not in html and '0 B' not in html


@pytest.mark.skipif(os.name != 'posix', reason='descriptor-relative checks require POSIX')
def test_workspace_check_refuses_an_externally_linked_workspace_root(operations, tmp_path):
    root = operations.paths.workspaces
    outside = tmp_path / 'private-space'
    outside.mkdir()
    (outside / new_public_id('bsub')).mkdir()
    root.rmdir()
    root.symlink_to(outside, target_is_directory=True)
    assert operations.check_workspace_copies()
    check = operations.diagnostics()['workspace_check']
    assert check['status'] == 'unavailable' and check['folders'] is None and check['logical_bytes'] is None
    assert 'private-space' not in json.dumps(operations.diagnostics())


def test_workspace_check_is_single_flight_bounded_and_never_started_by_a_read(operations, monkeypatch):
    started, finish = threading.Event(), threading.Event()
    calls = []

    def inspect(root):
        calls.append(root)
        started.set()
        finish.wait(3)
        raise OSError('private-workspace-sentinel')

    monkeypatch.setattr('autograde.operations._inspect_workspace_copies', inspect)
    operations.cache_seconds = 300
    assert operations.snapshot()['workspace_check']['status'] == 'not_checked'
    assert operations.diagnostics()['workspace_check']['status'] == 'not_checked' and not calls
    worker = threading.Thread(target=operations.check_workspace_copies)
    worker.start()
    try:
        assert started.wait(2)
        assert not operations.check_workspace_copies()
        assert operations.snapshot(force=True)['workspace_check']['status'] == 'running'
    finally:
        finish.set()
        worker.join(3)
    assert not worker.is_alive() and not operations.check_workspace_copies()
    assert calls == [operations.paths.root]
    result = operations.diagnostics()
    assert result['workspace_check']['status'] == 'unavailable'
    assert 'private-workspace-sentinel' not in json.dumps(result)
    result['workspace_check']['status'] = 'complete'
    assert operations.diagnostics()['workspace_check']['status'] == 'unavailable'
    shared = SimpleNamespace(principal=None, operations=operations)
    assert '/operations/workspace-check' not in request(shared, 'GET', '/instructor/operations', {}, {})[1]
    with pytest.raises(PlatformAccessDenied):
        request(shared, 'POST', '/instructor/operations/workspace-check', {'csrf': 'test'}, {})


def test_unknown_or_malformed_timestamp_is_not_healthy():
    assert age_seconds(None, datetime.now(timezone.utc)) is None
    assert age_seconds('wrong', datetime.now(timezone.utc)) is None
    assert age_seconds('2026-10-29T00:00:00', datetime.now(timezone.utc)) is None


def test_future_timestamp_beyond_small_clock_skew_is_not_fresh():
    now = datetime.now(timezone.utc)
    assert age_seconds((now + timedelta(seconds=3)).isoformat(), now) == 0
    for value in (123, [], {}, '9999-12-31T23:59:59Z', (now + timedelta(seconds=6)).isoformat()):
        assert age_seconds(value, now) is None


@pytest.mark.parametrize('timestamp', ['9999-12-31T23:59:59Z', 'invalid', 123])
def test_bad_receipt_timestamp_is_unknown_and_next_report_repairs_it(healthy_operations, timestamp):
    operations = healthy_operations
    token = operations.seats.register('lab-01', '01')['report_token']
    operations.report_seat_status(token, {**payload(), 'cleanup': 'ok', 'update': 'current'})
    with sqlite3.connect(operations.seats.path) as db:
        db.execute('UPDATE seats SET last_seen_at=?', (timestamp,))
    report = operations.snapshot(force=True)
    assert report['seats'][0]['presence'] == 'unreported'
    assert report['seats'][0]['last_seen_at'] is None
    assert report['alerts'] == ['seat_reporting_attention']
    assert operations.report_seat_status(token, {**payload(), 'cleanup': 'ok', 'update': 'current'})['accepted']
    assert operations.snapshot()['status'] == 'ok'


def test_future_backup_timestamp_cannot_mark_backup_verified(healthy_operations):
    operations = healthy_operations
    backup = operations.paths.root / '.operations' / 'backup-status.json'
    backup.write_text(json.dumps({'status': 'verified', 'last_success_at': '9999-12-31T23:59:59Z'}))
    report = operations.snapshot(force=True)
    assert report['backup']['status'] == 'unknown' and 'backup_attention' in report['alerts']


@pytest.mark.parametrize('timestamp', ['9999-12-31T23:59:59Z', '0001-01-01T00:00:00+23:59'])
def test_unrepresentable_local_timestamp_is_displayed_as_unknown(timestamp):
    assert _time(timestamp) == '미확인'


def test_registry_loss_keeps_diagnostic_screen_available_without_recreating_database(operations):
    registry = operations.seats.path
    registry.unlink()
    report = operations.snapshot()
    assert 'seat_registry_unavailable' in report['alerts']
    assert report['grading']['queued'] == 0
    assert not registry.exists()
    restarted = OperationsService(operations.paths)
    assert 'seat_registry_unavailable' in restarted.snapshot()['alerts']
    assert not registry.exists()


def test_failed_device_config_delivery_rolls_back_registration_and_rotation(operations):
    def failing(_):
        raise OSError('disk full')
    with pytest.raises(OSError):
        operations.seats.register('lab-01','01',deliver=failing)
    assert operations.seats.list() == []
    issued = operations.seats.register('lab-01','01')
    with pytest.raises(OSError):
        operations.seats.rotate('lab-01',deliver=failing)
    assert operations.seats.report(issued['report_token'],payload())['accepted']


def test_existing_registry_migration_keeps_credentials_reports_and_revocation(tmp_path):
    database = tmp_path / 'operations.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE seats (seat_id TEXT PRIMARY KEY, label TEXT NOT NULL, token_hash TEXT NOT NULL, '
                   'active INTEGER NOT NULL DEFAULT 1, registered_at TEXT NOT NULL, '
                   'last_seen_at TEXT, report_id TEXT, report_json TEXT)')
        for seat_id, active in [('legacy-seat', 1), ('revoked-seat', 0)]:
            db.execute('INSERT INTO seats VALUES(?,?,?,?,?,?,?,?)',
                       (seat_id, 'Legacy', hashlib.sha256(b'old-token').hexdigest(), active,
                        '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', 'old-report', json.dumps(payload(seat_id))))
    registry = SeatRegistry(tmp_path)
    assert registry.policy('old-token', 'legacy-seat') == {'schema': 1, 'seat_id': 'legacy-seat', 'cleanup_mode': 'on_exit'}
    assert all(seat['cleanup_mode'] == 'on_exit' and seat['ide_version'] == '0.5.20' for seat in registry.list())
    with pytest.raises(PlatformAPIError) as denied:
        registry.policy('old-token', 'revoked-seat')
    assert denied.value.status == 401
    registry.set_policy('legacy-seat', 'next_start')
    assert SeatRegistry(tmp_path).policy('old-token', 'legacy-seat')['cleanup_mode'] == 'next_start'


def test_old_database_default_does_not_override_new_seats_or_existing_policy(tmp_path):
    database = tmp_path / 'operations.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE seats (seat_id TEXT PRIMARY KEY, label TEXT NOT NULL, token_hash TEXT NOT NULL, '
                   'active INTEGER NOT NULL DEFAULT 1, registered_at TEXT NOT NULL, '
                   'last_seen_at TEXT, report_id TEXT, report_json TEXT, '
                   "cleanup_mode TEXT NOT NULL DEFAULT 'next_start' CHECK(cleanup_mode IN ('next_start','on_exit')))")
        for seat_id, mode in [('existing-next', 'next_start'), ('existing-exit', 'on_exit')]:
            db.execute('INSERT INTO seats(seat_id,label,token_hash,registered_at,cleanup_mode) VALUES(?,?,?,?,?)',
                       (seat_id, seat_id, hashlib.sha256(b'old-token').hexdigest(), '2026-01-01T00:00:00Z', mode))
    registry = SeatRegistry(tmp_path)
    new_seat = registry.register('new-seat', 'New')
    restarted = SeatRegistry(tmp_path)
    assert restarted.policy('old-token', 'existing-next')['cleanup_mode'] == 'next_start'
    assert restarted.policy('old-token', 'existing-exit')['cleanup_mode'] == 'on_exit'
    assert restarted.policy(new_seat['report_token'], 'new-seat')['cleanup_mode'] == 'on_exit'
    with sqlite3.connect(database) as db:
        # Opening the registry or provisioning another seat never changes an
        # administrator's existing choice or fabricates a policy-change audit.
        assert db.execute('SELECT COUNT(*) FROM seat_policy_audit').fetchone()[0] == 0


def test_policy_is_scoped_to_active_seat_and_survives_rotation(operations):
    first = operations.seats.register('lab-01', '01')
    second = operations.seats.register('lab-02', '02')
    for token, seat_id in [(None, 'lab-01'), ('', 'lab-01'), ('student-token', 'lab-01'),
                           (second['report_token'], 'lab-01'), (first['report_token'], 'missing-seat')]:
        with pytest.raises(PlatformAPIError) as denied:
            operations.seats.policy(token, seat_id)
        assert denied.value.status == 401
    operations.seats.set_policy('lab-01', 'next_start')
    rotated = operations.seats.rotate('lab-01')
    with pytest.raises(PlatformAPIError):
        operations.seats.policy(first['report_token'], 'lab-01')
    assert operations.seats.policy(rotated['report_token'], 'lab-01')['cleanup_mode'] == 'next_start'
    operations.seats.revoke('lab-01')
    with pytest.raises(PlatformAPIError) as denied:
        operations.seats.policy(rotated['report_token'], 'lab-01')
    assert denied.value.status == 401


@pytest.mark.parametrize('mode', [None, 1, [], {}, '', 'next-start', 'always', 'ON_EXIT'])
def test_policy_rejects_invalid_values_without_mutation(operations, mode):
    issued = operations.seats.register('lab-01', '01')
    with pytest.raises(PlatformAPIError) as error:
        operations.seats.set_policy('lab-01', mode)
    assert error.value.status == 400
    assert operations.seats.policy(issued['report_token'], 'lab-01')['cleanup_mode'] == 'on_exit'
    with sqlite3.connect(operations.seats.path) as db:
        assert db.execute('SELECT COUNT(*) FROM seat_policy_audit').fetchone()[0] == 0


def test_policy_change_and_audit_are_atomic_and_invalidate_screen_cache(operations):
    operations.seats.register('lab-01', '01')
    operations.cache_seconds = 300
    assert operations.snapshot()['seats'][0]['cleanup_mode'] == 'on_exit'
    operations.set_seat_policy('lab-01', 'next_start', actor='admin-id')
    assert operations.snapshot()['seats'][0]['cleanup_mode'] == 'next_start'
    with sqlite3.connect(operations.seats.path) as db:
        assert db.execute('SELECT seat_id,actor,previous_mode,cleanup_mode FROM seat_policy_audit').fetchall() == [
            ('lab-01', 'admin-id', 'on_exit', 'next_start')]
        db.execute("CREATE TRIGGER reject_policy_audit BEFORE INSERT ON seat_policy_audit "
                   "BEGIN SELECT RAISE(ABORT, 'synthetic audit failure'); END")
    with pytest.raises(PlatformAPIError) as error:
        operations.set_seat_policy('lab-01', 'on_exit', actor='admin-id')
    assert error.value.status == 503
    assert operations.seats.list()[0]['cleanup_mode'] == 'next_start'
    with pytest.raises(PlatformAPIError) as error:
        operations.set_seat_policy('missing-seat', 'next_start', actor='admin-id')
    assert error.value.status == 404
