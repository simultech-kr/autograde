import json
from types import SimpleNamespace

import pytest

from autograde.operations_cli import check_running


@pytest.fixture(autouse=True)
def api_route(monkeypatch):
    def healthy(url, expected, *, timeout):
        assert url == 'http://127.0.0.1:18080/v1/healthz' and expected == 'ide_api' and timeout == 3
        return {'state': 'ok', 'code': 'ok', 'http_status': 200}
    monkeypatch.setattr('autograde.operations_probe.probe_health', healthy)


@pytest.mark.parametrize('status,payload,ready', [
    (200, b'{"status":"ready"}', True),
    (503, b'{"status":"not_ready"}', False),
    (302, b'{"status":"ready"}', False),
    (200, b'[]', False), (200, b'private error', False), (200, b' ' * 4097, False),
])
def test_monitor_observes_both_loopback_listeners_without_redirects(monkeypatch, status, payload, ready):
    calls = []
    class Connection:
        def __init__(self, host, port, timeout):
            calls.append((host,port,timeout))
        def request(self, method, path):
            assert (method,path) == ('GET','/readyz')
        def getresponse(self):
            return SimpleNamespace(status=status, read=lambda size: payload[:size])
        def close(self):
            pass
    monkeypatch.setattr('autograde.operations_cli.http.client.HTTPConnection',Connection)
    config = SimpleNamespace(values={'listen':'127.0.0.1','port':18080,'web_port':18081})
    result = check_running(config,{'alerts':['workers_unavailable']})
    assert result['listeners'] == {'api':ready,'web':ready}
    assert (result['status']=='ok') == ready
    assert calls == [('127.0.0.1',18080,3),('127.0.0.1',18081,3)]
    if ready:
        monkeypatch.setattr('autograde.operations_probe.probe_health',
                            lambda *_a, **_k: dict(state='error', code='not_found', http_status=404))
        result = check_running(config, {'alerts': []})
        assert result['status'] == 'attention' and result['alerts'] == ['ide_api_route_unavailable']


def test_monitor_never_probes_public_address():
    with pytest.raises(ValueError,match='loopback'):
        check_running(SimpleNamespace(values={'listen':'203.0.113.10'}),{'alerts':[]})


@pytest.mark.parametrize('runtime,code', [('docker', 'unavailable'), ('podman', 'ok'), ('pilot-local', None)])
def test_ready_http_listeners_do_not_mask_an_unavailable_engine(monkeypatch, runtime, code):
    calls = []
    def probe(name):
        calls.append(name)
        return {'runtime': name, 'code': code, 'action': '', 'summary': ''}
    class Listener:
        def request(self, *args):
            pass
        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda size: b'{"status":"ready"}')
        def close(self):
            pass
    monkeypatch.setattr('autograde.operations_cli.http.client.HTTPConnection', lambda *args, **kwargs: Listener())
    monkeypatch.setattr('autograde.operations_cli.check_grading_engine', probe)
    config = SimpleNamespace(values={'listen':'127.0.0.1', 'port':18080, 'web_port':18081, 'grading_runtime':runtime})
    result = check_running(config, {'alerts': []})
    assert result['listeners'] == {'api': True, 'web': True}
    assert calls == ([runtime] if code else [])
    assert ('grading_engine' in result) == bool(code)
    assert result['alerts'] == (['grading_engine_unavailable'] if code == 'unavailable' else [])
    assert result['status'] == ('attention' if result['alerts'] else 'ok')
    inspections = []
    def inspect(runtime, pin):
        inspections.append((runtime, pin))
        return {'code': 'runner_image_missing', 'summary': '이미지 없음', 'action': '이미지 준비'}
    monkeypatch.setattr('autograde.operations_cli.check_instructor_image', inspect)
    config.values.update(instructor_assignment_web_enabled=True, instructor_runner_image='configured-pin')
    result = check_running(config, {'alerts': []})
    assert inspections == ([(runtime, 'configured-pin')] if code == 'ok' else [])
    if code == 'ok':
        assert result['status'] == 'attention' and result['alerts'] == ['instructor_image_unavailable']
        assert result['instructor_image']['code'] == 'runner_image_missing'
