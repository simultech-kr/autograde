"""Readiness checks through real HTTP, personal sessions and bounded test probes."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from autograde.instructor_sessions import COOKIE, MAX_AGE
from autograde.operations_readiness import ClassroomReadiness
from autograde.platform_grader import ProcessResult
from test_course_portal import csrf, request
from test_instructor_browser_auth import PASSWORD, browser_http
from test_instructor_web import WEB, setup
from test_operations_browser import operations_http


PAGE = '/instructor/operations'
START = PAGE + '/readiness'
STATUS = START + '/status'
DIAGNOSTICS = PAGE + '/diagnostics.json'
PRIVATE_WEB = 'https://private-web.invalid:20010'
PRIVATE_API = 'https://private-api.invalid:20000'
PRIVATE_ERROR = 'synthetic-response-cookie-and-private-path'


class HeldProbe:
    """Hold the first probe so another HTTP request can observe single flight."""

    def __init__(self):
        self.calls = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.failure = False

    def __call__(self, url, expected, *, timeout):
        self.calls.append((url, expected, timeout))
        self.entered.set()
        if not self.release.wait(5):
            raise TimeoutError('test probe was not released')
        if self.failure:
            raise RuntimeError(PRIVATE_ERROR + ' ' + url)
        return {'state': 'ok', 'code': 'ok', 'http_status': 200,
                'body': PRIVATE_ERROR, 'url': url}


@pytest.fixture
def readiness_http(operations_http):
    server, web, identities, session, secret = operations_http
    probe = HeldProbe()
    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=probe)
    yield server, web, identities, session, secret, probe
    probe.release.set()
    deadline = time.monotonic() + 2
    while web.operations.readiness.snapshot({})['checking'] and time.monotonic() < deadline:
        time.sleep(.01)
    assert not web.operations.readiness.snapshot({})['checking']


def read_status(server, session):
    status, headers, body = request(server, STATUS, cookie=session)
    assert status == 200, body
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Type'].startswith('application/json')
    assert 'Set-Cookie' not in headers and 'Location' not in headers
    return json.loads(body)


def form_fields(server, session):
    status, _, page = request(server, PAGE, cookie=session)
    assert status == 200
    assert b'data-readiness-panel' in page
    assert b'data-readiness-fresh-for=' in page
    return {'csrf': csrf(page)}


def await_complete(server, session):
    deadline = time.monotonic() + 2
    while True:
        result = read_status(server, session)
        if not result['checking']:
            return result
        assert time.monotonic() < deadline, 'background readiness check did not finish'
        time.sleep(.01)


@pytest.mark.parametrize('issue, expected, text', [
    ('expiring', 'warning', '14일 이내'), ('tls_expired', 'error', '만료되었습니다'),
    ('tls_name_mismatch', 'error', '인증서 이름 불일치'), ('tls_not_yet_valid', 'error', '유효기간 시작 전'),
])
def test_tls_problems_reach_polling_and_html_without_certificate_identifiers(readiness_http, issue, expected, text):
    server, web, _, session, _, _ = readiness_http
    def probe(url, kind, **kwargs):
        if url.startswith('http:'):
            return dict(state='ok', code='ok', http_status=200)
        if issue == 'expiring':
            return dict(state='ok', code='ok', http_status=200, tls_not_after=int(time.time()) + 3600,
                        subject=PRIVATE_ERROR)
        return dict(state='error', code=issue, reason=PRIVATE_ERROR, url=url)
    web.operations.readiness = ClassroomReadiness(public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=probe)
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    report = await_complete(server, session)
    card, = [item for item in report['checks'] if item['id'] == 'external']
    assert card['state'] == expected and text in json.dumps(card, ensure_ascii=False)
    assert not any('proxy_pass' in step or 'IDE API 포트' in step for step in card['actions'])
    status, _, markup = request(server, PAGE, cookie=session)
    assert status == 200 and text.encode() in markup
    for private in (PRIVATE_ERROR, PRIVATE_WEB, PRIVATE_API):
        assert private not in json.dumps(report) and private.encode() not in markup


@pytest.mark.parametrize('size', [4, 8])
def test_submission_worker_capacity_is_distinct_from_registered_services(readiness_http, size):
    from autograde.course_runtime import SharedCourseWorker
    from autograde.platform_state import PlatformStateStore

    server, web, _, session, _, probe = readiness_http
    ops = web.operations
    ops.cache_seconds = 600
    assert 'submission_pool' not in ops.snapshot(force=True)
    validation = ops.workers[0]
    pool = SharedCourseWorker(PlatformStateStore(ops.paths.database), {}, worker_count=size)
    ops.workers.append(pool)

    def workers():
        return next(item for item in read_status(server, session)['checks'] if item['id'] == 'workers')

    assert workers()['state'] == 'error'
    assert ops.snapshot()['submission_pool'] == {'live': 0, 'configured': size}
    pool.start()
    try:
        status, _, page = request(server, PAGE, cookie=session)
        assert status == 200
        assert f'제출물 채점 작업자 (가동 / 설정)</dt><dd>{size} / {size}</dd>' in page.decode()
        assert '정상 서비스 (정상 / 등록)</dt><dd>2 / 2</dd>' in page.decode()
        assert workers()['state'] == 'ok'
        assert f'{size} / {size}개 가동' in workers()['summary']
        reply, _, data = request(server, DIAGNOSTICS, cookie=session)
        assert reply == 200 and b'autograde-bundle-worker-' not in data
        report = json.loads(data)
        assert report['workers'] == {'healthy': 2, 'registered': 2}
        assert report['submission_pool'] == {'live': size, 'configured': size}
        assert 'workers_unavailable' not in report['alerts']
        validation.healthy = False
        assert workers()['state'] == 'error' and workers()['summary'] == '정상 서비스 1 / 2'
        assert ops.snapshot()['submission_pool'] == report['submission_pool']
        validation.healthy = True
        assert workers()['state'] == 'ok'
    finally:
        assert pool.stop()
    assert ops.snapshot()['submission_pool'] == {'live': 0, 'configured': size}
    assert ops.snapshot()['alerts'].count('workers_unavailable') == 1
    assert workers()['state'] == 'error' and probe.calls == []


def test_status_and_page_reads_do_not_start_network_checks(readiness_http):
    server, _, _, session, _, probe = readiness_http
    form_fields(server, session)
    for _ in range(2):
        result = read_status(server, session)
        assert result['schema'] == 'autograde-classroom-readiness-v1'
        assert result['state'] == 'not_checked' and result['checking'] is False
        assert result['checked_at'] is None and result['fresh_for_seconds'] == 0
        assert result['retry_after_seconds'] == 0
        cards = {card['id']: card for card in result['checks']}
        assert set(cards) == {'next', 'external', 'workers', 'backup'}
        assert cards['next']['state'] == cards['external']['state'] == 'unknown'
        assert cards['workers']['state'] == 'ok' and cards['backup']['state'] == 'warning'
    assert request(server, DIAGNOSTICS, cookie=session)[0] == 200
    assert probe.calls == []


def test_only_explicit_post_inspects_configured_validation_image(readiness_http, monkeypatch):
    server, web, _, session, _, probe = readiness_http
    pin = 'private.example/fixed-stdio@sha256:' + 'a' * 64
    calls = []
    def run(self, argv, **kwargs):
        calls.append(tuple(argv))
        if argv[1] == 'info':
            return ProcessResult(0, stdout=b'linux')
        return ProcessResult(1, stderr=PRIVATE_ERROR.encode())
    monkeypatch.setattr('autograde.operations_grading_engine.shutil.which', lambda name: name)
    monkeypatch.setattr('autograde.platform_grader.SubprocessExecutor.run', run)
    worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=pin)
    service = ClassroomReadiness(public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=probe,
                                 grading_runtime='docker')
    service.register_validation_worker(worker, runner_image=pin)
    web.operations.readiness = service
    fields = form_fields(server, session)
    assert read_status(server, session)['checks'][-1]['state'] == 'unknown'
    assert request(server, DIAGNOSTICS, cookie=session)[0] == 200
    assert not calls
    probe.release.set()
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    cards = {card['id']: card for card in await_complete(server, session)['checks']}
    assert cards['workers']['state'] == 'ok' and cards['validation']['state'] == 'error'
    for path in (PAGE, DIAGNOSTICS, STATUS):
        status, _, body = request(server, path, cookie=session)
        assert status == 200
        assert '교수자 검증 이미지를 찾지 못했습니다'.encode() in body
        assert b'private.example' not in body and PRIVATE_ERROR.encode() not in body
    assert len(calls) == 2 and calls[0][:2] == ('docker', 'info')
    assert calls[1][:3] == ('docker', 'image', 'inspect') and calls[1][-1] == pin


def test_python_probe_requires_explicit_admin_post_and_fixed_config(readiness_http, monkeypatch):
    server, web, _, session, _, probe = readiness_http
    pin = 'private.example/fixed-stdio@sha256:' + 'a' * 64
    worker = SimpleNamespace(healthy=True, grading_runtime='docker', runner_image=pin, python_enabled=True)
    fields = {**form_fields(server, session), 'python_check': 'yes'}

    def submit(data):
        return request(server, START, method='POST', cookie=session, origin=WEB, data=data)[0]

    assert submit(fields) == 409
    calls = []
    normal = dict(code='ok', summary='정상', action='')
    monkeypatch.setattr('autograde.operations_readiness.check_grading_engine', lambda _: normal)
    monkeypatch.setattr('autograde.operations_readiness.check_instructor_image', lambda *_: normal)
    monkeypatch.setattr('autograde.operations_readiness.exercise_python',
                        lambda *args: calls.append(args) or dict(code='ok', summary='실채점 통과', elapsed_ms=1120))
    service = ClassroomReadiness(public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB,
                                 probe=probe, grading_runtime='docker')
    service.register_validation_worker(worker, runner_image=pin)
    web.operations.readiness = service
    assert b'name="python_check"' in request(server, PAGE, cookie=session)[2]
    assert submit(dict(fields, python_check='http://other.invalid')) == 400
    assert submit(dict(fields, runner_image=pin)) == 400
    assert submit(dict(fields, csrf='wrong')) == 403
    assert not calls and not probe.calls
    assert submit(fields) == 303 and probe.entered.wait(1)
    assert submit(fields) == 303
    probe.release.set()
    result = await_complete(server, session)
    assert calls == [('docker', pin)] and pin not in str(result)
    assert result['checks'][-1]['summary'] == '실채점 통과'


def test_explicit_post_stays_responsive_and_single_flight_then_uses_cooldown(readiness_http):
    server, _, _, session, _, probe = readiness_http
    fields = form_fields(server, session)
    status, headers, _ = request(server, START, method='POST', cookie=session, origin=WEB, data=fields)
    assert status == 303 and headers['Location'] == PAGE + '#classroom-readiness'
    assert probe.entered.wait(1)
    # These real HTTP reads must finish while the first probe is still held.
    current = read_status(server, session)
    assert current['checking'] is True and current['state'] == 'checking'
    assert all(card['state'] == 'checking' for card in current['checks'][:2])
    assert request(server, DIAGNOSTICS, cookie=session)[0] == 200
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    assert len(probe.calls) == 1 and not probe.release.is_set()
    probe.release.set()
    result = await_complete(server, session)
    assert result['state'] == 'attention'  # No verified backup is installed by this fixture.
    assert result['checked_at'] and result['stale'] is False
    assert 0 < result['fresh_for_seconds'] <= 300
    assert 0 < result['retry_after_seconds'] <= 30
    assert all(card['state'] == 'ok' for card in result['checks'][:3])
    assert [(expected, timeout) for _, expected, timeout in probe.calls] == [
        ('next', 3.0), ('next', 3.0), ('ready', 3.0), ('ready', 3.0), ('ide_api', 3.0)]
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    assert read_status(server, session)['checking'] is False
    assert len(probe.calls) == 5


def test_csrf_origin_query_and_user_supplied_targets_cannot_start_checks(readiness_http):
    server, _, _, session, _, probe = readiness_http
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data={})[0] == 400
    assert request(server, START, method='POST', cookie=session, origin=WEB,
                   data={'csrf': 'wrong'})[0] == 403
    for origin in (None, 'https://attacker.invalid'):
        assert request(server, START, method='POST', cookie=session, origin=origin, data=fields)[0] == 403
    for field in ('url', 'host', 'port', 'public_base_url'):
        assert request(server, START, method='POST', cookie=session, origin=WEB,
                       data={**fields, field: 'http://127.0.0.1:1/private'})[0] == 400
    for path in (START, STATUS, PAGE, DIAGNOSTICS):
        assert request(server, path + '?url=http%3A%2F%2F127.0.0.1%3A1', cookie=session)[0] == 400
    assert request(server, START + '?retry=true', method='POST', cookie=session,
                   origin=WEB, data=fields)[0] == 400
    assert request(server, START, cookie=session)[0] == 405
    assert request(server, STATUS, method='POST', cookie=session, origin=WEB, data=fields)[0] == 405
    assert probe.calls == []


@pytest.mark.parametrize('username', ['teacher', 'reader'])
def test_readiness_is_admin_only(readiness_http, username):
    server, _, identities, _, _, probe = readiness_http
    token, _ = identities.browser.login(username, PASSWORD)
    session = f'{COOKIE}={token}'
    fields = {'csrf': identities.browser.session(token)['csrf']}
    for path in (PAGE, STATUS, DIAGNOSTICS):
        status, headers, _ = request(server, path, cookie=session)
        assert status == 403 and 'Location' not in headers
        if path == STATUS:
            assert 'Set-Cookie' not in headers
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 403
    assert probe.calls == []


@pytest.mark.parametrize('state', ['missing', 'expired', 'revoked'])
def test_status_requires_current_personal_session_without_redirect_or_cookie(readiness_http, monkeypatch, state):
    server, _, identities, session, _, probe = readiness_http
    if state == 'missing':
        session = None
    elif state == 'expired':
        later = identities.browser.clock() + MAX_AGE + 1
        monkeypatch.setattr(identities.browser, 'clock', lambda: later)
    else:
        identities.browser.logout(session.split('=', 1)[1])
    status, headers, body = request(server, STATUS, cookie=session)
    assert status == 401, body
    assert 'Location' not in headers and 'Set-Cookie' not in headers
    assert headers['Cache-Control'] == 'no-store'
    assert probe.calls == []


@pytest.mark.parametrize('failure', [False, True])
def test_diagnostics_and_status_exclude_probe_addresses_bodies_and_exception_text(readiness_http, failure):
    server, web, _, session, secret, probe = readiness_http
    probe.failure = failure
    probe.release.set()
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    result = await_complete(server, session)
    assert result['checks'][0]['state'] == ('error' if failure else 'ok')
    for path in (STATUS, DIAGNOSTICS):
        status, headers, body = request(server, path, cookie=session)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        for private in (PRIVATE_WEB, PRIVATE_API, PRIVATE_ERROR, secret,
                        'private-seat-01', 'private seat label', str(web.operations.paths.root)):
            assert private.encode() not in body
    assert len(probe.calls) == 5
