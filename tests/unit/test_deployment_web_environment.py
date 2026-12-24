"""Check the environment passed to each institutional web subprocess."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import MagicMock, Mock

import pytest

if sys.platform == 'win32':
    pytest.skip('Windows servers run inside Ubuntu WSL2', allow_module_level=True)

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts/deploy'
sys.path.insert(0, str(SCRIPTS))
try:
    import deploy
    import supervisor
    import upgrade_release
finally:
    sys.path.pop(0)


PRIVATE = {
    'AUTOGRADE_SECRET': 'synthetic',
    'NEXT_PUBLIC_STUDENT_ID': 'synthetic',
    'CLOUD_ACCESS_KEY': 'synthetic',
    'PIP_INDEX_URL': 'https://synthetic@mirror.invalid',
    'DOCKER_HOST': 'unix:///private/docker.sock',
    'DOCKER_CONFIG': '/private/docker',
    'NODE_OPTIONS': '--require=/private/script.js',
    'NODE_PATH': '/private/lib',
    'NODE_TLS_REJECT_UNAUTHORIZED': '0',
    'PYTHONPATH': '/private/python',
    'HTTP_COOKIE': 'synthetic',
    'SSH_AUTH_SOCK': '/private/agent',
    'NPM_TOKEN': 'synthetic',
    'NPM_CONFIG_NODE_OPTIONS': '--require=/private/script.js',
    'npm_config_script_shell': '/private/shell',
}
BINS = {'node': '/opt/homebrew/bin/node', 'npm': '/opt/homebrew/bin/npm', 'docker': '/private/bin/docker'}


@pytest.fixture
def operator(monkeypatch, tmp_path):
    home = tmp_path.resolve()
    for key, value in {
        **PRIVATE, 'PATH': '/private/bin', 'HOME': str(home), 'TMPDIR': str(home),
        'TZ': 'Asia/Seoul', 'LANG': 'en_US.UTF-8', 'NPM_CONFIG_CACHE': '/superseded',
        'npm_config_cache': str(home / 'cache'), 'npm_config_offline': 'true',
        'NPM_CONFIG_REGISTRY': 'https://mirror.invalid/npm/', 'NODE_EXTRA_CA_CERTS': str(home / 'ca.pem'),
        'npm_config_userconfig': str(home / 'mirror.npmrc'), 'HTTPS_PROXY': 'https://proxy.invalid:9000',
        'NODE_ENV': 'development', 'NEXT_TELEMETRY_DISABLED': '0',
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv('npm_config_registry', raising=False)
    return home


def assert_web(env, node, *, runtime=True):
    assert not PRIVATE.keys() & env.keys()
    assert env['PATH'].split(os.pathsep) == [str(Path(node).parent), *os.defpath.split(os.pathsep)]
    assert env['NODE_ENV'] == 'production' and env['NEXT_TELEMETRY_DISABLED'] == '1'
    assert env['LANG'] == 'en_US.UTF-8' and env['TZ'] == 'Asia/Seoul'
    assert env['TMPDIR'] == os.environ['TMPDIR']
    if runtime:
        assert not any(k.lower().startswith('npm_') for k in env)
        assert not {'HOME', 'NODE_EXTRA_CA_CERTS', 'HTTPS_PROXY'} & env.keys()


@pytest.mark.parametrize('node', ['/usr/bin/node', '/opt/homebrew/bin/node', '/Users/example/Dev Tools/bin/node'])
def test_installer_carries_only_mirror_settings_needed_during_ci(node, operator, monkeypatch):
    calls = Mock()
    monkeypatch.setattr(deploy, 'execute', calls)
    monkeypatch.setattr(deploy, 'check_python_runtime', Mock())
    deploy.build_runtime(operator, {}, 'fake.whl', {**BINS, 'node': node})
    *python, ci, build = calls.call_args_list
    assert python and all('env' not in c.kwargs for c in python)
    assert ci.args[0] == [BINS['npm'], 'ci', '--include=dev']
    assert build.args[0] == [BINS['npm'], 'run', 'build']
    install, compile_env = ci.kwargs['env'], build.kwargs['env']
    for env in (install, compile_env):
        assert_web(env, node, runtime=False)
        assert env['npm_config_cache'] == str(operator / 'cache')
        assert env['npm_config_offline'] == 'true'
        assert env['npm_config_audit'] == 'false' and env['npm_config_update_notifier'] == 'false'
    assert install['npm_config_registry'] == 'https://mirror.invalid/npm/'
    assert install['NODE_EXTRA_CA_CERTS'] == str(operator / 'ca.pem')
    assert install['HTTPS_PROXY'] == 'https://proxy.invalid:9000'
    assert install['npm_config_userconfig'] == str(operator / 'mirror.npmrc')
    assert compile_env['npm_config_userconfig'] == os.devnull
    assert not {'NODE_EXTRA_CA_CERTS', 'HTTPS_PROXY', 'npm_config_registry'} & compile_env.keys()
    assert all(os.environ[key] == value for key, value in PRIVATE.items())


def test_node_preflight_is_filtered_and_docker_uses_original_environment(operator, monkeypatch):
    image = 'registry.invalid/grader@sha256:' + '0' * 64
    calls = Mock(side_effect=['v26.13.0', 'linux/aarch64', json.dumps({'os': 'linux', 'arch': 'arm64', 'digests': [image]})])
    monkeypatch.setattr(deploy, 'execute', calls)
    monkeypatch.setattr(deploy, 'check_platform', Mock())
    monkeypatch.setattr(deploy.shutil, 'which', lambda name: '/usr/bin/' + name)
    deploy.prerequisites({'runner_image': image})
    version, info, inspect = calls.call_args_list
    assert_web(version.kwargs['env'], '/usr/bin/node')
    assert 'env' not in info.kwargs and 'env' not in inspect.kwargs
    assert os.environ['DOCKER_HOST'] == PRIVATE['DOCKER_HOST']


def test_upgrade_next_trial_is_filtered_before_launch(operator, monkeypatch):
    start = Mock(side_effect=OSError('fake child'))
    monkeypatch.setattr(upgrade_release.subprocess, 'Popen', start)
    with pytest.raises(OSError, match='fake child'):
        upgrade_release._check_next(deploy, operator, BINS['node'])
    assert_web(start.call_args.kwargs['env'], BINS['node'])


def test_supervisor_passes_separate_envs_to_guards_without_opening_a_socket(operator, monkeypatch):
    # Use the real supervisor dispatch with no processes, listeners or installed applications.
    start = Mock()
    start.return_value.poll.return_value = 0
    monkeypatch.setattr(supervisor.subprocess, 'Popen', start)
    listener = MagicMock()
    listener.return_value.__enter__.return_value.bind.side_effect = lambda path: Path(path).touch()
    monkeypatch.setattr(supervisor.socket, 'socket', listener)
    monkeypatch.setattr(supervisor, 'terminate', Mock())
    with tempfile.TemporaryDirectory(dir='/tmp') as folder:
        root = Path(folder).resolve()
        for name in ('run', 'logs'):
            (root / name).mkdir(mode=0o700)
        (root / 'installation.json').write_text(json.dumps({'status': 'installed', 'binaries': BINS}))
        if root.stat().st_uid == 0:
            pytest.skip('Supervisor requires an unprivileged installation owner')
        assert supervisor.serve(root, {'portal': ['/fake/python'], 'web': [BINS['node']]}) == 1
    portal, web = start.call_args_list
    assert_web(web.kwargs['env'], BINS['node'])
    env = portal.kwargs['env']
    for key in ('DOCKER_HOST', 'DOCKER_CONFIG', 'AUTOGRADE_SECRET', 'HOME'):
        assert env[key] == os.environ[key]
    assert 'NODE_OPTIONS' not in env and 'PYTHONPATH' not in env
    assert '/private/bin' in env['PATH'].split(os.pathsep)


_NPM = shutil.which('npm')
_NODE = shutil.which('node')


@pytest.mark.skipif(not _NPM or not _NODE, reason='Requires Node.js and npm')
def test_offline_npm_processes_without_operator_secrets(operator, monkeypatch):
    # A local, dependency-free fixture. npm runs its real CI and build scripts
    # without installing the product or contacting the network.
    node = _NODE
    npm = _NPM
    web = operator / 'source/web'
    web.mkdir(parents=True)
    package = {'name': 'fixture', 'version': '1.0.0', 'private': True,
               'scripts': {'build': 'node verify.cjs'}}
    (web / 'package.json').write_text(json.dumps(package))
    (web / 'package-lock.json').write_text(json.dumps({'name': 'fixture', 'version': '1.0.0',
        'lockfileVersion': 3, 'packages': {'': {'name': 'fixture', 'version': '1.0.0'}}}))
    (web / 'verify.cjs').write_text(
        'const forbidden = ' + json.dumps([*PRIVATE, 'HTTPS_PROXY', 'NODE_EXTRA_CA_CERTS']) + ';\n'
        'if (forbidden.some(k => k in process.env)) process.exit(5);\n'
        'require("fs").writeFileSync("result", process.env.NODE_ENV);\n')
    monkeypatch.delenv('NODE_EXTRA_CA_CERTS')
    execute = deploy.execute

    def only_npm(argv, **kwargs):
        if argv[0] == npm:
            execute(argv, **kwargs)

    monkeypatch.setattr(deploy, 'execute', only_npm)
    monkeypatch.setattr(deploy, 'check_python_runtime', Mock())
    deploy.build_runtime(operator, {}, 'fake.whl', {'node': node, 'npm': npm})
    assert (web / 'result').read_text() == 'production'
