"""Operator workflows with temporary installations; no external runtime required."""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest

from autograde import operations_cli
from autograde.operations import SeatRegistry
from autograde.pilot_config import load_pilot_config
from autograde.platform_service import PlatformAPIError
from autograde.platform_state import PlatformStateStore
from autograde.settings import AppPaths


def invoke(capsys, *args):
    code = operations_cli.main(list(args))
    output = capsys.readouterr()
    return code, json.loads(output.out), output.out + output.err


@pytest.fixture
def configured(tmp_path, capsys):
    directory = tmp_path / 'institution'
    code, payload, _ = invoke(capsys, 'configure', '--directory', str(directory),
        '--api-url', 'https://grade.example.edu:20000', '--web-url', 'https://grade.example.edu:20010',
        '--runner-image', 'registry.example.edu/autograde/fixed-stdio@sha256:'+'a'*64)
    assert code == 0 and payload['result']['started'] is False
    config = directory / 'pilot.csv'
    assert config.stat().st_mode & 0o077 == 0
    return config


def initialize(config):
    paths = AppPaths.from_value(load_pilot_config(config).values['data_root']).ensure()
    PlatformStateStore(paths.database)
    return paths


@pytest.mark.parametrize('outcome, expected, exit_status', [
    ('ok', 'ok', 0), ('expiring', 'warning', 2), ('tls_expired', 'error', 2),
    ('bad_expiry', 'error', 2), ('misroute', 'error', 2),
])
def test_public_check_reads_only_four_configured_routes(configured, capsys, monkeypatch, outcome, expected, exit_status):
    from autograde import operations_public
    calls = []
    def probe(url, kind, *, timeout):
        calls.append((url, kind, timeout))
        if outcome == 'tls_expired':
            return dict(code='tls_expired', error='private-identity')
        if outcome == 'misroute' and kind == 'ide_api':
            return dict(code='invalid_response', http_status=200)
        lifetime = 300 if outcome == 'expiring' else 45 * 86400
        expiry = int(datetime.now(timezone.utc).timestamp()) + lifetime
        return dict(state='ok', code='ok', http_status=200, issuer='private-identity',
                    tls_not_after='private-identity' if outcome == 'bad_expiry' else expiry)
    monkeypatch.setattr(operations_public, 'probe_health', probe)
    before = list(configured.parent.rglob('*'))
    code, payload, printed = invoke(capsys, 'public-check', '--config', str(configured))
    assert list(configured.parent.rglob('*')) == before
    assert code == exit_status and payload['ok'] == (exit_status == 0)
    assert payload['result']['state'] == expected
    assert 'private-identity' not in printed and 'grade.example.edu' not in printed
    assert calls == [
        ('https://grade.example.edu:20010/app/healthz', 'next', 3),
        ('https://grade.example.edu:20010/readyz', 'ready', 3),
        ('https://grade.example.edu:20000/readyz', 'ready', 3),
        ('https://grade.example.edu:20000/v1/healthz', 'ide_api', 3),
    ]


@pytest.mark.parametrize('failure', [None, 'submission_initial', 'submission_guard'])
def test_submission_check_is_separate_from_public_check(configured, capsys, monkeypatch, failure):
    from autograde import operations_public
    calls = []

    def probe(url, kind, *, timeout):
        calls.append((url, kind, timeout))
        if kind == failure:
            return dict(state='error', code='http_error', http_status=400, detail='private-response')
        return dict(state='ok', code='ok', http_status=200, challenge='private-response')

    monkeypatch.setattr(operations_public, 'probe_health', probe)
    before = list(configured.parent.rglob('*'))
    code, payload, printed = invoke(capsys, 'submission-check', '--config', str(configured))
    assert list(configured.parent.rglob('*')) == before
    assert code == (2 if failure else 0) and payload['ok'] == (not failure)
    assert 'private-response' not in printed and 'grade.example.edu' not in printed
    target = 'https://grade.example.edu:20000/v1/assignments/AutogradeReadiness/submissions'
    assert calls == [(target, 'submission_initial', 3), (target, 'submission_guard', 3)]
    report = payload['result']
    assert report['schema'] == 'autograde-submission-check-v1'
    assert report['state'] == ('error' if failure else 'ok')
    assert set(report['checks']) == {'submission_initial', 'submission_guard'}
    if failure:
        assert report['checks'][failure]['http_status'] == 400
        assert 'Autograde-Expected-Latest' in printed and '다시 점검' in printed


def test_cli_sets_persistent_cleanup_policy_without_disclosing_token(configured, capsys):
    paths = initialize(configured)
    registry = SeatRegistry(paths.root)
    token = registry.register('lab-01', 'A실 01번')['report_token']
    code, payload, output = invoke(capsys, 'set-seat-policy', '--config', str(configured),
                                  '--seat-id', 'lab-01', '--cleanup-mode', 'next_start')
    assert code == 0 and payload['result'] == {'schema': 1, 'seat_id': 'lab-01', 'cleanup_mode': 'next_start'}
    assert token not in output
    assert SeatRegistry(paths.root).policy(token, 'lab-01')['cleanup_mode'] == 'next_start'


def report(seat='lab-01'):
    return {'seat_id':seat, 'report_id':str(uuid.uuid4()), 'ide_version':'0.5.21',
        'extension_version':'0.5.21', 'platform':'darwin', 'architecture':'arm64',
        'cleanup':'unknown', 'update':'unknown'}


def test_configuration_preflight_tracks_missing_database_and_backup_without_claiming_release(configured, capsys, monkeypatch):
    engine = {'runtime': 'docker', 'code': 'ok', 'summary': '사용 가능', 'action': ''}
    monkeypatch.setattr(operations_cli, 'check_grading_engine', lambda runtime: dict(engine))
    image = {'code': 'ok', 'summary': '이미지 일치', 'action': ''}
    monkeypatch.setattr(operations_cli, 'check_instructor_image', lambda runtime, pin: dict(image))
    config = load_pilot_config(configured)
    assert config.values['instructor_auth_mode'] == 'personal'
    assert config.values['grading_runtime'] == 'docker'
    assert config.values['roster_bootstrap_mode'] == 'web'
    assert config.values['seed_pilot_courses'] is False
    code, payload, _ = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 2
    assert payload['ok'] is False
    assert payload['result']['production_ready'] is False
    assert {'database_readable', 'backup_verified', 'private_storage'} <= set(payload['result']['blocking_checks'])
    paths = initialize(configured)
    code, payload, _ = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 2 and payload['result']['checks']['database_readable']
    assert not payload['result']['checks']['backup_verified']
    status = paths.root / '.operations' / 'backup-status.json'
    status.parent.mkdir(exist_ok=True)
    status.write_text(json.dumps({'status':'verified', 'last_success_at':None}))
    code, payload, _ = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 2 and not payload['result']['checks']['backup_verified']
    status.write_text(json.dumps({'status': 'verified', 'last_success_at': datetime.now(timezone.utc).isoformat()}))
    engine.update(code='unavailable', summary='엔진 연결 실패', action='서비스 연결을 확인하세요.')
    code, payload, _ = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 2 and payload['result']['checks']['runtime_executable']
    assert payload['result']['blocking_checks'] == ['runtime_reachable']
    assert payload['result']['grading_engine'] == engine
    assert payload['result']['instructor_image'] is None
    engine.update(code='ok', summary='사용 가능', action='')
    image.update(code='runner_image_missing', summary='이미지 없음', action='이미지 준비')
    code, payload, output = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 2 and payload['result']['blocking_checks'] == ['instructor_image_available']
    assert payload['result']['instructor_image'] == image and 'registry.example.edu' not in output
    image.update(code='ok', summary='이미지 일치', action='')
    code, payload, _ = invoke(capsys, 'preflight', '--config', str(configured))
    assert code == 0 and payload['result']['checks']['runtime_reachable']
    assert payload['ok'] is True
    assert payload['result']['checks']['instructor_image_available']
    assert payload['result']['production_ready'] is False


@pytest.mark.parametrize('values', [
    ('http://grade.example.edu:20000', 'https://grade.example.edu:20010', 'image@sha256:'+'a'*64),
    ('https://grade.example.edu:20000', 'https://grade.example.edu:20000', 'image@sha256:'+'a'*64),
    ('https://grade.example.edu:20000', 'https://grade.example.edu:20010', 'image:latest'),
])
def test_configure_rejects_unsafe_or_incomplete_profile_without_leaving_partial_installation(tmp_path, capsys, values):
    directory = tmp_path/'invalid'
    api, web, image = values
    code, payload, _ = invoke(capsys, 'configure', '--directory', str(directory), '--api-url', api, '--web-url', web, '--runner-image', image)
    assert code == 1 and payload['ok'] is False
    assert not directory.exists()


def test_configure_never_overwrites_existing_installation(configured, capsys):
    before = configured.read_bytes()
    code, payload, _ = invoke(capsys, 'configure', '--directory', str(configured.parent),
        '--api-url', 'https://another.example.edu:20000', '--web-url', 'https://another.example.edu:20010',
        '--runner-image', 'image@sha256:'+'b'*64)
    assert code == 1 and not payload['ok']
    assert configured.read_bytes() == before


def test_register_rotate_report_revoke_actual_cli_contract(configured, tmp_path, capsys):
    paths = initialize(configured)
    first, second = tmp_path/'device.json', tmp_path/'device-rotated.json'
    code, payload, output = invoke(capsys, 'register-seat', '--config', str(configured), '--seat-id', 'lab-01', '--label', 'A실 01번', '--output', str(first))
    assert code == 0 and payload['result'] == {'seat_id':'lab-01', 'credential_written':True}
    old = json.loads(first.read_text())
    assert first.stat().st_mode & 0o077 == 0
    assert old['reportToken'] not in output
    assert set(old) == {'apiUrl', 'seatId', 'reportToken'}
    assert old['apiUrl'] == 'https://grade.example.edu:20000'
    code, _, output = invoke(capsys, 'rotate-seat', '--config', str(configured), '--seat-id', 'lab-01', '--output', str(second))
    assert code == 0
    replacement = json.loads(second.read_text())
    assert replacement['reportToken'] != old['reportToken']
    assert replacement['reportToken'] not in output and old['reportToken'] not in output
    registry = SeatRegistry(paths.root)
    with pytest.raises(PlatformAPIError) as denied:
        registry.report(old['reportToken'], report())
    assert denied.value.status == 401
    assert registry.report(replacement['reportToken'], report())['accepted']
    code, payload, _ = invoke(capsys, 'revoke-seat', '--config', str(configured), '--seat-id', 'lab-01')
    assert code == 0 and payload['result']['active'] is False
    with pytest.raises(PlatformAPIError) as denied:
        registry.report(replacement['reportToken'], report())
    assert denied.value.status == 401


@pytest.mark.parametrize('operation', ['register-seat', 'rotate-seat'])
def test_failed_file_delivery_can_retry_same_path_without_losing_existing_credential(configured, tmp_path, capsys, monkeypatch, operation):
    paths = initialize(configured)
    registry = SeatRegistry(paths.root)
    prior = registry.register('lab-01', 'A실 01번') if operation == 'rotate-seat' else None
    destination = tmp_path/'retry-device.json'
    argv = [operation, '--config', str(configured), '--seat-id', 'lab-01', '--output', str(destination)]
    if operation == 'register-seat':
        argv += ['--label', 'A실 01번']
    def broken_dump(value, stream, *args, **kwargs):
        stream.write('{"reportToken":"synthetic-partial-secret')
        raise OSError('synthetic private disk failure')
    with monkeypatch.context() as patch:
        patch.setattr(operations_cli.json, 'dump', broken_dump)
        code, payload, output = invoke(capsys, *argv)
    assert code == 1 and payload['ok'] is False
    assert 'synthetic-partial-secret' not in output and 'synthetic private disk' not in output
    assert not destination.exists(), 'failed new credential output must not block retry'
    if prior:
        assert registry.report(prior['report_token'], report())['accepted']
    else:
        assert registry.list() == []
    code, payload, output = invoke(capsys, *argv)
    assert code == 0 and payload['result']['credential_written']
    saved = json.loads(destination.read_text())
    assert saved['reportToken'] not in output


def test_output_conflict_does_not_delete_or_replace_existing_file(configured, tmp_path, capsys):
    paths = initialize(configured)
    existing = tmp_path/'device.json'
    existing.write_text('existing operator content')
    code, _, _ = invoke(capsys, 'register-seat', '--config', str(configured), '--seat-id', 'lab-01', '--label', 'A실 01번', '--output', str(existing))
    assert code == 1 and existing.read_text() == 'existing operator content'
    assert SeatRegistry(paths.root).list() == []


def test_cli_diagnostics_never_include_device_credentials_or_labels(configured, tmp_path, capsys):
    paths = initialize(configured)
    issued = SeatRegistry(paths.root).register('lab-secret-id', 'private institution label')
    code, payload, output = invoke(capsys, 'diagnostics', '--config', str(configured))
    assert code == 0 and payload['result']['seat_counts']['unreported'] == 1
    assert payload['ok'] is True and payload['result']['status'] == 'attention'
    assert payload['result']['workers'] == {'status': 'not_observed'}
    assert 'workers_unavailable' not in payload['result']['alerts']
    assert 'readiness' not in payload['result'] and 'workspace_check' not in payload['result']
    for secret in (issued['report_token'], 'private institution label', 'lab-secret-id', str(paths.root)):
        assert secret not in output


@pytest.fixture
def mock_runtime(monkeypatch):
    monkeypatch.setattr(operations_cli, 'check_grading_engine', lambda _: {'code': 'ok'})
    monkeypatch.setattr(operations_cli, 'check_instructor_image', lambda *_: {'code': 'ok'})
    monkeypatch.setattr('autograde.operations_probe.probe_health',
                        lambda *_a, **_kw: {'state': 'ok', 'code': 'ok', 'http_status': 200})
    result = SimpleNamespace(status=200, read=lambda size: b'{"status":"ready"}')

    class Listener:
        def request(self, method, path):
            assert (method, path) == ('GET', '/readyz')

        def getresponse(self):
            return result

        def close(self):
            pass

    monkeypatch.setattr(operations_cli.http.client, 'HTTPConnection', lambda *_a, **_kw: Listener())
    monkeypatch.setattr('autograde.operations.shutil.disk_usage',
                        lambda _: SimpleNamespace(total=10 * 1024**3, free=2 * 1024**3))
    return result


def test_live_check_exit_and_json_agree_without_fake_cli_worker_failure(configured, capsys, mock_runtime):
    paths = initialize(configured)
    SeatRegistry(paths.root)
    status = paths.root / '.operations' / 'backup-status.json'
    status.parent.mkdir(exist_ok=True)
    status.write_text(json.dumps({'status': 'verified', 'last_success_at': datetime.now(timezone.utc).isoformat()}))
    code, payload, _ = invoke(capsys, 'diagnostics', '--config', str(configured))
    assert code == 0 and payload['ok'] and payload['result']['status'] == 'unknown'
    assert payload['result']['workers']['status'] == 'not_observed'
    code, payload, _ = invoke(capsys, 'check', '--config', str(configured))
    assert code == 0 and payload['ok'] and payload['result']['status'] == 'ok'
    report = payload['result']
    assert report['alerts'] == [] and report['workers']['status'] == 'observed_by_readiness'
    assert 'readiness' not in report
    mock_runtime.status = 503
    code, payload, _ = invoke(capsys, 'check', '--config', str(configured))
    assert code == 2 and payload['ok'] is False and payload['result']['status'] == 'attention'
    report = payload['result']
    assert report['alerts'] == ['listeners_unavailable']
    assert report['workers']['status'] == 'not_observed'
    assert 'readiness' not in report


@pytest.mark.parametrize('existing', [False, True])
def test_cli_inspection_neither_provisions_nor_migrates_registry(configured, capsys, mock_runtime, existing):
    paths = initialize(configured)
    registry = paths.root / 'operations.sqlite3'
    marker = paths.root / '.operations-registry-created'
    if existing:
        db = sqlite3.connect(registry)
        try:
            db.execute("CREATE TABLE seats (seat_id TEXT PRIMARY KEY)")
            db.commit()
        finally:
            db.close()
        registry.chmod(0o640)
        original = registry.read_bytes()
        mode = registry.stat().st_mode
    for command in ('preflight', 'diagnostics', 'check'):
        code, payload, output = invoke(capsys, command, '--config', str(configured))
        assert code == (0 if command == 'diagnostics' else 2)
        assert payload['ok'] == (code == 0)
        if command != 'preflight':
            assert 'seat_registry_unavailable' in payload['result']['alerts']
        assert str(paths.root) not in output
        assert not marker.exists()
        if existing:
            assert registry.stat().st_mode == mode and registry.read_bytes() == original
        else:
            assert not registry.exists()


def test_export_closure_history_uses_new_external_file_and_no_private_data(configured, capsys, tmp_path):
    from autograde.closure_history import issue_history
    from autograde.course_admin import CourseAdminService
    from autograde.platform_auth import create_or_load_auth_secret

    paths = initialize(configured)
    secret = create_or_load_auth_secret(paths.platform_auth_secret)
    courses = CourseAdminService(PlatformStateStore(paths.database))
    courses.set_status("come2201", "archived")
    args = ("export-closure-history", "--config", str(configured), "--output")
    expected, summary = issue_history(paths)
    assert summary["closures"] == 1
    inside = paths.root / "bad.json"
    code, payload, _ = invoke(capsys, *args, str(inside))
    assert code == 1 and payload["error"] == "closure_history_destination" and not inside.exists()
    output = tmp_path / "external.json"
    code, payload, logs = invoke(capsys, *args, str(output))
    assert code == 0 and payload["result"] == summary and output.read_bytes() == expected
    assert output.stat().st_mode & 0o077 == 0
    assert str(tmp_path) not in logs and secret.hex() not in logs and "come2201" not in logs
    courses.set_status("come3105", "archived")
    code, _, _ = invoke(capsys, *args, str(output))
    assert code == 1 and output.read_bytes() == expected
