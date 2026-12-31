"""Operator chronology is a separate, bounded view of actual completed checks."""
from datetime import datetime, timezone, timedelta
import json
from types import SimpleNamespace

import pytest

from autograde import operations_history as history, operations_readiness as room
from autograde.operations_portal import CHECKS


NOW = datetime(2026, 4, 15, 12, 34, 56, tzinfo=timezone.utc)
SECRET = 'sensitive-field-not-for-export'
OK = dict(code='ok', summary=SECRET, action=SECRET, elapsed_ms=1)


def entry(*checks, requested=False):
    return history.completed(checks, finished=NOW, elapsed=2, with_python=requested,
                             durations={'local': 5, SECRET: 5, 'external': True, 'portal': SECRET})


def test_only_known_metadata_is_retained_and_events_are_bounded(capsys):
    codes = [key + '.tls_name_mismatch' for key in
             ('public_next', 'public_web', 'public_api', 'ide_api', 'submission_initial', 'submission_guard')]
    row = entry(
        dict(id='next', state='error', reasons=['timeout', 'timeout', SECRET, 'javascript.timeout'], body=SECRET),
        dict(id='external', state='error', reasons=codes + ['certificate_expiring']),
        dict(id='workers', state=SECRET, reasons=['python_passed']),
        dict(id='backup', state='ok', reasons=['failed'], details=[SECRET]),
        dict(id='portal', state='error', reasons=[name + '.not_checked' for name in CHECKS]),
        dict(id='exports', state='error', reasons=['export_cache_path']),
        dict(id='validation', state='ok', reasons=['python_passed'], action=SECRET),
        dict(id=SECRET, state='error', reasons=['timeout']))
    history.log_result(row)
    line = capsys.readouterr().err
    data = json.loads(line)
    assert len(line) < 2048 and line.count('\n') == 1
    assert data['stage_ms'] == {'local': 5} and data['elapsed_ms'] == 2000
    assert data['checks']['next'] == dict(state='error', reasons=['timeout'])
    assert data['checks']['workers'] == dict(state='unknown', reasons=[])
    assert data['checks']['backup']['reasons'] == []
    assert data['checks']['external']['reasons'] == codes + ['certificate_expiring']
    assert SECRET not in repr(row) + line + history.text([row]) + history.render([row], False)
    assert '21:34:56 KST' in history.text([row])
    assert '2026-04-15T12:34:56Z' in line
    assert entry(dict(id='next', state='ok'), dict(id='next', state='error')).checks[0].state == 'unknown'


@pytest.mark.parametrize('after,previous,mode,expected', [
    ('python_passed', 'python_score_mismatch', True, '정상으로 변경'),
    ('image_only', 'python_busy', False, '점검 범위 변경'),
    ('worker_unavailable', 'worker_unavailable', False, '점검 범위 변경'),
    ('python_busy', 'python_passed', True, '새로 확인 필요'),
    ('python_busy', 'python_check_failed', True, '결과 변경'),
    ('python_busy', 'python_busy', True, None),
])
def test_different_scope_does_not_mean_healthy(after, previous, mode, expected):
    def sample(code, requested):
        state = 'ok' if code in {'image_only', 'python_passed'} else 'warning' if code == 'python_busy' else 'error'
        return entry(dict(id='validation', state=state, reasons=[code]), requested=requested)
    notes = list(history.changes(sample(after, mode), sample(previous, True)))
    assert notes == (['과제 검증 · ' + expected] if expected else [])


@pytest.fixture
def exercise(monkeypatch):
    elapsed = 0
    jobs = []

    def run(label, fail=None, local_fail=False):
        nonlocal elapsed

        def step(result, stage, duration):
            nonlocal elapsed
            elapsed += duration
            if stage == fail:
                raise RuntimeError(SECRET)
            return result

        def task(*, target, **_kw):
            return SimpleNamespace(start=lambda: jobs.append(target))

        def local():
            step(None, 'local', .019)
            if local_fail:
                raise OSError(SECRET)
            return dict(workers=dict(registered=2, healthy=2), backup={}, alerts=[])

        monkeypatch.setattr(room, 'check_grading_engine', lambda _: step(OK, 'engine', .021))
        monkeypatch.setattr(room, 'check_instructor_image', lambda *_: step(OK, 'image', .034))
        monkeypatch.setattr(room, 'exercise_python', lambda *_: step(OK, 'python', 7.893))
        service = room.ClassroomReadiness(
            public_api_url='https://example.invalid', public_web_url='https://example.invalid',
            probe=lambda *a, **kw: step(dict(state='ok', code='ok', http_status=200), 'probe', .01),
            portal_probe=lambda *a: step(dict.fromkeys(CHECKS, 'ok'), 'portal', 1.235),
            clock=lambda: elapsed, now=lambda: NOW + timedelta(seconds=elapsed), grading_runtime='docker')
        worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=SECRET, python_enabled=True)
        service.register_validation_worker(worker, runner_image=SECRET)
        monkeypatch.setattr(room, 'threading', SimpleNamespace(Thread=task, Lock=room.threading.Lock))
        assert service.start(with_python=label, read_local=local)
        assert not service.start(read_local=local) and service.recent_checks() == ((), True)
        jobs.pop()()
        assert not jobs and not service.recent_checks()[1]
        return service
    return run


@pytest.mark.parametrize('fail,reason,stage,engine', [
    ('engine', 'engine_unavailable', 'engine', 'error'),
    ('image', 'runner_image_inspect_failed', 'image', 'ok'),
    ('python', 'python_check_failed', 'python', 'ok'),
    (None, 'python_passed', 'python', 'ok'),
])
def test_time_and_exception_are_attributed_to_the_actual_phase(exercise, capsys, fail, reason, stage, engine):
    service = exercise(True, fail)
    row, = service.recent_checks()[0]
    raw = capsys.readouterr().err
    log = json.loads(raw)
    assert log['python_requested'] is True
    assert log['checks']['validation']['reasons'] == [reason]
    assert log['checks']['workers']['state'] == engine
    assert log['checked_at'] == row.checked_at and SECRET not in raw
    times = dict(next=10, external=60, portal=1235, engine=21, local=19)
    if stage != 'engine':
        times['image'] = 34
    if stage == 'python':
        times['python'] = 7893
    assert dict(row.timings) == log['stage_ms'] == times
    assert log['elapsed_ms'] == sum(times.values())


def test_lost_local_observation_preserves_independent_results(exercise, capsys):
    row, = exercise(False, 'engine', True).recent_checks()[0]
    raw = capsys.readouterr().err
    assert SECRET not in raw
    items = json.loads(raw)['checks']
    assert items['workers']['reasons'] == ['observation_failed', 'engine.unavailable']
    assert items['backup'] == dict(state='unknown', reasons=['observation_failed'])
    assert items['portal']['state'] == items['next']['state'] == 'ok'
    assert 'python' not in dict(row.timings)


def test_logged_failure_does_not_strand_the_check(exercise, monkeypatch, capsys):
    def broken(*args, **kwargs):
        raise RuntimeError(SECRET)
    monkeypatch.setattr(history, 'log_result', broken)
    service = exercise(False)
    assert len(service.recent_checks()[0]) == 1 and service.snapshot({})['checking'] is False
    monkeypatch.setattr(history, 'completed', broken)
    service = exercise(False)
    assert service.recent_checks() == ((), False)
    raw = capsys.readouterr().err
    assert SECRET not in raw and json.loads(raw)['event'] == 'readiness_history_unavailable'


def test_real_delayed_asset_on_https_preserves_login_and_recovery(tmp_path, monkeypatch, capsys):
    """Delay only the last route of a real local TLS probe, then repair it."""
    import threading
    import time

    from autograde.operations_portal import inspect_portal
    from site55_loopback import _listener, _populate, STUDENT
    from test_public_tls_probe import _tls_server

    tls, _ = _tls_server(tmp_path, monkeypatch, ends=25)
    entered, release, exit_handler = threading.Event(), threading.Event(), threading.Event()

    class SlowScript(str):
        def encode(self):
            entered.set()
            release.wait(4)
            exit_handler.set()
            return super().encode()

    with _listener(tls) as (portal, pages, seen):
        _populate(pages, {}, portal)
        status, kind, source, headers = pages[STUDENT]
        pages[STUDENT] = status, kind, SlowScript(source), headers
        now = 0
        room_check = room.ClassroomReadiness(
            public_api_url=portal, public_web_url=portal, clock=lambda: now,
            probe=lambda *a, **k: dict(code='ok', state='ok', http_status=200),
            portal_probe=lambda *a: inspect_portal(*a, timeout=1.5))

        def run():
            assert room_check.start(read_local=lambda: dict(workers=dict(registered=1, healthy=1), backup={}))
            limit = time.monotonic() + 4
            while room_check.recent_checks()[1] and time.monotonic() < limit:
                time.sleep(.01)
            entries, checking = room_check.recent_checks()
            assert not checking
            return entries[0]

        try:
            first = run()
            assert entered.is_set() and not exit_handler.is_set()
            portal_card = next(c for c in first.checks if c.key == 'portal')
            assert portal_card == history.Check('portal', 'error', ('javascript.timeout',))
            result = room_check.snapshot(dict(workers={}))
            details = next(c['details'] for c in result['checks'] if c['id'] == 'portal')
            assert len(details) == 6 and sum(d.endswith(' · 정상') for d in details) == 5
        finally:
            release.set()
            assert exit_handler.wait(2)
        pages[STUDENT] = status, kind, source, headers
        now += 31
        latest = run()
        assert list(history.changes(latest, first)) == ['포털 · 정상으로 변경']
        assert room_check.recent_checks()[0] == (latest, first)
        assert [path for path, _ in seen].count(STUDENT) == 2
        assert all(not fields.get('Cookie') and not fields.get('Authorization') for _, fields in seen)
