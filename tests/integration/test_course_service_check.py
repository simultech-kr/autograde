"""A course shows bounded signals. Operator diagnostics and actions stay privileged."""
from types import SimpleNamespace

import pytest

from autograde.instructor_course_start import course_service_check as render
from autograde.instructor_sessions import COOKIE
from autograde.operations_portal import CHECKS
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_bundle_worker import BundleSubmissionWorker
from test_course_portal import request
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import BASE, WEB, setup
from test_operations_browser import operations_http
from test_operations_readiness_http import (
    PRIVATE_API, PRIVATE_ERROR, PRIVATE_WEB, START, STATUS, await_complete, form_fields, readiness_http,
)


def section(server, session):
    status, headers, page = request(server, BASE, cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    marker = 'data-testid="course-service-check"'
    html = page.decode()
    assert html.count(marker) == 1
    body = html.partition(marker)[2].partition('</aside>')[0]
    for sensitive in ('private-seat-', 'healthy', 'classroom-readiness-v1', 'http://', 'https://',
                      PRIVATE_ERROR, PRIVATE_WEB, PRIVATE_API, 'nginx', 'csrf'):
        assert sensitive not in body
    return body


def faculty(identities, username):
    token, _ = identities.browser.login(username, PASSWORD)
    return f'{COOKIE}={token}'


def test_course_status_does_not_grant_operations_or_serve_revoked_teacher(readiness_http, monkeypatch):
    server, web, identities, admin, _, probe = readiness_http
    teacher = faculty(identities, 'teacher')
    reader = faculty(identities, 'reader')
    assert '점검 전' in section(server, admin)
    assert '/instructor/operations#classroom-readiness' in section(server, admin)
    for who in (teacher, reader):
        body = section(server, who)
        assert '기관 관리자' in body and '/instructor/operations' not in body
        assert request(server, STATUS, cookie=who)[0] == 403
    assert not probe.calls
    fields = form_fields(server, admin)
    probe.failure = True
    assert request(server, START, method='POST', cookie=admin, origin=WEB, data=fields)[0] == 303
    assert probe.entered.wait(2)
    assert '점검 중' in section(server, teacher)
    probe.release.set()
    await_complete(server, admin)
    before = len(probe.calls)
    monkeypatch.setattr(web.operations, 'snapshot', lambda: pytest.fail('must not read operations database'))
    for who in (admin, teacher, reader):
        body = section(server, who)
        assert '확인 필요' in body and '외부 접속' in body and 'KST 기준' in body
    identities.set_grant('teacher', 'come2201', allowed=False)
    status, _, body = request(server, BASE, cookie=teacher)
    assert status in (302, 303, 403, 404) and b'course-service-check' not in body
    assert len(probe.calls) == before


def test_only_complete_recent_check_with_live_submission_workers_passes(operations_http):
    server, web, identities, admin, _ = operations_http
    teacher = faculty(identities, 'teacher')
    clock = [1000]
    portal_calls = []
    pool = object.__new__(BundleSubmissionWorker)
    pool.pool_status = lambda: (True, 4, 4)
    web.operations.workers = [pool]

    def portal(*_):
        portal_calls.append(True)
        return dict.fromkeys(CHECKS, 'ok')

    service = web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, portal_probe=portal,
        clock=lambda: clock[0], probe=lambda *a, **kw: dict(state='ok', code='ok', http_status=200))
    assert service.start()
    await_complete(server, admin)
    assert '점검 통과' in section(server, teacher)
    pool.pool_status = lambda: (False, 0, 4)
    assert '확인 필요' in section(server, teacher)
    pool.pool_status = lambda: (True, 4, 4)
    clock[0] += 299
    assert '점검 통과' in section(server, teacher)
    clock[0] += 1
    body = section(server, teacher)
    assert '다시 점검 필요' in body and '점검 통과' not in body
    assert portal_calls == [True]


@pytest.mark.parametrize('probe_ok, pool_ok, problem', [
    (False, True, '포털 화면'), (True, False, '채점 작업자')
])
def test_missing_checks_remain_inconclusive(operations_http, probe_ok, pool_ok, problem):
    server, web, identities, admin, _ = operations_http
    if pool_ok:
        pool = object.__new__(BundleSubmissionWorker)
        pool.pool_status = lambda: (True, 1, 1)
        web.operations.workers = [pool]
    service = web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB,
        portal_probe=(lambda *_: dict.fromkeys(CHECKS, 'ok')) if probe_ok else None,
        probe=lambda *a, **kw: dict(state='ok', code='ok', http_status=200))
    assert service.start()
    await_complete(server, admin)
    body = section(server, faculty(identities, 'teacher'))
    assert '점검 통과' not in body and '확인 필요' in body and problem in body


@pytest.mark.parametrize('signal', [
    ('attention', '2026-10-15T12:30:00Z', ('<private>',)),
    ('<private>', None, ()), ('observed', '<private>', ()),
    ('observed', '2026-10-15T12:30:00Z', ('external',)), None,
])
def test_unexpected_input_never_reaches_course_html(signal):
    web = SimpleNamespace(operations=SimpleNamespace(course_signal=lambda: signal), principal=None)
    for status in ('preparation', 'archived'):
        assert render(web, {'status': status}) == ''
    body = render(web, {'status': 'active'})
    assert '확인 불가' in body and 'private' not in body
    web.operations = None
    assert not render(web, {'status': 'active'})
