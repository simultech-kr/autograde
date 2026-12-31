"""Operations pages with real personal sessions and the HTTP security boundary."""
from types import SimpleNamespace
import json
import os
import sqlite3
import uuid

import pytest

from autograde.instructor_sessions import COOKIE, totp
from autograde.operations import OperationsService
from autograde.platform_auth import new_public_id
from test_course_portal import request, csrf
from test_instructor_browser_auth import browser_http, PASSWORD
from test_instructor_web import setup, WEB


@pytest.fixture
def operations_http(browser_http):
    server, web, identities = browser_http
    web.operations = OperationsService(web.assignments.paths, workers=[SimpleNamespace(healthy=True)], cache_seconds=0)
    secret = web.operations.seats.register('private-seat-01', '<script>private seat label</script>')
    web.operations.seats.report(secret['report_token'], dict(seat_id='private-seat-01', report_id=str(uuid.uuid4()),
        ide_version='0.5.21', extension_version='0.5.21', platform='darwin', architecture='arm64', cleanup='failed', update='pending'))
    web.operations.seats.register('private-seat-02', '긴 이름의 합성 실습실 02번')
    token, _ = identities.browser.login('owner', PASSWORD)
    seed = identities.browser.begin_enrollment(token)
    token, _ = identities.browser.finish_enrollment(token, totp(seed, int(identities.browser.clock())//30))
    return server, web, identities, f'{COOKIE}={token}', secret['report_token']


def test_operations_http_page_uses_one_accessible_responsive_table_and_local_times(operations_http):
    server, web, _, session, secret = operations_http
    status, headers, html = request(server, '/instructor/operations', cookie=session)
    page = html.decode()
    assert status == 200
    assert headers['Cache-Control'] == 'no-store'
    visible_page = page.split('<template data-seat-row-template>', 1)[0]
    assert visible_page.count('class="result-table"') == 1
    assert 'role="table"' in page and 'role="rowheader"' in page
    assert '좁은 화면에서는 좌석별 카드' in page
    assert visible_page.count('class="cell-label"') == 12
    assert visible_page.count('name="cleanup_mode"') == 2
    assert 'IDE 종료' in page and '서버에 저장되지 않은 변경은 복원할 수 없습니다' in page
    assert '기존 좌석의 설정은 유지' in page
    assert '<time datetime=' in page and 'KST' in page
    assert 'data-seat-field="ide_version">미확인</span>' in page
    assert 'data-seat-field="extension_version">미확인</span>' in page
    assert '/instructor/operations/seats/status' in page
    assert '서버 설정' in page and '이번 실행 보고값' in page
    assert '최근 백업 시도' in page and '마지막 백업 검증 성공' in page
    assert 'id="grading-latency"' in page and '접수부터 채점 완료까지' in page
    assert '채점이 끝난 건이 없습니다' in page and '현재 완료 상태까지 평균' not in page
    assert '<script>private seat label</script>' not in page
    assert '&lt;script&gt;private seat label&lt;/script&gt;' in page
    assert secret not in page and str(web.operations.paths.root) not in page


def test_diagnostic_attachment_requires_admin_and_omits_credentials_and_identifiers(operations_http):
    server, web, identities, session, secret = operations_http
    endpoint = '/instructor/operations/diagnostics.json'
    status, headers, body = request(server, endpoint, cookie=session)
    assert status == 200 and 'attachment;' in headers['Content-Disposition']
    payload = json.loads(body)
    assert payload['seat_counts']['recent'] == 1 and payload['seat_counts']['unreported'] == 1
    for value in (secret, 'private-seat-01', 'private seat label', str(web.operations.paths.root)):
        assert value.encode() not in body
    teacher, _ = identities.browser.login('teacher', PASSWORD)
    assert request(server, endpoint, cookie=f'{COOKIE}={teacher}')[0] == 403
    assert request(server, '/instructor/operations', cookie=f'{COOKIE}={teacher}')[0] == 403
    assert request(server, endpoint)[0] == 303


def test_admin_sees_transport_counters_and_only_existing_diagnostics_exports_them(operations_http):
    server, web, identities, session, secret = operations_http
    totals = dict(active=7, limit=32, waiting=0, wait_limit=32, rejected=1, slow=3,
                  completed=1234, timeouts=2)
    web.operations.http_overview = lambda: {
        'transport': 'uvicorn-asgi', 'web': {**totals, 'token': secret},
        'api': {**totals, 'active': 32, 'waiting': 5, 'student': 'private-sentinel'},
    }
    path = '/instructor/operations'
    status, headers, html = request(server, path, cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    text = html.decode()
    assert '웹·IDE 요청 처리' in text and 'Uvicorn · ASGI' in text
    assert '처리 중 7 / 32 · 대기 0 / 32' in text and '처리 중 32 / 32 · 대기 5 / 32' in text
    assert '처리 완료 1,234건 · 2초 이상 3건' in text and '접수 거절 1건 · 읽기 시간 초과 2건' in text
    assert '서버 시작 후 누적' in text and '실시간 연결을 제외' in text
    assert secret not in text and 'private-sentinel' not in text
    status, headers, raw = request(server, path + '/diagnostics.json', cookie=session)
    assert status == 200 and headers['Cache-Control'] == 'no-store'
    assert json.loads(raw)['http'] == {'transport': 'uvicorn-asgi', 'web': totals,
                                      'api': {**totals, 'active': 32, 'waiting': 5}}
    assert secret.encode() not in raw and b'private-sentinel' not in raw
    for suffix in ('/readiness/status', '/seats/status'):
        assert 'http' not in json.loads(request(server, path + suffix, cookie=session)[2])
    for role in ('teacher', 'reader'):
        user, _ = identities.browser.login(role, PASSWORD)
        for suffix in ('', '/diagnostics.json'):
            status, _, body = request(server, path + suffix, cookie=f'{COOKIE}={user}')
            assert status == 403 and b'uvicorn-asgi' not in body


def test_registry_failure_preserves_operational_visibility_and_diagnostic_download(operations_http):
    server, web, _, session, _ = operations_http
    database = web.operations.seats.path
    database.unlink()
    status, _, html = request(server, '/instructor/operations', cookie=session)
    assert status == 200 and '기기 등록부 조회 실패'.encode() in html
    status, _, body = request(server, '/instructor/operations/diagnostics.json', cookie=session)
    assert status == 200 and 'seat_registry_unavailable' in json.loads(body)['alerts']
    assert not database.exists()


def test_corrupt_seat_report_keeps_screen_diagnostics_and_policy_form_available(operations_http):
    server, web, _, session, secret = operations_http
    with sqlite3.connect(web.operations.seats.path) as db:
        db.execute('UPDATE seats SET report_json=? WHERE seat_id=?',
                   ('["private-sentinel"]', 'private-seat-01'))
    status, _, html = request(server, '/instructor/operations', cookie=session)
    page = html.decode()
    assert status == 200 and '보고 내용 확인 필요' in page
    assert '미보고·지연만으로 기기 고장이나 연결 끊김을 단정하지 않습니다' in page
    assert page.split('<template data-seat-row-template>', 1)[0].count('name="cleanup_mode"') == 2
    assert '긴 이름의 합성 실습실 02번' in page
    assert 'private-sentinel' not in page
    status, _, body = request(server, '/instructor/operations/diagnostics.json', cookie=session)
    assert status == 200 and 'seat_reporting_attention' in json.loads(body)['alerts']
    assert b'private-sentinel' not in body and secret.encode() not in body
    endpoint = '/instructor/operations/seats/private-seat-01/policy'
    assert request(server, endpoint, method='POST', cookie=session, origin=WEB,
                   data={'csrf': csrf(html), 'cleanup_mode': 'next_start'})[0] == 303
    assert web.operations.seats.policy(secret, 'private-seat-01')['cleanup_mode'] == 'next_start'


@pytest.mark.skipif(os.name != 'posix', reason='descriptor-relative checks require POSIX')
def test_admin_manually_checks_workspace_totals_without_scanning_on_refresh(operations_http, monkeypatch):
    from autograde import operations
    server, web, _, session, _ = operations_http
    root = web.operations.paths.workspaces
    names = [new_public_id(prefix) for prefix in ('bsub', 'bretry', 'validation')]
    for name in names:
        folder = root / name / 'submission'
        folder.parent.mkdir(mode=0o700)
        folder.mkdir(mode=0o700)
        (folder / 'private-filename').write_bytes(b'private-code')
    before = sorted(item.relative_to(root) for item in root.rglob('*'))
    original = operations._inspect_workspace_copies
    calls = []

    def counted(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(operations, '_inspect_workspace_copies', counted)
    path = '/instructor/operations'
    endpoint = path + '/workspace-check'
    status, _, page = request(server, path, cookie=session)
    assert status == 200 and '채점 작업 사본 점검' in page.decode() and '점검 전' in page.decode()
    assert endpoint.encode() in page and not calls
    fields = {'csrf': csrf(page)}
    for _ in range(2):
        status, headers, _ = request(server, endpoint, method='POST', origin=WEB, cookie=session, data=fields)
        assert status == 303 and headers['Location'] == path + '#operations-workspaces'
        status, headers, page = request(server, path, cookie=session)
        assert status == 200 and headers['Cache-Control'] == 'no-store'
        panel = page.decode().split('id="operations-workspaces"')[1].split('</section>')[0]
        assert '점검 완료' in panel and '3개' in panel and '36 B' in panel and '<time datetime=' in panel
        assert '처리 중이거나 실패한 작업과 이전 사본' in panel and '삭제하지 않습니다' in panel
        for suffix in ('/seats/status', '/readiness/status', '/diagnostics.json'):
            status, _, payload = request(server, path + suffix, cookie=session)
            assert status == 200
            for secret in (*names, 'private-filename', 'private-code', str(root)):
                assert secret.encode() not in page + payload
            if suffix == '/diagnostics.json':
                check = json.loads(payload)['workspace_check']
                assert set(check) == {'folders', 'logical_bytes', 'status', 'checked_at'}
                assert check['folders'] == 3 and check['logical_bytes'] == 36 and check['checked_at']
    assert calls == [web.operations.paths.root]
    assert sorted(item.relative_to(root) for item in root.rglob('*')) == before


def test_workspace_inspection_requires_personal_admin_csrf_origin_and_fixed_target(operations_http, monkeypatch):
    server, web, identities, session, _ = operations_http
    path = '/instructor/operations'
    endpoint = path + '/workspace-check'
    calls = []
    monkeypatch.setattr(web.operations, 'check_workspace_copies', lambda: calls.append(1))
    fields = {'csrf': csrf(request(server, path, cookie=session)[2])}
    assert request(server, endpoint, cookie=session)[0] == 405
    assert request(server, endpoint, method='POST', origin=WEB, data=fields)[0] == 401
    for origin in (None, 'https://invalid.example'):
        assert request(server, endpoint, method='POST', cookie=session, origin=origin, data=fields)[0] == 403
    for invalid, status in [({'csrf':'wrong'}, 403), ({**fields, 'path':'/'}, 400), ({**fields, 'delete':'yes'}, 400)]:
        assert request(server, endpoint, method='POST', cookie=session, origin=WEB, data=invalid)[0] == status
    assert request(server, endpoint + '?path=/', method='POST', cookie=session, origin=WEB, data=fields)[0] == 400
    for username in ('teacher', 'reader'):
        token, _ = identities.browser.login(username, PASSWORD)
        assert request(server, endpoint, method='POST', cookie=f'{COOKIE}={token}', origin=WEB,
                       data={'csrf': identities.browser.session(token)['csrf']})[0] == 403
    assert not calls


def test_admin_policy_change_persists_and_records_authenticated_actor(operations_http):
    server, web, identities, session, secret = operations_http
    status, _, page = request(server, '/instructor/operations', cookie=session)
    assert status == 200
    endpoint = '/instructor/operations/seats/private-seat-01/policy'
    fields = {'csrf': csrf(page), 'cleanup_mode': 'next_start'}
    status, headers, _ = request(server, endpoint, method='POST', cookie=session, origin=WEB, data=fields)
    assert status == 303 and headers['Location'] == '/instructor/operations#operations-seats'
    assert web.operations.seats.policy(secret, 'private-seat-01')['cleanup_mode'] == 'next_start'
    with sqlite3.connect(web.operations.seats.path) as db:
        audit = db.execute('SELECT actor,previous_mode,cleanup_mode FROM seat_policy_audit').fetchone()
    principal = identities.browser.session(session.split('=', 1)[1])['principal']
    assert audit == (principal.user_id, 'on_exit', 'next_start')
    assert 'value="next_start" selected' in request(server, '/instructor/operations', cookie=session)[2].decode()


def test_policy_mutation_requires_csrf_origin_and_strict_fields(operations_http):
    server, web, _, session, secret = operations_http
    endpoint = '/instructor/operations/seats/private-seat-01/policy'
    fields = {'csrf': csrf(request(server, '/instructor/operations', cookie=session)[2]), 'cleanup_mode': 'next_start'}
    assert request(server, endpoint, cookie=session)[0] == 405
    assert request(server, endpoint, method='POST', origin=WEB, data=fields)[0] == 401
    for origin in (None, 'https://attacker.invalid'):
        assert request(server, endpoint, method='POST', cookie=session, origin=origin, data=fields)[0] == 403
    for invalid, status in [({'csrf': 'wrong', 'cleanup_mode': 'next_start'}, 403),
                            ({'cleanup_mode': 'next_start'}, 400),
                            ({**fields, 'seat_id': 'private-seat-02'}, 400),
                            ({**fields, 'cleanup_mode': 'invalid'}, 400)]:
        assert request(server, endpoint, method='POST', cookie=session, origin=WEB, data=invalid)[0] == status
    assert request(server, endpoint + '?mode=on_exit', method='POST', cookie=session, origin=WEB, data=fields)[0] == 400
    assert web.operations.seats.policy(secret, 'private-seat-01')['cleanup_mode'] == 'on_exit'


@pytest.mark.parametrize('username', ['teacher', 'reader'])
def test_policy_change_denies_non_admin_accounts(operations_http, username):
    server, web, identities, _, secret = operations_http
    token, _ = identities.browser.login(username, PASSWORD)
    fields = {'csrf': identities.browser.session(token)['csrf'], 'cleanup_mode': 'next_start'}
    status, _, _ = request(server, '/instructor/operations/seats/private-seat-01/policy',
                            method='POST', cookie=f'{COOKIE}={token}', origin=WEB, data=fields)
    assert status == 403
    assert web.operations.seats.policy(secret, 'private-seat-01')['cleanup_mode'] == 'on_exit'


def test_personal_admin_can_export_recovery_history_with_an_independent_digest(operations_http, tmp_path):
    from hashlib import sha256
    from autograde.deployment_backup import create_snapshot, rehearse_restore
    from autograde.platform_auth import create_or_load_auth_secret

    server, web, identities, session, secret = operations_http
    paths = web.operations.paths
    key = create_or_load_auth_secret(paths.platform_auth_secret)
    endpoint = '/instructor/operations/closure-history.json'
    status, _, page = request(server, '/instructor/operations', cookie=session)
    assert status == 200 and endpoint.encode() in page
    teacher, _ = identities.browser.login('teacher', PASSWORD)
    assert request(server, endpoint, cookie=f'{COOKIE}={teacher}')[0] == 403
    assert request(server, endpoint)[0] == 303
    web.courses.set_status('come2201', 'archived')
    status, headers, body = request(server, endpoint, cookie=session)
    digest = sha256(body).hexdigest()
    assert status == 200
    assert headers['Cache-Control'] == 'no-store'
    assert headers['Content-Disposition'] == f'attachment; filename="autograde-closures-{digest}.json"'
    assert len(json.loads(body)['events']) == 1
    for value in (secret, key.hex(), 'come2201', 'come3105', str(paths.root), 'private-seat-01'):
        assert value.encode() not in body
    history = tmp_path / 'closures.json'
    history.write_bytes(body)
    snapshot = create_snapshot(paths, tmp_path)
    checks = rehearse_restore(snapshot['archive'], sha256=snapshot['sha256'],
                               closure_history=history, closure_sha256=digest)['checks']
    assert checks['closure_history_compared'] and checks['reference_closures'] == 1
    with web.courses.state._write() as db:
        db.execute("UPDATE admin_course_privacy_archives SET cleanup_status='pending'")
    status, headers, _ = request(server, endpoint, cookie=session)
    assert status == 409 and 'Content-Disposition' not in headers
