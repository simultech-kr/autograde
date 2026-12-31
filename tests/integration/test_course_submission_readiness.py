"""Course status projects submission health from the admin's existing observation."""
import time
from types import SimpleNamespace

import pytest

from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_bundle_worker import BundleSubmissionWorker
from test_course_portal import request
from test_course_service_check import faculty, section
from test_instructor_browser_auth import browser_http
from test_instructor_web import WEB, setup
from test_operations_browser import operations_http
from test_operations_readiness_http import (
    PRIVATE_API, PRIVATE_ERROR, PRIVATE_WEB, START, STATUS, await_complete, form_fields, read_status,
)


@pytest.fixture
def lesson(operations_http, monkeypatch):
    server, web, identities, admin, secret = operations_http
    ops = web.operations
    pool = object.__new__(BundleSubmissionWorker)
    pool.pool_status = lambda: (True, 4, 4)
    ops.workers = [pool]
    probes = []

    def probe(url, *_args, **_kwargs):
        probes.append(url)
        return dict(state='ok', code='ok', http_status=200)

    ops.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB,
        portal_probe=lambda *_: dict.fromkeys(CHECKS, 'ok'), probe=probe)
    baseline = ops._read
    observed = {}

    def measured():
        report = baseline()
        # Keep a failed seat, an unavailable backup and past failures. None
        # of them should contradict a healthy current submission path.
        report['alerts'] = ['seat_attention', 'backup_attention', 'grading_failures']
        report['storage'] = dict(free_bytes=2**31, total_bytes=2**33)
        report['database'] = 'readable'
        report['grading'].update(queued=0, running=0, oldest_wait_seconds=None, oldest_running_seconds=None,
                                 wait_time_unavailable=0, running_time_unavailable=0, failed_24h=987654)
        report['private_path'] = '/private/' + PRIVATE_ERROR
        if 'grading' in observed:
            report['grading'].update(observed['grading'])
        report.update({k: v for k, v in observed.items() if k != 'grading'})
        return report

    monkeypatch.setattr(ops, '_read', measured)
    return SimpleNamespace(server=server, admin=admin, ops=ops, pool=pool, probes=probes, observed=observed,
                           secret=secret, users=[faculty(identities, role) for role in ('teacher', 'reader')])


def _workers(readiness):
    return next(card for card in readiness['checks'] if card['id'] == 'workers')


def _check_course(lesson, monkeypatch, issue=None, label=None):
    calls = list(lesson.probes)
    with monkeypatch.context() as guard:
        def unexpected(*args, **kwargs):
            pytest.fail('course access must not refresh operator data')

        guard.setattr(lesson.ops, 'snapshot', unexpected)
        guard.setattr(lesson.ops, '_read', unexpected)
        signal = lesson.ops.course_signal()
        assert 0 < signal.fresh_for_ms <= 300_000
        assert (signal.state, signal.issues) == (('attention', (issue,)) if issue else ('observed', ()))
        for session in lesson.users:
            html = section(lesson.server, session)
            for item in (lesson.secret, str(lesson.ops.paths.root), '987654', '715832', 'GiB',
                         'private seat label', '4 / 4', '/instructor/operations'):
                assert item not in html
            if issue:
                assert label in html and '확인 필요' in html and '기관 관리자' in html and '점검 통과' not in html
            else:
                assert '점검 통과' in html
    assert lesson.probes == calls


@pytest.mark.parametrize('report,issue,label,level', [
    (dict(database='unavailable', alerts=['database_unavailable']), 'records', '제출 기록', 'error'),
    (dict(storage=dict(free_bytes=2**30-1, total_bytes=2**32)), 'storage', '저장 공간', 'error'),
    (dict(storage=dict(free_bytes=2**30, total_bytes=10*2**30+1)), 'storage', '저장 공간', 'error'),
    (dict(storage=None), 'storage', '저장 공간', 'warning'),
    (dict(grading=dict(queued=715832, oldest_wait_seconds=301)), 'delay', '채점 지연', 'warning'),
    (dict(grading=dict(running=715832, oldest_running_seconds=301)), 'delay', '채점 지연', 'warning'),
    (dict(grading=dict(queued=2, oldest_wait_seconds=12, wait_time_unavailable=1)), 'timing', '채점 시간', 'warning'),
    (dict(grading=dict(running=1, running_time_unavailable=1)), 'timing', '채점 시간', 'warning'),
])
def test_admin_observation_and_recovery_reach_both_course_roles(lesson, monkeypatch, report, issue, label, level):
    data = form_fields(lesson.server, lesson.admin)
    lesson.observed.update(report)
    assert request(lesson.server, START, method='POST', cookie=lesson.admin, origin=WEB, data=data)[0] == 303
    card = _workers(await_complete(lesson.server, lesson.admin))
    assert card['state'] == level
    _check_course(lesson, monkeypatch, issue, label)
    # Returning to exactly the allowed limits is benign. No second network check.
    lesson.observed.clear()
    lesson.observed.update(storage=dict(free_bytes=2**30, total_bytes=10*2**30),
                           grading=dict(queued=1, running=1, oldest_wait_seconds=300, oldest_running_seconds=300))
    calls = list(lesson.probes)
    assert _workers(lesson.ops.snapshot(force=True)['readiness'])['state'] == 'ok'
    _check_course(lesson, monkeypatch)
    lesson.pool.pool_status = lambda: (False, 0, 4)
    _check_course(lesson, monkeypatch, 'workers', '채점 작업자')
    assert lesson.probes == calls


def test_network_only_check_cannot_pass_until_operator_observes_submission_health(lesson, monkeypatch):
    assert lesson.ops.readiness.start()
    deadline = time.monotonic() + 2
    while lesson.ops.readiness.snapshot({})['checking']:
        assert time.monotonic() < deadline
        time.sleep(.01)
    for user in lesson.users:
        assert request(lesson.server, STATUS, cookie=user)[0] == 403
    _check_course(lesson, monkeypatch, 'submission_unknown', '제출 상태 미확인')
    assert _workers(read_status(lesson.server, lesson.admin))['state'] == 'ok'
    _check_course(lesson, monkeypatch)
