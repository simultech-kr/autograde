import json
import subprocess

import pytest

from autograde import operations_grading_engine as engine
from autograde.platform_grader import ProcessResult


@pytest.mark.parametrize('runtime,field', [('docker', '{{.OSType}}'), ('podman', '{{.Host.OS}}')])
def test_probes_only_bounded_read_only_engine_info(monkeypatch, runtime, field):
    monkeypatch.setattr(engine.shutil, 'which', lambda name: '/local/' + name)
    def run(self, argv, *, timeout_seconds, max_stdout_bytes, max_stderr_bytes):
        assert argv == ['/local/' + runtime, 'info', '--format', field]
        assert (timeout_seconds, max_stdout_bytes, max_stderr_bytes) == (3, 128, 4096)
        return ProcessResult(0, stdout=b'linux\n')
    monkeypatch.setattr(engine.SubprocessExecutor, 'run', run)
    report = engine.check_grading_engine(runtime)
    assert report['runtime'] == runtime and report['code'] == 'ok'
    assert report['summary'] and not report['action']


@pytest.mark.parametrize('result,code', [
    (ProcessResult(1, stderr=b'could not reach private.example/socket'), 'unavailable'),
    (ProcessResult(1, stderr=b'permission denied at private.example'), 'permission_denied'),
    (ProcessResult(0, stdout=b'linux', timed_out=True), 'timeout'),
    (ProcessResult(0, stdout=b'windows'), 'unexpected_platform'),
    (ProcessResult(0, stdout=b'linux', stdout_truncated=True), 'unexpected_platform'),
    (ProcessResult(0), 'unexpected_platform'),
    (PermissionError('private.example'), 'permission_denied'),
    (FileNotFoundError('private.example'), 'cli_missing'),
    (subprocess.TimeoutExpired('private.example', 3), 'timeout'),
    (RuntimeError('private.example'), 'unavailable'),
])
def test_failed_probe_returns_an_action_and_hides_service_account_details(monkeypatch, result, code):
    monkeypatch.setattr(engine.shutil, 'which', lambda name: '/private.example/docker')
    def run(self, *args, **kwargs):
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(engine.SubprocessExecutor, 'run', run)
    report = engine.check_grading_engine('docker')
    assert report['code'] == code and report['summary'] and report['action']
    assert 'private.example' not in json.dumps(report)


def test_missing_cli_and_unapproved_runtime_do_not_launch_processes(monkeypatch):
    monkeypatch.setattr(engine.shutil, 'which', lambda _: None)
    monkeypatch.setattr(engine.SubprocessExecutor, 'run', lambda *args, **kwargs: pytest.fail('launched a process'))
    assert engine.check_grading_engine('docker')['code'] == 'cli_missing'
    with pytest.raises(ValueError):
        engine.check_grading_engine('pilot-local')
