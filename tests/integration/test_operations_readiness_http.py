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


def test_admin_receives_ide_backup_changes_without_student_or_approval_identifiers(
        readiness_http, tmp_path, monkeypatch):
    from datetime import datetime, timezone
    from io import BytesIO
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import create_snapshot
    from autograde.extension_distribution import ExtensionDistribution
    from autograde.learning_checkpoints import LearningCheckpointStore
    from autograde.operations import OperationsService
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_bundle import BundleStore
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths
    from test_extension_distribution_http import package

    server, web, _, session, secret, probe = readiness_http
    paths = AppPaths(tmp_path.resolve() / 'monitored').ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    state = PlatformStateStore(paths.database)
    courses = CourseAdminService(state)
    key = courses.create_course(code='qa101', name='QA', year=2027, semester='1')['course_key']
    courses.set_status(key, 'active')
    extensions = ExtensionDistribution(state, paths.root / 'ide-extensions')
    release = extensions.upload(key, package(), 'private.vsix', 'qa-operator')['release_id']
    extensions.publish(key, release, 'qa-operator')
    dest = paths.root.parent / 'vault'
    dest.mkdir(mode=0o700)
    backup = create_snapshot(paths, dest)
    probe.release.set()
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=10 * 1024**3, free=5 * 1024**3))
    web.operations = OperationsService(paths, workers=[SimpleNamespace(healthy=True)],
                                       readiness=web.operations.readiness, cache_seconds=0)
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    assert await_complete(server, session)['state'] == 'ready'
    work = LearningCheckpointStore(paths.database.with_name(paths.database.name + '.learning-checkpoints'),
                                    BundleStore(paths.bundles))
    tree = tmp_path / 'editor'
    tree.mkdir()
    (tree / 'main.py').write_text("print('student-sentinel')")
    raw = BundleStore(tmp_path / 'client').create_from_directory(tree, kind='submission').path.read_bytes()
    item = work.save(course_key=key, student_identity='student-private', assignment_id='fixture',
                     idempotency_key='fixture-save', source=BytesIO(raw), content_length=len(raw),
                     clock=lambda: datetime.now(timezone.utc), authorize=lambda: None)['checkpoint']

    def verify(checkpoints, plugins):
        changed = 'changed' in (checkpoints, plugins)
        payloads = {}
        for resource in (PAGE, STATUS, PAGE + '/status', DIAGNOSTICS):
            status, headers, content = request(server, resource, cookie=session)
            assert status == 200 and headers['Cache-Control'] == 'no-store'
            assert all(marker not in content.decode() for marker in (
                secret, 'ide_stamp', 'private.vsix', 'qa-operator', 'student-private', 'student-sentinel',
                release, item['git_commit'], item['checkpoint_id'], backup['sha256'], str(paths.root)))
            if resource != PAGE:
                payloads[resource] = json.loads(content)
        card, = [c for c in payloads[STATUS]['checks'] if c['id'] == 'backup']
        assert card['state'] == ('warning' if changed else 'ok')
        diagnostic = payloads[DIAGNOSTICS]['backup']
        assert diagnostic['ide_changes'] == dict(checkpoints=checkpoints, extensions=plugins)
        assert diagnostic['coverage'] == ('ide_changed' if changed else 'current')
        rows = dict(payloads[PAGE + '/status']['overview']['health'])
        assert rows['백업 이후 정식 제출 기록'] == '접수 0건 · 채점 0건 · 공개 0건'
        labels = {'same': '변경 없음', 'changed': '변경 있음'}
        assert rows['백업 이후 IDE 작업 저장본'] == labels[checkpoints]
        assert rows['백업 이후 IDE 확장 등록·승인·철회'] == labels[plugins]

    verify('changed', 'same')
    extensions.withdraw(key, release, 'qa-operator')
    verify('changed', 'changed')
    create_snapshot(paths, dest)
    verify('same', 'same')


def test_admin_sees_why_a_recent_snapshot_cannot_be_restored_after_closure(
        readiness_http, tmp_path, monkeypatch):
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import create_snapshot
    from autograde.operations import OperationsService
    from autograde.platform_auth import create_or_load_auth_secret
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    server, web, _, session, secret, probe = readiness_http
    # Monitor an independent, stopped data tree. Never snapshot the serving HTTP fixture.
    root = tmp_path.resolve() / 'monitored'
    paths = AppPaths(root).ensure()
    create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    dest = root.parent / 'vault'
    dest.mkdir(mode=0o700)
    created = create_snapshot(paths, dest)
    courses.set_status('come2201', 'archived')
    probe.release.set()
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=10 * 1024**3, free=5 * 1024**3))
    web.operations = OperationsService(paths, workers=[SimpleNamespace(healthy=True)],
                                       readiness=web.operations.readiness, cache_seconds=0)
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    report = await_complete(server, session)
    assert report['state'] == 'attention'
    card, = [item for item in report['checks'] if item['id'] == 'backup']
    assert card['state'] == 'error' and '보관·삭제' in card['summary']
    assert '파기 이력' in card['actions'][0]
    status, headers, page = request(server, PAGE, cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert b'href="#operations-closure-history"' in page
    assert b'href="/instructor/operations/closure-history.json"' in page
    status, headers, diagnostics = request(server, DIAGNOSTICS, cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert json.loads(diagnostics)['backup']['coverage'] == 'closure_changed'
    for item in (str(root), created['sha256'], created['snapshot_id'], secret, 'closure_stamp', 'come2201'):
        assert item not in diagnostics.decode() and item not in json.dumps(report)
    create_snapshot(paths, dest)
    current = read_status(server, session)
    assert current['state'] == 'ready'
    assert next(c for c in current['checks'] if c['id'] == 'backup')['state'] == 'ok'
    assert '접수 0건 · 채점 0건 · 공개 0건' in str(current)
    code, _, data = request(server, PAGE + '/status', cookie=session)
    assert code == 200
    overview = json.loads(data)['overview']
    assert ['백업 이후 정식 제출 기록', '접수 0건 · 채점 0건 · 공개 0건'] in overview['health']
    assert 'submission_stamp' not in str(overview) and 'snapshot_id' not in str(overview)


def test_portal_failure_overrides_healthy_routes_without_polling_again(readiness_http):
    from autograde.operations_portal import CHECKS
    server, web, _, session, _, _ = readiness_http
    calls = []

    def portal(website, api):
        calls.append((website, api))
        return dict(dict.fromkeys(CHECKS, 'ok'), student_portal='not_found',
                    javascript='not_checked', stylesheet='not_checked')

    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, portal_probe=portal,
        probe=lambda *a, **kw: dict(state='ok', code='ok', http_status=200))
    fields = form_fields(server, session)
    assert read_status(server, session)['checks'][2]['state'] == 'unknown' and not calls
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    result = await_complete(server, session)
    assert result['state'] == 'attention'
    local, external, card = result['checks'][:3]
    assert local['state'] == external['state'] == 'ok'
    assert card['id'] == 'portal' and card['state'] == 'error'
    assert '/app/student' in card['details'][0] and '404' in card['details'][0]
    assert 'Nginx' in card['actions'][0]
    page = request(server, PAGE, cookie=session)[2].decode()
    assert 'data-readiness-jump="portal"' in page and '/app/student' in page
    assert read_status(server, session)['checks'][2] == card
    assert calls == [(PRIVATE_WEB, PRIVATE_API)]
    assert 'private-web.invalid' not in str(result) and 'private-api.invalid' not in str(result)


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


def test_grade_server_can_be_ready_but_submission_header_check_still_blocks(readiness_http):
    server, web, _, session, _, _ = readiness_http

    def stripped(url, expected, *, timeout):
        if expected == 'submission_guard':
            return dict(code='invalid_response', http_status=200, body=PRIVATE_ERROR)
        return dict(state='ok', code='ok', http_status=200)

    web.operations.readiness = ClassroomReadiness(
        public_api_url=PRIVATE_API, public_web_url=PRIVATE_WEB, probe=stripped)
    fields = form_fields(server, session)
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    external = next(r for r in await_complete(server, session)['checks'] if r['id'] == 'external')
    assert external['state'] == 'error'
    assert external['summary'] == 'IDE 재제출 헤더 전달을 확인하지 못했습니다.'
    assert 'IDE 최초 제출 헤더: 정상 응답' in str(external['details'])
    assert 'IDE 재제출 헤더: Autograde 상태 응답과 다름' in str(external['details'])
    html = request(server, PAGE, cookie=session)[2].decode()
    assert 'Autograde-Expected-Latest' in html and '제출 횟수가 늘지 않습니다' in html
    assert PRIVATE_ERROR not in html and PRIVATE_API not in html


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
    status, headers, _ = request(server, START, method='POST', cookie=session, origin=WEB, data=fields)
    assert status == 303 and headers['Location'] == PAGE + '#readiness-not-started'
    body = request(server, PAGE, cookie=session)[2].decode()
    assert 'id="readiness-not-started"' in body and '이번 요청은 실행되지 않았습니다.' in body
    assert len(probe.calls) == 1 and not probe.release.is_set()
    probe.release.set()
    result = await_complete(server, session)
    assert result['state'] == 'attention'  # No verified backup is installed by this fixture.
    assert result['checked_at'] and result['stale'] is False
    assert 0 < result['fresh_for_seconds'] <= 300
    assert 0 < result['retry_after_seconds'] <= 30
    assert all(card['state'] == 'ok' for card in result['checks'][:3])
    assert [(expected, timeout) for _, expected, timeout in probe.calls] == [
        ('next', 3.0), ('next', 3.0), ('ready', 3.0), ('ready', 3.0), ('ide_api', 3.0),
        ('submission_initial', 3.0), ('submission_guard', 3.0)]
    assert request(server, START, method='POST', cookie=session, origin=WEB, data=fields)[0] == 303
    assert read_status(server, session)['checking'] is False
    assert len(probe.calls) == 7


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
    assert len(probe.calls) == 7
