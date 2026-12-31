"""Deployment failure boundaries using disposable sources and owned processes.

No OS packages, services, containers, cloud machines or live data are changed.
"""
from contextlib import contextmanager
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from types import SimpleNamespace

import pytest
from test_deployment_launchers import windows_launcher  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / 'scripts/deploy'
LESSON = 'src/autograde/workshops/python_bicycle/'
sys.path.insert(0, str(SCRIPTS))
import deploy as deployment
from deployment_config import validate_profile


@pytest.fixture
def short_root():
    # The server intentionally has a short AF_UNIX address limit. macOS's
    # default pytest temp directories can already exceed that limit.
    base = Path(tempfile.gettempdir()).resolve()
    if os.name != 'nt' and Path('/tmp').exists():
        base = Path('/tmp').resolve()
    with tempfile.TemporaryDirectory(prefix='agd-', dir=base) as name:
        yield Path(name).resolve()


@pytest.fixture
def profile(short_root):
    return validate_profile({
        'schema': 'autograde.deployment.v1', 'deployment': 'institution', 'platform': 'macos',
        'installation_id': 'test-campus', 'install_dir': str(short_root / 'installed'),
        'web_url': 'https://classroom.example.edu', 'api_url': 'https://api.classroom.example.edu',
        'runner_image': 'registry.example.edu/grader/fixed@sha256:' + 'a' * 64,
        'tls_certificate': str(short_root / 'certificate.pem'), 'tls_key': str(short_root / 'key.pem'),
        'allowed_cidrs': ['192.168.50.0/24'], 'course_keys': [], 'worker_count': 4,
    })


@pytest.fixture
def source(short_root):
    source = short_root / 'source'
    source.mkdir()
    files = {
        'pyproject.toml': '[project]\nname="synthetic-deployment"\nversion="0.0.0"\n',
        'README.md': 'Synthetic deployment\n',
        'web/package-lock.json': '{}\n',
        'web/package.json': '{}\n',
        'scripts/configure_portal_ui.py': '# synthetic source\n',
        'scripts/deploy/deploy.py': '# synthetic source\n',
        'scripts/deploy/deployment_config.py': '# synthetic source\n',
        'scripts/deploy/supervisor.py': '# synthetic source\n',
        'scripts/deploy/ubuntu.sh': '#!/bin/bash\n',
        'config/nginx-autograde-portal.conf.example': '# synthetic proxy\n',
        'config/nginx-autograde-next.locations.conf.example': '# synthetic proxy\n',
    }
    for name in deployment.REQUIRED_RELEASE_FILES:
        if name.startswith(('src/', 'web/')):
            files.setdefault(name, '# synthetic source\n')
    for name, text in files.items():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    subprocess.run(['git', 'init', '--quiet', str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'add', '.'], check=True)
    return source


def _mock_install(monkeypatch):
    calls = []
    real_execute = deployment.execute
    monkeypatch.setattr(deployment, 'prerequisites', lambda _: {
        name: '/synthetic/bin/' + name for name in ('node', 'npm', 'git', 'docker', 'nginx')})
    monkeypatch.setattr(deployment, 'render_installation', lambda *args: {'pilot.csv': 'key,value\n'})
    def fake_execute(argv, **kwargs):
        if str(argv[0]) == 'git':
            return real_execute(argv, **kwargs)
        if argv[1:3] == ['-m', 'venv']:
            venv = Path(argv[3])
            python = venv / 'bin/python'
            python.parent.mkdir(parents=True, exist_ok=True)
            if not python.exists():
                python.write_text('synthetic interpreter')
                python.chmod(0o700)
            shutil.copytree(venv.parent / 'source/src/autograde', venv / 'lib/python3.12/site-packages/autograde',
                            dirs_exist_ok=True)
        if argv[1:] == ['run', 'build']:
            for name in ('node_modules/next/dist/bin/next', '.next/BUILD_ID',
                         '.next/server/app/page.js', '.next/server/app/student/page.js',
                         '.next/server/app/healthz/route.js', '.next/static/chunks/student.js',
                         '.next/static/css/main.css'):
                file = kwargs['cwd'] / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('generated')
        calls.append([str(v) for v in argv])
    monkeypatch.setattr(deployment, 'execute', fake_execute)
    return calls


def _mock_prerequisite_commands(monkeypatch, profile, node_version, *, engine='linux/x86_64', image_arch='amd64'):
    calls = []
    real_execute = deployment.execute
    binaries = {name: '/synthetic/bin/' + name for name in ('node', 'npm', 'git', 'docker', 'nginx')}
    monkeypatch.setattr(deployment, 'check_platform', lambda _: None)
    monkeypatch.setattr(deployment.shutil, 'which', binaries.get)

    def execute(argv, **kwargs):
        if argv[0] == 'git':
            return real_execute(argv, **kwargs)
        calls.append(argv)
        assert kwargs.get('capture') is True
        if argv == [binaries['node'], '--version']:
            return node_version
        if argv[:2] == [binaries['docker'], 'info']:
            assert argv[2:] == ['--format', '{{.OSType}}/{{.Architecture}}']
            return engine
        if argv[:3] == [binaries['docker'], 'image', 'inspect']:
            assert '.Architecture' in argv[-2] and argv[-1] == profile['runner_image']
            return json.dumps({'os': 'linux', 'arch': image_arch, 'digests': [profile['runner_image']]})
        pytest.fail(f'unexpected prerequisite command: {argv}')

    monkeypatch.setattr(deployment, 'execute', execute)
    return binaries, calls


def test_missing_node_atomic_runtime_includes_ubuntu_fix(monkeypatch):
    def loader(*args, **kwargs):
        return subprocess.CompletedProcess(args, 127, stderr='node: error while loading shared libraries: libatomic.so.1')
    monkeypatch.setattr(deployment.subprocess, 'run', loader)
    with pytest.raises(RuntimeError, match='libatomic1'):
        deployment.execute(['/usr/local/bin/node', '--version'], capture=True)


@pytest.mark.parametrize('module', ['ensurepip', 'venv'])
def test_incomplete_python_is_diagnosed_before_install(profile, source, monkeypatch, module):
    monkeypatch.setattr(deployment, 'check_platform', lambda profile: None)
    monkeypatch.setitem(sys.modules, module, None)
    for probe in (lambda: deployment.prerequisites(profile), lambda: deployment.install(profile, source)):
        with pytest.raises(ValueError, match=r'ensurepip.*python3-venv.*preflight'):
            probe()
        assert not Path(profile['install_dir']).exists()


def test_untagged_image_guidance_before_install(profile, monkeypatch):
    binaries, _ = _mock_prerequisite_commands(monkeypatch, profile, 'v26.13.0')
    execute = deployment.execute
    def no_image(command, **kwargs):
        if command[:3] == [binaries['docker'], 'image', 'inspect']:
            raise RuntimeError('docker failed')
        return execute(command, **kwargs)
    monkeypatch.setattr(deployment, 'execute', no_image)
    with pytest.raises(RuntimeError, match='docker image ls --digests'):
        deployment.prerequisites(profile)
    assert not Path(profile['install_dir']).exists()


@pytest.mark.parametrize('cpu,arch', [('x86_64', 'amd64'), ('amd64', 'amd64'),
                                      ('aarch64', 'arm64'), ('arm64', 'arm64')])
def test_preflight_uses_docker_architecture_without_writing_or_starting(profile, monkeypatch, capsys, tmp_path, cpu, arch):
    _, calls = _mock_prerequisite_commands(monkeypatch, profile, 'v26.13.0', engine='linux/'+cpu, image_arch=arch)
    path = tmp_path / 'trial.json'
    path.write_text(json.dumps(profile))
    assert deployment.main(['preflight', '--profile', str(path)]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response == {'ok': True, 'result': {
        'node_version': 'v26.13.0', 'runner_platform': 'linux/' + arch, 'target_platform': 'macos',
        'digest_verified': True, 'will_change': False, 'grader_executed': False, 'production_ready': False}}
    assert [args[1] for args in calls] == ['--version', 'info', 'image']
    assert not Path(profile['install_dir']).exists()


@pytest.mark.parametrize('engine,arch,expected', [
    ('windows/x86_64', 'amd64', 'Linux'),
    ('linux/invalid-private-engine', 'amd64', 'docker info'),
    ('linux/x86_64', 'arm64', 'linux/amd64'),
    ('linux/aarch64', 'amd64', 'linux/arm64'),
    ('linux/aarch64', 'invalid-private-arch', 'linux/arm64'),
    ('linux/x86_64', None, '확인 불가'), ('linux/amd64', [], '확인 불가'),
])
def test_incompatible_engine_fails_before_installation(profile, source, monkeypatch, engine, arch, expected):
    _mock_prerequisite_commands(monkeypatch, profile, 'v26.13.0', engine=engine, image_arch=arch)
    with pytest.raises(ValueError, match=expected) as exc:
        deployment.install(profile, source)
    assert 'invalid-private' not in str(exc.value)
    assert not Path(profile['install_dir']).exists()


@pytest.mark.parametrize('details', [
    'not-json', '[]', 'null', '{}',
    '{"os":"linux","arch":"amd64","digests":"private"}',
    '{"os":"linux","arch":"amd64","digests":[null,123]}',
    '{"os":"linux","arch":"amd64","digests":["old@sha256:bad"]}',
])
def test_unexpected_image_info_never_qualifies_or_leaks_raw_metadata(profile, monkeypatch, details):
    calls = iter(('linux/x86_64', details))
    monkeypatch.setattr(deployment, 'execute', lambda *args, **kwargs: next(calls))
    with pytest.raises(ValueError) as exc:
        deployment._runner_platform('docker', profile['runner_image'])
    assert 'private' not in str(exc.value)


@pytest.mark.parametrize('version', ['v24.15.0', 'v24.19.0', 'v26.0.0', 'v26.13.1'])
def test_prerequisites_accept_supported_node_and_still_check_runner(profile, monkeypatch, version):
    binaries, calls = _mock_prerequisite_commands(monkeypatch, profile, version)

    assert deployment.prerequisites(profile) == binaries
    assert any(command[:2] == [binaries['docker'], 'info'] for command in calls)
    assert any(command[:3] == [binaries['docker'], 'image', 'inspect'] for command in calls)
    assert not Path(profile['install_dir']).exists()


@pytest.mark.parametrize('version', [
    'v22.22.2', 'v24.0.0', 'v24.14.9', 'v25.8.1', 'v27.0.0',
    'v26.13.1-rc.1', 'v26.13.1+custom', 'v26', 'v026.13.1', '', 'not a version',
])
def test_prerequisites_reject_unsupported_node_before_runner_commands(profile, monkeypatch, version):
    binaries, calls = _mock_prerequisite_commands(monkeypatch, profile, version)

    with pytest.raises(ValueError, match=r'Node\.js >=24\.15\.0 <25 or >=26\.0\.0 <27'):
        deployment.prerequisites(profile)
    assert calls == [[binaries['node'], '--version']]
    assert not Path(profile['install_dir']).exists()


def test_unmanaged_existing_directory_is_preserved(profile, source, monkeypatch):
    root = Path(profile['install_dir'])
    root.mkdir()
    existing = root / 'student-submission.cpp'
    existing.write_text('student-owned original')
    monkeypatch.setattr(deployment, 'prerequisites', lambda _: pytest.fail('must reject before commands'))
    with pytest.raises(ValueError, match='existing unmanaged'):
        deployment.install(profile, source)
    assert existing.read_text() == 'student-owned original'
    assert sorted(p.name for p in root.iterdir()) == ['student-submission.cpp']


def test_installed_release_is_idempotent_and_profile_changes_are_refused(profile, source, monkeypatch):
    calls = _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    assert deployment.install(profile, source)['status'] == 'installed'
    assert any('from cryptography.fernet import Fernet; import autograde.instructor_account_web' in c for c in calls)
    assert [str(root / '.venv/bin/python'), '-I', '-c', deployment.WORKSHOP_CHECK] in calls
    assert [str(root / '.venv/bin/python'), '-I', '-c', deployment.PORTAL_CHECK, str(root / 'pilot.csv'), 'builtin-pilot'] in calls
    private = root / 'data' / 'student-private.txt'
    private.write_text('preserve')
    monkeypatch.setattr(deployment, 'prerequisites', lambda _: pytest.fail('must not reinstall dependencies'))
    assert deployment.install(profile, source)['status'] == 'already-installed'
    changed = {**profile, 'worker_count': 8}
    with pytest.raises(ValueError, match='differs'):
        deployment.install(changed, source)
    assert private.read_text() == 'preserve'
    assert json.loads((root / 'deployment.json').read_text()) == profile


def test_pending_install_keeps_target_pristine_on_repeat_and_blocked_commands(profile, source, monkeypatch, capsys):
    calls = _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    config = root.parent / 'classroom.json'
    deployment.write_json(config, profile)
    options = ['--profile', str(config)]
    install = ['install', *options, '--source-root', str(source)]
    steps = ['verify-backup', 'rehearse-restore', 'restore']
    for i, extra in enumerate((['--for-restore'], [], ['--for-restore'])):
        assert deployment.main(install + extra) == 0
        reply = json.loads(capsys.readouterr().out)['result']
        assert reply['status'] == ('installed' if i == 0 else 'already-installed')
        assert reply['restore_pending'] and not reply['started'] and reply['next_steps'] == steps
        assert 'restore_pending' in reply['message']
        if i == 0:
            calls.clear()
            saved = (root / 'installation.json').read_bytes()
            assert json.loads(saved)['status'] == 'restore-pending'
    assert deployment.main(['status', *options]) == 0
    status = json.loads(capsys.readouterr().out)['result']
    assert status['running'] is False and status['restore_pending'] and status['next_steps'] == steps
    for action in (['init-admin', '--username', 'owner', '--name', 'Owner'], ['start'], ['proxy-start'],
                   ['backup', '--destination', str(root.parent)], ['check']):
        assert deployment.main([*action, *options]) == 1
        assert 'restore_pending' in json.loads(capsys.readouterr().err)['message']
    assert not calls and saved == (root / 'installation.json').read_bytes()
    assert not (root / 'run/supervisor.lock').exists() and not list((root / 'data').iterdir())


@pytest.mark.parametrize('for_restore', [False, True])
def test_failed_install_preserves_intended_mode_through_resume(profile, source, monkeypatch, for_restore):
    _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    record = root / 'installation.json'
    with monkeypatch.context() as patch:
        def interrupted(*args):
            state = json.loads(record.read_text())
            assert state['status'] == 'preparing' and state.get('for_restore', False) is for_restore
            raise RuntimeError('interrupted build')
        patch.setattr(deployment, 'build_runtime', interrupted)
        with pytest.raises(RuntimeError, match='interrupted build'):
            deployment.install(profile, source, for_restore=for_restore)
    failed = record.read_bytes()
    assert json.loads(failed)['status'] == 'failed'
    if not for_restore:
        with pytest.raises(ValueError, match='재개'):
            deployment.install(profile, source, for_restore=True)
        assert record.read_bytes() == failed
    # An operator retry without a flag must never silently unlock the empty replacement.
    result = deployment.install(profile, source)
    assert result['status'] == 'installed' and result.get('restore_pending', False) is for_restore
    assert json.loads(record.read_text())['status'] == ('restore-pending' if for_restore else 'installed')
    assert ('init-admin' in result['next_steps']) is not for_restore


def _fail_next_build(profile, source, monkeypatch, *, for_restore=False):
    """Leave the venv and partial Next build behind, exactly where retry will find them."""
    calls = _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    for name in deployment.WEB_VENDOR_FILES:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, path)
    monkeypatch.setattr(deployment, '_web_component', lambda *args, **kwargs: [])
    settings = {'pilot.csv': 'key,value\n', 'config/nginx.conf': 'nginx\n',
                'config/nginx-next.locations.conf': 'locations\n', 'config/DNS-records.txt': 'dns\n',
                'ide/institution.json': '{}\n'}
    monkeypatch.setattr(deployment, 'render_installation', lambda *args: settings)
    execute = deployment.execute

    def interrupted(argv, **kwargs):
        if argv[1:] != ['run', 'build']:
            return execute(argv, **kwargs)
        partial = kwargs['cwd'] / '.next/partial'
        partial.parent.mkdir()
        partial.write_bytes(b'in progress')
        with pytest.raises(ValueError, match='설치가 진행 중'):
            deployment.install(profile, source)
        assert partial.read_bytes() == b'in progress'
        raise RuntimeError('Next build worker failed')

    with monkeypatch.context() as patch:
        patch.setattr(deployment, 'execute', interrupted)
        with pytest.raises(RuntimeError, match='Next build worker failed'):
            deployment.install(profile, source, for_restore=for_restore)
    assert deployment.MAINTENANCE_FD.get() is None
    assert json.loads((root / 'installation.json').read_bytes())['status'] == 'failed'
    calls.clear()
    return root, settings, calls


@pytest.mark.parametrize('for_restore', [False, True])
def test_next_retry_only_cleans_build_and_preserves_setup(profile, source, monkeypatch, for_restore):
    root, settings, calls = _fail_next_build(profile, source, monkeypatch, for_restore=for_restore)
    private = root / 'google-oauth.local.json'
    private.write_bytes(b'operator owned')
    # A real venv links to the system interpreter, and on 64-bit Linux also to lib.
    (root / '.venv/bin/python3').symlink_to(sys.executable)
    (root / '.venv/lib64').symlink_to('lib', target_is_directory=True)
    before = {name: (root / name).stat() for name in [*settings, 'deployment.json', private.name]}
    # The offline installer unpacks the same release to a fresh directory each time.
    release = source.with_name('same-release')
    deployment.copy_source(source, release)
    reply = deployment.install(profile, release)
    assert reply['status'] == 'installed' and reply.get('restore_pending', False) is for_restore
    assert not (root / 'source/web/.next/partial').exists()
    assert (root / 'source/web/.next/BUILD_ID').read_bytes() == b'generated'
    assert any(command[1:] == ['run', 'build'] for command in calls)
    assert not (root / 'run/supervisor.lock').exists() and not list((root / 'data').iterdir())
    assert private.read_bytes() == b'operator owned'
    for name, info in before.items():
        assert os.path.samestat(info, (root / name).stat())
    assert deployment.MAINTENANCE_FD.get() is None


def test_interrupted_install_waits_for_build_child_and_recovers_preparing(profile, source, monkeypatch):
    # Exercise pass_fds in execute() with an actual child, independent of the npm stand-in.
    execute = deployment.execute
    root, _, _ = _fail_next_build(profile, source, monkeypatch)
    record = root / 'installation.json'
    deployment.write_json(record, {**json.loads(record.read_bytes()), 'status': 'preparing'})
    with deployment._install_guard(root):
        fd = deployment.MAINTENANCE_FD.get()
        assert execute([sys.executable, '-ISB', '-c',
                        'import os,sys; print(os.path.samestat(os.fstat(int(sys.argv[1])), os.stat(sys.argv[2])))',
                        fd, root], capture=True) == 'True'
        with pytest.raises(ValueError, match='설치가 진행 중'):
            deployment.install(profile, source)
    assert deployment.install(profile, source)['status'] == 'installed'


def test_retry_rejects_replaced_installation_root(profile, source, monkeypatch):
    root, _, calls = _fail_next_build(profile, source, monkeypatch)
    original = root.parent / 'original'
    prerequisites = deployment.prerequisites

    def replace_directory(profile):
        root.rename(original)
        root.mkdir(mode=0o700)
        return prerequisites(profile)

    monkeypatch.setattr(deployment, 'prerequisites', replace_directory)
    with pytest.raises(ValueError, match='설치 경로가 변경'):
        deployment.install(profile, source)
    assert not calls and not list(root.iterdir())
    assert (original / 'source/web/.next/partial').read_bytes() == b'in progress'
    assert json.loads((original / 'installation.json').read_bytes())['status'] == 'failed'


@pytest.mark.parametrize('change', [
    'original', 'snapshot', 'release_id', 'pilot.csv', 'config/nginx.conf', 'ide/institution.json',
    'services/autograde.service', 'run/supervisor.lock', 'run/control.sock', 'run/nginx.pid',
    'run/upgrade.json', 'data/course.sqlite3', 'hardlink', 'link:config', 'link:source',
    'link:source/web/.next', 'link:.venv', 'link:data', 'link:run', 'source/web/.env.local',
    'source/web/.npmrc', 'file-link:.venv/bin/python', 'file-link:source/web/.next/asset',
    'file-link:.venv/pyvenv.cfg',
])
def test_next_retry_refuses_changed_or_active_install_before_writes(profile, source, monkeypatch, change):
    root, _, calls = _fail_next_build(profile, source, monkeypatch)
    record = root / 'installation.json'
    partial = root / 'source/web/.next/partial'
    if change == 'original':
        target = source / 'README.md'
    elif change == 'snapshot':
        target = root / 'source/README.md'
    elif change == 'release_id':
        target = record
        deployment.write_json(record, {**json.loads(record.read_bytes()), 'release_id': 'other'})
    elif change.startswith('link:'):
        target = root / change.removeprefix('link:')
        outside = root.parent / 'outside'
        target.rename(outside)
        target.symlink_to(outside, target_is_directory=True)
        (outside / 'sentinel').write_bytes(b'keep')
        target = outside / 'sentinel'
    elif change == 'hardlink':
        target = root / 'pilot.csv'
        os.link(target, root.parent / 'linked')
    elif change.startswith('file-link:'):
        target = root.parent / 'outside-file'
        target.write_bytes(b'keep')
        link = root / change.removeprefix('file-link:')
        link.unlink(missing_ok=True)
        link.symlink_to(target)
    else:
        target = root / change
    if change not in ('release_id', 'hardlink') and not change.startswith(('link:', 'file-link:')):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'keep')
    before = {path: path.read_bytes() for path in (record, target, partial)}
    with pytest.raises(ValueError):
        deployment.install(profile, source)
    assert not calls and deployment.MAINTENANCE_FD.get() is None
    assert {path: path.read_bytes() for path in before} == before


def test_operating_install_cannot_be_converted_to_a_restore_target(profile, source, monkeypatch):
    _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    result = deployment.install(profile, source)
    assert result['status'] == 'installed' and 'init-admin' in result['next_steps']
    data = root / 'data/student'
    data.write_bytes(b'keep')
    record = (root / 'installation.json').read_bytes()
    with pytest.raises(ValueError, match='기존 설치'):
        deployment.install(profile, source, for_restore=True)
    retry = deployment.install(profile, source)
    assert retry['status'] == 'already-installed' and not retry.get('restore_pending')
    assert data.read_bytes() == b'keep' and (root / 'installation.json').read_bytes() == record


@pytest.mark.skipif(os.name == 'nt' or os.getuid() == 0, reason='POSIX supervisor run by installation owner')
@pytest.mark.parametrize('phase', ['preparing', 'failed', 'restore-pending'])
def test_direct_supervisor_never_creates_lock_on_restore_target(profile, phase):
    from supervisor import serve
    root = Path(profile['install_dir'])
    (root / 'run').mkdir(parents=True, mode=0o700)
    deployment.write_json(root / 'installation.json', {'status': phase, 'for_restore': True})
    with pytest.raises(ValueError, match='restore_pending'):
        serve(root)
    assert not list((root / 'run').iterdir())


@pytest.mark.parametrize('arguments', [
    ['restore', '--for-restore'], ['start', '--for-restore'], ['cloud-deploy', '--for-restore'],
    ['install', '--for-restore', '--archive', 'backup.tar.gz'],
    ['install', '--for-restore', '--sha256', 'a' * 64],
    ['install', '--for-restore', '--compare-data-root', 'previous'],
    ['install', '--for-restore', '--closure-history', 'closures.json'],
    ['install', '--for-restore', '--closure-sha256', 'b' * 64],
    ['install', '--for-restore', '--confirm-access-review', 'snapshot'],
])
def test_restore_options_cannot_be_used_for_the_wrong_operation(profile, monkeypatch, capsys, arguments):
    root = Path(profile['install_dir'])
    config = root.parent / 'classroom.json'
    deployment.write_json(config, profile)
    for name in ('install', 'cloud_deploy', 'installed'):
        monkeypatch.setattr(deployment, name, lambda *_a, **_kw: pytest.fail('reject before reading a target'))
    assert deployment.main([*arguments, '--profile', str(config)]) == 1
    assert 'restore' in json.loads(capsys.readouterr().err)['message']
    assert not root.exists()


def test_windows_restore_install_forwards_one_switch(windows_launcher):
    result, forwarded = windows_launcher('-Command', 'Install', '-ForRestore', '-SourceRoot', '/opt/new kit')
    assert result.returncode == 0, result.stderr
    assert forwarded[5:] == ['install', '--profile', '/mnt/d/설정 폴더/기관.local', '--for-restore',
                             '--source-root', '/opt/new kit']


def test_windows_for_restore_invalid_on_start(windows_launcher):
    result, forwarded = windows_launcher('-Command', 'Start', '-ForRestore')
    assert result.returncode != 0 and forwarded is None and 'ForRestore' in result.stderr


def test_omit_dev_dependency_settings_do_not_break_next_build(profile, source, monkeypatch):
    monkeypatch.setenv('NODE_ENV', 'production')
    monkeypatch.setenv('npm_config_omit', 'dev')
    calls = _mock_install(monkeypatch)
    deployment.install(profile, source)
    assert [c[1:] for c in calls if Path(c[0]).name == 'npm'] == [['ci', '--include=dev'], ['run', 'build']]
    assert os.environ['NODE_ENV'] == 'production' and os.environ['npm_config_omit'] == 'dev'


@pytest.mark.parametrize('damage', [
    'source/README.md', 'source/.autograde-source-manifest.json', '.venv/bin/python',
    '.venv/lib/python3.12/site-packages/autograde/pilot_portal_cli.py',
    'source/web/node_modules/next/dist/bin/next', 'source/web/.next/BUILD_ID',
    'source/web/.next/server/app/student/page.js', 'source/web/.next/static/chunks/student.js',
    'source/web/.next/static/css/main.css',
])
def test_repeat_install_never_claims_a_damaged_copy_is_healthy(profile, source, monkeypatch, damage):
    calls = _mock_install(monkeypatch)
    deployment.install(profile, source)
    root = Path(profile['install_dir'])
    record = (root / 'installation.json').read_bytes()
    stored = root / 'data/student.txt'
    stored.write_bytes(b'preserve this work')
    broken = root / damage
    if broken.suffix in {'.css', '.js', '.py'}:
        broken.write_text('changed')
    else:
        broken.unlink()
    calls.clear()
    with pytest.raises(ValueError, match='무결성'):
        deployment.install(profile, source)
    assert not calls and (root / 'installation.json').read_bytes() == record
    assert stored.read_bytes() == b'preserve this work'
    assert not broken.exists() or broken.read_text() == 'changed'


def test_legacy_repeat_has_no_asset_hash_but_requires_build_and_preserves_cache(profile, source, monkeypatch):
    _mock_install(monkeypatch)
    deployment.install(profile, source)
    root = Path(profile['install_dir'])
    record = root / 'installation.json'
    state = json.loads(record.read_bytes())
    assert len(state.pop('web_runtime_sha256')) == 64
    cache = root / 'source/web/.next/cache'
    cache.mkdir()
    (cache / 'transient.js').write_bytes(b'changed while open')
    assert deployment.install(profile, source)['status'] == 'already-installed'
    deployment.write_json(record, state)
    assert deployment.install(profile, source)['status'] == 'already-installed'
    assert json.loads(record.read_bytes()) == state
    (root / 'source/web/.next/BUILD_ID').write_text('  ')
    with pytest.raises(ValueError, match='Next.js'):
        deployment.install(profile, source)


def test_batch_guidance_requires_the_capability_and_link_in_deployed_client_js(profile, source, monkeypatch):
    _mock_install(monkeypatch)
    deployment.install(profile, source)
    root = Path(profile['install_dir'])
    web = root / 'source/web'
    # The same prior build works for a pre-batch server. Server output,
    # CSS and caches cannot stand in for the instructor's browser assets.
    assert deployment.web_runtime_digest(root) == json.loads((root / 'installation.json').read_text())['web_runtime_sha256']
    (root / 'source/src/autograde/instructor_batch_guidance.py').touch()
    capability, route = b'results.guidance.batch', b'/submissions/guidance-batch'
    (web / '.next/server/app/page.js').write_bytes(capability + route)
    (web / '.next/static/css/main.css').write_bytes(capability + route)
    assets = web / '.next/static/chunks'
    for only in (capability, route):
        (assets / 'dashboard.js').write_bytes(only)
        with pytest.raises(ValueError, match='공통 피드백'):
            deployment.web_runtime_digest(root)
    # Split chunks are valid; neither a hash nor a generated file name is pinned.
    (assets / 'dashboard.js').write_bytes(capability)
    (assets / 'links.js').write_bytes(route)
    assert len(deployment.web_runtime_digest(root)) == 64


def test_followup_requires_its_own_browser_capability_and_link_after_batch(profile, source, monkeypatch):
    _mock_install(monkeypatch)
    deployment.install(profile, source)
    root = Path(profile['install_dir'])
    build = root / 'source/web/.next'
    assets = build / 'static/chunks'
    (root / 'source/src/autograde/instructor_batch_guidance.py').touch()
    (assets / 'batch.js').write_bytes(b'results.guidance.batch /submissions/guidance-batch')
    assert len(deployment.web_runtime_digest(root)) == 64
    (root / 'source/src/autograde/instructor_guidance_followup.py').touch()
    capability, route = b'results.guidance.followup', b'/submissions/guidance-followup'
    unavailable = b'followup_unavailable'
    (build / 'server/app/page.js').write_bytes(capability + route + unavailable)
    (build / 'static/css/main.css').write_bytes(capability + route + unavailable)
    for partial in (b'prior client', capability + route, capability + unavailable, route + unavailable):
        (assets / 'dashboard.js').write_bytes(partial)
        with pytest.raises(ValueError, match='피드백 이후 변화'):
            deployment.web_runtime_digest(root)
    (assets / 'links.js').write_bytes(capability)
    assert len(deployment.web_runtime_digest(root)) == 64
    (assets / 'batch.js').unlink()
    with pytest.raises(ValueError, match='공통 피드백'):
        deployment.web_runtime_digest(root)


@pytest.mark.skipif(os.name == 'nt', reason='Native Windows launches the installer inside Ubuntu')
@pytest.mark.parametrize('relative', ['.next/static', '.next/server/app', 'node_modules/next/dist/bin/next'])
def test_repeat_install_rejects_linked_assets_even_when_the_bytes_match(profile, source, monkeypatch, relative):
    calls = _mock_install(monkeypatch)
    deployment.install(profile, source)
    root = Path(profile['install_dir'])
    path = root / 'source/web' / relative
    outside = root.parent / 'other-site'
    path.rename(outside)
    path.symlink_to(outside, target_is_directory=outside.is_dir())
    calls.clear()
    with pytest.raises(ValueError, match='Next.js'):
        deployment.install(profile, source)
    assert not calls and outside.exists() and path.is_symlink()


@pytest.mark.parametrize('server,extras', [(None, ''), ('builtin-pilot', ''), ('uvicorn-asgi', '[server]')])
def test_only_asgi_installs_server_extra_before_validating_portal(profile, source, monkeypatch, server, extras):
    if server is not None:
        profile['http_server'] = server
    calls = _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    assert deployment.install(profile, source)['status'] == 'installed'
    py = str(root / '.venv/bin/python')
    install = [py, '-m', 'pip', 'install', str(root / 'source') + extras]
    check = [py, '-I', '-c', deployment.PORTAL_CHECK, str(root / 'pilot.csv'), server or 'builtin-pilot']
    assert calls.index(install) < calls.index([py, '-m', 'pip', 'check']) < calls.index(check)
    unit = (root / 'services/autograde.service').read_text()
    launch = plistlib.loads((root / 'services/autograde.plist').read_bytes())
    if server == 'uvicorn-asgi':
        assert 'KillMode=mixed\n' in unit and 'TimeoutStopSec=95\n' in unit
        assert launch['ExitTimeOut'] == 95
    else:
        assert 'KillMode=control-group\n' in unit and 'TimeoutStopSec=45\n' in unit
        assert 'ExitTimeOut' not in launch


@pytest.mark.skipif(os.name == 'nt', reason='POSIX supervisor')
@pytest.mark.parametrize('enabled', [True, False])
def test_candidate_rubric_install_plan_and_drift_checks(profile, enabled, monkeypatch, capsys):
    from supervisor import installed_http_server
    profile['instructor_rubric_web_enabled'] = enabled
    root = Path(profile['install_dir'])
    root.mkdir()
    path = root / 'deployment.json'
    deployment.write_json(path, profile)
    assert deployment.main(['plan', '--profile', str(path)]) == 0
    assert json.loads(capsys.readouterr().out)['result']['instructor_rubric_web_enabled'] is enabled
    csv = root / 'pilot.csv'
    csv.write_text(deployment.render_installation(profile, ROOT, root)['pilot.csv'])
    assert installed_http_server(root) == 'builtin-pilot'
    calls = []
    monkeypatch.setattr(deployment, 'execute', lambda args: calls.append(args))
    deployment.check_portal_runtime(root, profile)
    [command] = calls
    assert ('--rubric' in command) is enabled

    def check():
        return subprocess.run([sys.executable, *command[2:]], env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')},
                              capture_output=True, text=True, timeout=10)

    result = check()
    assert result.returncode == 0, result.stderr
    csv.write_text(deployment.render_installation(
        dict(profile, instructor_rubric_web_enabled=not enabled), ROOT, root)['pilot.csv'])
    with pytest.raises(ValueError, match='instructor_rubric_web_enabled mismatch'):
        installed_http_server(root)
    assert 'instructor_rubric_web_enabled mismatch' in check().stderr


def test_candidate_refuses_installing_profile_on_older_source(profile, source):
    profile['instructor_rubric_web_enabled'] = True
    with pytest.raises(ValueError, match='루브릭'):
        deployment.install(profile, source)
    assert not Path(profile['install_dir']).exists()


@pytest.mark.parametrize('missing', sorted(deployment.RUBRIC_RUNTIME_FILES | {deployment.INSTALLATION_PROFILE}))
def test_rubric_profile_rejects_partial_modules_before_release_selection(profile, missing):
    profile['instructor_rubric_web_enabled'] = True
    manifest = dict.fromkeys(deployment.RUBRIC_RUNTIME_FILES | {deployment.INSTALLATION_PROFILE}, 'digest')
    assert deployment.release_id(profile, manifest).startswith(profile['installation_id'] + '-')
    manifest.pop(missing)
    with pytest.raises(ValueError, match='루브릭') as error:
        deployment.release_id(profile, manifest)
    assert missing in str(error.value)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX instructor portal')
@pytest.mark.parametrize('enabled', [True, False])
def test_release_switch_probe_reads_rubric_choice_without_an_extra_flag(profile, enabled, monkeypatch):
    import upgrade_release

    root = Path(profile['install_dir'])
    profile.update(http_server='uvicorn-asgi', instructor_assignment_languages='python',
                   instructor_rubric_web_enabled=enabled)
    for name in ('node_modules/next/dist/bin/next', '.next/BUILD_ID'):
        target = root / 'source/web' / name
        target.parent.mkdir(parents=True)
        target.write_text('fixture')
    deployment.write_json(root / 'deployment.json', profile)
    path = root / 'pilot.csv'
    path.write_text(deployment.render_installation(profile, ROOT, root)['pilot.csv'])
    calls = []
    monkeypatch.setattr(deployment, 'execute', lambda command, **kwargs: calls.append(command))
    monkeypatch.setattr(deployment, 'web_runtime_digest', lambda root: 'fixture')
    monkeypatch.setattr(upgrade_release, '_check_next', lambda *_: None)
    upgrade_release._runtime_check(deployment, root, profile, {'node': 'node'})
    [probe] = [call for call in calls if deployment.PORTAL_CHECK in call]
    assert probe[-2:] == [path, profile['http_server']]

    def check():
        return subprocess.run([sys.executable, *probe[2:]], env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')},
                              capture_output=True, text=True, timeout=10)

    result = check()
    assert result.returncode == 0, result.stderr
    path.write_text(deployment.render_installation(
        dict(profile, instructor_rubric_web_enabled=not enabled), ROOT, root)['pilot.csv'])
    assert 'instructor_rubric_web_enabled mismatch' in check().stderr


def test_candidate_install_keeps_rubric_choice_across_repeat_install(profile, source, monkeypatch):
    from supervisor import installed_http_server
    profile['instructor_rubric_web_enabled'] = True
    for name in deployment.RUBRIC_RUNTIME_FILES | {deployment.INSTALLATION_PROFILE}:
        shutil.copyfile(ROOT / name, source / name)
    subprocess.run(['git', '-C', str(source), 'add', '.'], check=True)
    renderer = deployment.render_installation
    calls = _mock_install(monkeypatch)
    # The minimal source fixture has no complete proxy templates.
    monkeypatch.setattr(deployment, 'render_installation', lambda config, _, path: renderer(config, ROOT, path))
    root = Path(profile['install_dir'])
    assert deployment.install(profile, source)['status'] == 'installed'
    assert installed_http_server(root) == 'builtin-pilot'
    assert (root / 'source' / deployment.INSTALLATION_PROFILE).is_file()
    assert any(call[-1] == '--rubric' and deployment.PORTAL_CHECK in call for call in calls)
    assert deployment.install(profile, source)['status'] == 'already-installed'
    with pytest.raises(ValueError, match='differs'):
        deployment.install(dict(profile, instructor_rubric_web_enabled=False), source)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX supervisor')
@pytest.mark.parametrize('selected,changed', [('uvicorn-asgi', 'builtin-pilot'), ('builtin-pilot', 'uvicorn-asgi')])
def test_installed_supervisor_and_start_preflight_refuse_changed_transport(profile, selected, changed):
    from supervisor import installed_http_server
    profile['http_server'] = selected
    root = Path(profile['install_dir'])
    root.mkdir()
    (root / 'deployment.json').write_text(json.dumps(profile))
    path = root / 'pilot.csv'
    csv = deployment.render_installation(profile, ROOT, root)['pilot.csv']
    path.write_text(csv)
    assert installed_http_server(root) == selected
    path.write_text(csv.replace('http_server,' + selected, 'http_server,' + changed))
    with pytest.raises(ValueError, match='http_server mismatch'):
        installed_http_server(root)
    result = subprocess.run([sys.executable, '-c', deployment.PORTAL_CHECK, str(path), selected],
                            env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')},
                            capture_output=True, text=True, timeout=10)
    assert result.returncode != 0 and 'http_server mismatch' in result.stderr
    assert not (root / 'data').exists()


@pytest.mark.skipif(os.name == 'nt', reason='POSIX supervisor')
def test_draining_workers_keep_start_and_backup_blocked_when_control_socket_closes(profile, monkeypatch, capsys):
    import fcntl
    root = Path(profile['install_dir'])
    (root / 'run').mkdir(parents=True, mode=0o700)
    path = root / 'deployment.json'
    path.write_text(json.dumps(profile))
    (root / 'installation.json').write_text(json.dumps({'status': 'installed'}))
    monkeypatch.setattr(deployment, 'check_platform', lambda _: None)
    monkeypatch.setattr(deployment, 'execute', lambda *_: pytest.fail('no backup process before drain completes'))
    with open(root / 'run/supervisor.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert deployment.status(root) == {'running': True, 'control_unavailable': True}
        with pytest.raises(RuntimeError, match='supervisor lock'):
            deployment.start(profile, root, {})
        assert deployment.main(['backup', '--profile', str(path), '--destination', str(root.parent / 'backup')]) == 1
        assert 'stop the application' in capsys.readouterr().err
    assert deployment.status(root) == {'running': False}


@pytest.fixture
def stopped_installation(profile, monkeypatch):
    root = Path(profile['install_dir'])
    (root / 'data').mkdir(parents=True)
    (root / 'deployment.json').write_text(json.dumps(profile))
    (root / 'installation.json').write_text(json.dumps({'status': 'installed', 'release_id': 'trial'}))
    monkeypatch.setattr(deployment, 'status', lambda _: {'running': False})
    return root


@pytest.fixture
def replacement(profile, stopped_installation, monkeypatch, request):
    """Offline source backup and a never-started installation at the same address on disk."""
    from autograde.closure_history import issue_history
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import create_snapshot
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths
    root = stopped_installation
    (root / 'run').mkdir(mode=0o700)
    (root / 'source/config').mkdir(parents=True)
    for template in ('nginx-autograde-next.locations.conf.example', 'nginx-autograde-portal.conf.example'):
        shutil.copyfile(ROOT / 'config' / template, root / 'source/config' / template)
    paths = AppPaths(root / 'data').ensure()
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    paths.platform_auth_secret.write_bytes(b'h' * 32)
    source = dict(profile, course_keys=['come2201', 'not-present'], web_url='https://previous.example.edu',
                  worker_count=2)
    if getattr(request, 'param', False):
        from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
        from autograde.platform_bundle import BundleStore
        from autograde.rubric_assessment import SubmissionEvidenceSource
        from autograde.rubric_catalog import open_web_catalog
        source['instructor_rubric_web_enabled'] = True
        open_web_catalog(paths, InstructorAssignmentCatalog(state), paths.platform_auth_secret.read_bytes(),
                         evidence_source=SubmissionEvidenceSource(state, BundleStore(paths.bundles)))
    (root / 'pilot.csv').write_text(deployment.render_installation(source, ROOT, root)['pilot.csv'])
    directory = root.parent / 'backup'
    directory.mkdir(mode=0o700)
    history, proof = issue_history(paths)
    (directory / 'closures.json').write_bytes(history)
    receipt = create_snapshot(paths, directory, config=root / 'pilot.csv', release_id='trial')
    paths.root.rename(root.parent / 'previous')
    paths.root.mkdir(mode=0o700)
    csv = deployment.render_installation(profile, ROOT, root)['pilot.csv']
    (root / 'pilot.csv').write_text(csv)
    monkeypatch.setattr(deployment, 'check_platform', lambda _: None)
    # Run the installer's exact isolated child code with this test package.
    real = deployment.execute
    def run(command, **options):
        assert command[:4] == [root / '.venv/bin/python', '-I', '-c', deployment.RESTORE_INSTALLATION]
        code = f'import sys; sys.path.insert(0, {str(ROOT / "src")!r})\n' + command[3]
        return real([sys.executable, '-I', '-c', code, command[4]], **options)
    monkeypatch.setattr(deployment, 'execute', run)
    return SimpleNamespace(root=root, fresh=csv, receipt=receipt,
        args=['restore', '--profile', str(root / 'deployment.json'), '--archive', receipt['archive'],
              '--sha256', receipt['sha256']],
        previous=['--compare-data-root', str(root.parent / 'previous')],
        closure=['--closure-history', str(directory / 'closures.json'), '--closure-sha256', proof['sha256']])


def _mark_restore_pending(root):
    metadata = root / 'installation.json'
    original = json.loads(metadata.read_text())
    deployment.write_json(metadata, dict(original, status='restore-pending', for_restore=True))
    return metadata, original


def test_only_successful_verified_restore_unlocks_a_pending_install(replacement, profile, capsys):
    r = replacement
    metadata, original = _mark_restore_pending(r.root)
    pending = metadata.read_bytes()
    assert deployment.main(r.args[:-1] + ['0' * 64] + r.previous) == 1
    assert 'backup_digest_mismatch' in json.loads(capsys.readouterr().err)['message']
    assert metadata.read_bytes() == pending and not list((r.root / 'data').iterdir())
    assert not (r.root / 'run/supervisor.lock').exists()
    with pytest.raises(ValueError, match='restore_pending'):
        deployment.installed(profile)
    assert deployment.main(r.args + r.previous) == 0
    restored = json.loads(capsys.readouterr().out)['result']
    assert restored['restored'] and not restored['started']
    assert restored['snapshot_id'] == r.receipt['snapshot_id'] and (r.root / 'data/state.sqlite3').is_file()
    assert json.loads(metadata.read_text()) == original
    assert deployment.installed(profile) == (r.root, original)
    assert deployment.main(['status', '--profile', str(r.root / 'deployment.json')]) == 0
    assert json.loads(capsys.readouterr().out)['result'] == {'running': False}


@pytest.mark.parametrize('restored,release', [(False, 'trial'), (True, 'other')])
def test_pending_restore_rejects_incomplete_child_confirmation(replacement, monkeypatch, capsys, restored, release):
    r = replacement
    metadata, _ = _mark_restore_pending(r.root)
    saved = metadata.read_bytes()
    reply = {'ok': True, 'result': {'restored': restored, 'release_id': release}}
    monkeypatch.setattr(deployment, 'execute', lambda *a, **kw: json.dumps(reply))
    assert deployment.main(r.args + r.previous) == 1
    assert '복원 결과' in json.loads(capsys.readouterr().err)['message']
    assert metadata.read_bytes() == saved and not (r.root / 'run/supervisor.lock').exists()


def test_pending_restore_state_write_failure_keeps_restored_data_locked(replacement, profile, monkeypatch, capsys):
    r = replacement
    metadata, _ = _mark_restore_pending(r.root)
    saved = metadata.read_bytes()

    def fail_write(path, content):
        assert path == metadata and content['status'] == 'installed'
        raise OSError(errno.ENOSPC, 'disk full')

    monkeypatch.setattr(deployment, 'write_json', fail_write)
    assert deployment.main(r.args + r.previous) == 1
    assert '데이터' in json.loads(capsys.readouterr().err)['message']
    assert (r.root / 'data/state.sqlite3').is_file() and metadata.read_bytes() == saved
    assert not (r.root / 'run/supervisor.lock').exists()
    with pytest.raises(ValueError, match='restore_pending'):
        deployment.installed(profile)


@pytest.mark.parametrize('comparison', ['previous', 'closure'])
def test_restore_reuses_only_active_scoped_courses_and_keeps_new_server(replacement, capsys, comparison):
    from autograde.pilot_config import load_pilot_config
    r = replacement
    args = r.args + getattr(r, comparison)
    if comparison == 'closure':
        args += ['--confirm-access-review', r.receipt['snapshot_id']]
    assert deployment.main(args) == 0
    result = json.loads(capsys.readouterr().out)['result']
    assert result['restored'] and not result['started'] and result['restored_course_count'] == 1
    assert result['access_review_required'] is (comparison == 'closure')
    assert result['access_review_confirmed'] is (comparison == 'closure')
    assert result['checks']['identity_history_compared'] is (comparison == 'previous')
    assert ('warning' in result) is (comparison == 'closure')
    assert result['release_id'] == 'trial' and result['snapshot_id'] == r.receipt['snapshot_id']
    current = load_pilot_config(r.root / 'pilot.csv').values
    assert current['instructor_next_course_keys'] == ('come2201',) and current['instructor_next_results_enabled']
    assert current['web_public_base_url'] == 'https://classroom.example.edu'
    assert current['bundle_worker_count'] == 4
    assert 'previous.example.edu' in Path(result['configuration'], 'pilot.csv').read_text()
    assert (r.root / 'data/state.sqlite3').exists()
    assert deployment.main(args) == 1
    assert '새 서버' in capsys.readouterr().err


def test_replacement_requires_review_only_after_digest_and_history_checks(replacement, capsys):
    r = replacement
    for args, code in [
        (r.args[:-1] + ['0' * 64] + r.closure, 'backup_digest_mismatch'),
        (r.args + r.closure[:-1] + ['0' * 64], 'closure_digest_mismatch'),
        (r.args + r.closure, 'access_review_required'),
        (r.args + r.closure + ['--confirm-access-review', 'private-value'], 'access_review_mismatch'),
        (r.args + r.previous + ['--confirm-access-review', r.receipt['snapshot_id']], 'access_review_arguments'),
    ]:
        assert deployment.main(args) == 1
        message = json.loads(capsys.readouterr().err)['message']
        assert code in message and 'private-value' not in message
        assert not any((r.root / 'data').iterdir())
        assert (r.root / 'pilot.csv').read_text() == r.fresh
        assert not (r.root / 'run/supervisor.lock').exists()
        assert not list(r.root.glob('data.restored-config-*'))


def test_restore_does_not_enlarge_explicit_replacement_portal_scope(replacement, profile, capsys):
    from autograde.pilot_config import load_pilot_config
    r = replacement
    profile['course_keys'] = ['come3105']
    deployment.write_json(r.root / 'deployment.json', profile)
    (r.root / 'pilot.csv').write_text(deployment.render_installation(profile, ROOT, r.root)['pilot.csv'])
    assert deployment.main(r.args + r.previous) == 0
    assert json.loads(capsys.readouterr().out)['result']['restored_course_count'] == 0
    current = load_pilot_config(r.root / 'pilot.csv').values
    assert not current['instructor_next_course_keys'] and not current['instructor_next_results_enabled']


@pytest.mark.parametrize('replacement', [True], indirect=True)
def test_restore_respects_new_server_rubric_option(replacement, profile, capsys):
    from supervisor import installed_http_server
    r = replacement
    profile['instructor_rubric_web_enabled'] = True
    deployment.write_json(r.root / 'deployment.json', profile)
    (r.root / 'pilot.csv').write_text(deployment.render_installation(profile, ROOT, r.root)['pilot.csv'])
    assert deployment.main(r.args + r.previous) == 0, capsys.readouterr().err
    assert (r.root / 'data/rubric-catalog.sqlite3').is_file()
    assert json.loads(capsys.readouterr().out)['result']['checks']['rubric_history_compared']
    assert installed_http_server(r.root) == 'builtin-pilot'
    assert 'instructor_rubric_web_enabled,true' in (r.root / 'pilot.csv').read_text()


@pytest.mark.parametrize(('replacement', 'enabled'), [(True, False), (False, True)], indirect=['replacement'])
@pytest.mark.parametrize('comparison', ['previous', 'closure'])
def test_restore_refuses_rubric_drift_in_either_direction(replacement, enabled, comparison, profile, capsys):
    r = replacement
    profile['instructor_rubric_web_enabled'] = enabled
    deployment.write_json(r.root / 'deployment.json', profile)
    expected = deployment.render_installation(profile, ROOT, r.root)['pilot.csv']
    (r.root / 'pilot.csv').write_text(expected)
    args = r.args + getattr(r, comparison)
    if comparison == 'closure':
        args += ['--confirm-access-review', r.receipt['snapshot_id']]
    assert deployment.main(args) == 1
    message = json.loads(capsys.readouterr().err)['message']
    assert 'restore_config_changed' in message and '루브릭' in message
    assert (r.root / 'pilot.csv').read_text() == expected
    assert not any((r.root / 'data').iterdir()) and not list(r.root.glob('data.restored-config-*'))
    assert not (r.root / 'run/supervisor.lock').exists()


def test_restore_prevents_concurrent_administrator_setup_and_start(replacement, monkeypatch, capsys):
    from supervisor import supervisor_busy
    r = replacement
    def in_progress(*args, **kwargs):
        assert supervisor_busy(r.root)
        assert deployment.main(['init-admin', '--profile', str(r.root / 'deployment.json'),
                                '--username', 'owner', '--name', 'Owner']) == 1
        assert '진행 중' in capsys.readouterr().err
        return json.dumps({'ok': False, 'code': 'restore_failed', 'message': 'test'})
    monkeypatch.setattr(deployment, 'execute', in_progress)
    assert deployment.main(r.args + r.previous) == 1
    assert not supervisor_busy(r.root) and not (r.root / 'run/supervisor.lock').exists()


@pytest.mark.parametrize('case', ['no-comparison', 'missing-proof', 'two-comparisons', 'bad-release', 'bad-digest',
                                  'booted', 'account', 'changed-csv', 'linked-data', 'linked-archive', 'linked-run'])
def test_restore_refuses_used_or_unverified_replacement_without_writing_data(replacement, monkeypatch, capsys, case):
    r = replacement
    target = r.root / 'data'
    pilot = r.root / 'pilot.csv'
    comparison = r.previous
    if case == 'no-comparison':
        comparison = []
    elif case == 'missing-proof':
        comparison = r.closure[:2]
    elif case == 'two-comparisons':
        comparison = r.previous + r.closure
    elif case == 'bad-release':
        deployment.write_json(r.root / 'installation.json', dict(status='installed', release_id='other'))
    elif case == 'bad-digest':
        r.args[-1] = 'a' * 64
    elif case == 'booted':
        (r.root / 'run/supervisor.lock').touch()
    elif case == 'account':
        (target / 'instructor-identities.sqlite3').write_bytes(b'preserve')
    elif case == 'changed-csv':
        pilot.write_text(r.fresh + '\n')
    elif case == 'linked-archive':
        link = r.root.parent / 'alias'
        link.symlink_to(r.receipt['archive'])
        r.args[4] = str(link)
    else:
        path = target if case == 'linked-data' else r.root / 'run'
        path.rename(r.root.parent / 'unrelated')
        path.symlink_to(r.root.parent / 'unrelated', target_is_directory=True)
    saved = pilot.read_bytes()
    if case not in {'bad-release', 'bad-digest'}:
        monkeypatch.setattr(deployment, 'execute', lambda *a, **kw: pytest.fail('must refuse before launch'))
    assert deployment.main(r.args + comparison) == 1
    message = json.loads(capsys.readouterr().err)['message']
    if case == 'bad-release':
        assert 'restore_release_mismatch' in message
    if case == 'bad-digest':
        assert 'backup_digest_mismatch' in message
    assert pilot.read_bytes() == saved
    assert not list(r.root.glob('data.restored-config-*'))
    if case == 'account':
        assert (target / 'instructor-identities.sqlite3').read_bytes() == b'preserve'
    else:
        assert not list(target.iterdir())


def test_restore_scope_write_failure_rolls_back_and_preserves_new_install(replacement, monkeypatch):
    from autograde.deployment_backup import restore_snapshot
    r = replacement
    def fail(source, destination):
        assert destination == r.root / 'pilot.csv'
        raise OSError('synthetic failure')
    replace = os.replace
    monkeypatch.setattr(os, 'replace', lambda a, b: fail(a, b) if b == r.root / 'pilot.csv' else replace(a, b))
    with pytest.raises(OSError, match='synthetic failure'):
        restore_snapshot(r.receipt['archive'], r.root / 'data', installation_release='trial',
                         compare_data_root=r.previous[-1], sha256=r.receipt['sha256'])
    assert (r.root / 'pilot.csv').read_text() == r.fresh
    assert not list((r.root / 'data').iterdir())
    assert not list(r.root.glob('data.restored-config-*'))


@pytest.mark.parametrize('case', [
    'missing', 'file', 'data', 'inside-data',
    pytest.param('link', marks=pytest.mark.skipif(os.name == 'nt', reason='POSIX links')),
    pytest.param('linked-parent', marks=pytest.mark.skipif(os.name == 'nt', reason='POSIX links')),
])
def test_backup_invalid_destination_explains_fix_before_launch(stopped_installation, monkeypatch, capsys, case):
    root = stopped_installation
    dest = root.parent / 'backup'
    if case == 'file':
        dest.write_text('keep')
    elif case in {'data', 'inside-data'}:
        dest = root / 'data'
        if case == 'inside-data':
            dest /= 'archive'
            dest.mkdir()
    elif case in {'link', 'linked-parent'}:
        real = root.parent / 'external'
        real.mkdir()
        dest.symlink_to(real, target_is_directory=True)
        if case == 'linked-parent':
            (real / 'archive').mkdir()
            dest /= 'archive'
    monkeypatch.setattr(deployment, 'execute', lambda *a, **kw: pytest.fail('backup must not start'))
    assert deployment.main(['backup', '--profile', str(root / 'deployment.json'), '--destination', str(dest)]) == 1
    output = capsys.readouterr()
    error = json.loads(output.err)
    assert not output.out and error['ok'] is False and error['error'] == 'ValueError'
    assert '--destination' in error['message'] and '데이터 폴더 밖' in error['message']
    if case == 'missing':
        assert not dest.exists()
    elif case == 'file':
        assert dest.read_text() == 'keep'
    else:
        assert not list(dest.iterdir())


def test_rejected_backup_destination_clears_old_green_without_opening_a_new_archive(
        stopped_installation, monkeypatch, capsys):
    from autograde.backup_health import read_marker
    from autograde.deployment_backup import record_backup_status

    root = stopped_installation
    data = root / 'data'
    record_backup_status(data, 'verified', snapshot_id='previous', verified_closures='empty')
    previous = read_marker(data)['last_success_at']
    monkeypatch.setattr(deployment, 'execute', lambda *a, **kw: pytest.fail('backup must not start'))
    assert deployment.main(['backup', '--profile', str(root / 'deployment.json'),
                            '--destination', str(root.parent / 'missing')]) == 1
    assert '--destination' in capsys.readouterr().err
    state = read_marker(data)
    assert state['status'] == 'failed' and state['last_success_at'] == previous
    assert state['error_code'] == 'backup_destination'
    assert not (root.parent / 'missing').exists()


@pytest.mark.parametrize('kind', ['symlink', 'linked-directory', 'hardlink', 'busy'])
def test_rejected_backup_leaves_shared_or_active_state_untouched(stopped_installation, kind):
    root = stopped_installation
    source = root.parent / 'private'
    source.mkdir()
    directory = root / 'data/.operations'
    target = directory / 'backup-status.json'
    original = source / 'backup-status.json'
    sample = b'{"status":"verified"}'
    original.write_bytes(sample)
    if kind == 'linked-directory':
        directory.symlink_to(source, target_is_directory=True)
    else:
        directory.mkdir()
        if kind == 'symlink':
            target.symlink_to(original)
        elif kind == 'hardlink':
            os.link(original, target)
        else:
            target.write_bytes(b'{"status":"running"}')
    before = target.lstat()
    deployment._backup_precheck_failed(root, 'backup_destination')
    assert original.read_bytes() == sample and os.path.samestat(before, target.lstat())


def test_backup_emits_one_receipt_with_restore_digest(stopped_installation, monkeypatch, capsys):
    root = stopped_installation
    dest = root.parent / '학기 백업'
    dest.mkdir()
    receipt = {'archive': str(dest / 'trial.tar.gz'), 'sha256': 'a' * 64,
               'snapshot_id': 'trial-snapshot', 'files': 5, 'databases': 2, 'size_bytes': 1024}
    calls = []

    def execute(argv, *, capture, timeout):
        assert capture is True and timeout == 7200
        calls.append(argv)
        return json.dumps({'ok': True, 'result': receipt})

    monkeypatch.setattr(deployment, 'execute', execute)
    assert deployment.main(['backup', '--profile', str(root / 'deployment.json'), '--destination', str(dest)]) == 0
    assert len(calls) == 1
    assert calls[0][:4] == [root / '.venv/bin/python', '-I', '-c', deployment.BACKUP_INSTALLATION]
    assert json.loads(calls[0][4]) == dict(root=str(root), destination=str(dest), release_id='trial', rubrics=False)
    output = capsys.readouterr()
    assert not output.err
    assert json.loads(output.out) == {'ok': True, 'result': {**receipt, 'backup': 'completed'}}


@pytest.mark.parametrize('case', ['off', 'on', 'data_root', 'invalid', 'missing', 'legacy', 'explicit-off', 'enabled'])
def test_managed_backup_checks_profile_before_touching_course_files(
        profile, stopped_installation, monkeypatch, capsys, case):
    from autograde.backup_health import read_marker
    from autograde.course_admin import CourseAdminService
    from autograde.deployment_backup import record_backup_status, verify_snapshot
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    root = stopped_installation
    if case in ('off', 'missing', 'enabled'):
        profile['instructor_rubric_web_enabled'] = True
    elif case == 'explicit-off':
        profile['instructor_rubric_web_enabled'] = False
    (root / 'deployment.json').write_text(json.dumps(profile))
    paths = AppPaths(root / 'data').ensure()
    state = PlatformStateStore(paths.database)
    CourseAdminService(state)
    paths.platform_auth_secret.write_bytes(b'h' * 32)
    # A changed Next.js course selection after installation is permitted.
    csv = deployment.render_installation(dict(profile, course_keys=['come2201']), ROOT, root)['pilot.csv']
    if case == 'off':
        csv = csv.replace('instructor_rubric_web_enabled,true\n', '')
    if case == 'on':
        csv += 'instructor_rubric_web_enabled,true\n'
    if case == 'data_root':
        csv = csv.replace('data_root,data\n', 'data_root,other\n')
    if case == 'invalid':
        csv += 'secret-never-print-this,private\n'
    (root / 'pilot.csv').write_text(csv)
    if case in ('on', 'off', 'enabled'):
        from autograde.instructor_assignment_catalog import InstructorAssignmentCatalog
        from autograde.platform_bundle import BundleStore
        from autograde.rubric_assessment import SubmissionEvidenceSource
        from autograde.rubric_catalog import open_web_catalog
        open_web_catalog(paths, InstructorAssignmentCatalog(state), paths.platform_auth_secret.read_bytes(),
                         evidence_source=SubmissionEvidenceSource(state, BundleStore(paths.bundles)))
    record_backup_status(paths.root, 'verified', snapshot_id='previous', verified_closures='empty')
    last = read_marker(paths.root)['last_success_at']
    dest = root.parent / 'previous-backups'
    dest.mkdir(mode=0o700)
    real = deployment.execute

    def run(command, **options):
        assert command[:4] == [root / '.venv/bin/python', '-I', '-c', deployment.BACKUP_INSTALLATION]
        code = f'import sys; sys.path.insert(0, {str(ROOT / "src")!r})\n' + command[3]
        return real([sys.executable, '-IB', '-c', code, command[4]], **options)

    monkeypatch.setattr(deployment, 'execute', run)
    status = deployment.main(['backup', '--profile', str(root / 'deployment.json'), '--destination', str(dest)])
    output = capsys.readouterr()
    if case in ('legacy', 'explicit-off', 'enabled'):
        assert status == 0 and not output.err
        receipt = json.loads(output.out)['result']
        assert receipt['backup'] == 'completed'
        checked = verify_snapshot(receipt['archive'], sha256=receipt['sha256'])
        assert ('rubric_versions' in checked['checks']) == (case == 'enabled')
        assert read_marker(paths.root)['status'] == 'verified'
    else:
        code = {'invalid': 'backup_config_invalid', 'missing': 'rubric_catalog_missing'}.get(case, 'backup_config_changed')
        assert status == 1 and not output.out and code in json.loads(output.err)['message']
        assert 'secret-never-print-this' not in output.err
        assert not list(dest.iterdir()) and not (root / 'other').exists()
        marker = read_marker(paths.root)
        assert marker['status'] == 'failed' and marker['last_success_at'] == last
        assert marker['error_code'] == code


@pytest.mark.parametrize('error', ['not-json', 'x' * 70000, '{"ok":false,"code":"not-allowed","message":"private"}',
                                   '{"ok":false,"code":"rubric_history_invalid","message":"private"}'])
def test_managed_backup_does_not_disclose_child_errors(stopped_installation, monkeypatch, capsys, error):
    root = stopped_installation
    dest = root.parent / 'backup'
    dest.mkdir()
    monkeypatch.setattr(deployment, 'execute', lambda *a, **kw: error)
    assert deployment.main(['backup', '--profile', str(root / 'deployment.json'), '--destination', str(dest)]) == 1
    output = capsys.readouterr()
    assert not output.out and len(output.err) < 512 and 'private' not in output.err
    code = 'rubric_history_invalid' if 'rubric_history_invalid' in error else 'backup_failed'
    assert json.loads(output.err)['message'].startswith(code + ' · ')


def test_missing_new_instructor_dependency_fails_install_before_web_build(profile, source, monkeypatch):
    calls = _mock_install(monkeypatch)
    default_execute = deployment.execute

    def fail_import(argv, **kwargs):
        if any('cryptography.fernet' in str(value) for value in argv):
            raise RuntimeError('synthetic dependency missing')
        return default_execute(argv, **kwargs)

    monkeypatch.setattr(deployment, 'execute', fail_import)
    with pytest.raises(RuntimeError, match='dependency missing'):
        deployment.install(profile, source)
    root = Path(profile['install_dir'])
    assert json.loads((root / 'installation.json').read_text())['status'] == 'failed'
    assert not any(c[-2:] == ['run', 'build'] for c in calls)
    assert not (root / 'data/instructor-identities.sqlite3').exists()


@pytest.mark.parametrize('missing', [
    None, 'instructor_case_insights.py', 'instructor_teaching.py', 'instructor_assignment_handoff.py', 'python_workshop.py',
    'workshops/python_bicycle/starter/main.py', 'workshops/python_bicycle/instructor/tests.json',
    'workshops/python_bicycle/instructor/solution.py', 'workshops/python_lessons.json',
])
def test_workshop_check_reads_packaged_assets_without_running_sources(tmp_path, missing):
    # Simulate the installed package in isolation. A missing file cannot be
    # supplied by the developer checkout through the current working directory.
    package = tmp_path / 'autograde'
    shutil.copytree(ROOT / 'src/autograde', package, ignore=shutil.ignore_patterns('__pycache__'))
    starter = package / 'workshops/python_bicycle/starter/main.py'
    starter.write_text("raise AssertionError('do not execute lesson sources during install')\n")
    if missing:
        (package / missing).unlink()
    script = 'import sys\nsys.path.insert(0, sys.argv[1])\n' + deployment.WORKSHOP_CHECK
    result = subprocess.run([sys.executable, '-I', '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=15)
    if missing:
        assert result.returncode != 0
        assert Path(missing).stem in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert not result.stdout


@pytest.mark.parametrize('check, missing', [
    (deployment.BATCH_GUIDANCE_CHECK, None),
    (deployment.BATCH_GUIDANCE_CHECK, 'batch_guidance.py'),
    (deployment.BATCH_GUIDANCE_CHECK, 'instructor_batch_guidance.py'),
    (deployment.FOLLOWUP_CHECK, None),
    (deployment.FOLLOWUP_CHECK, 'guidance_followup.py'),
    (deployment.FOLLOWUP_CHECK, 'instructor_guidance_followup.py'),
], ids=['batch', 'batch-service', 'batch-handler', 'followup', 'followup-service', 'followup-handler'])
def test_batch_guidance_preflight_checks_the_installed_handler_and_service(tmp_path, check, missing):
    package = tmp_path / 'autograde'
    shutil.copytree(ROOT / 'src/autograde', package, ignore=shutil.ignore_patterns('__pycache__'))
    if missing:
        (package / missing).unlink()
    script = 'import sys\nsys.path.insert(0, sys.argv[1])\n' + check
    result = subprocess.run([sys.executable, '-IB', '-c', script, str(tmp_path)],
                            capture_output=True, text=True, timeout=15)
    if missing:
        assert result.returncode != 0 and Path(missing).stem in result.stderr
    else:
        assert result.returncode == 0, result.stderr


def test_batch_guidance_preflight_does_not_require_it_on_earlier_installations(profile, source, monkeypatch):
    calls = _mock_install(monkeypatch)
    deployment.install(profile, source)
    assert all(deployment.BATCH_GUIDANCE_CHECK not in call for call in calls)
    root = Path(profile['install_dir'])
    (root / 'source/src/autograde/instructor_batch_guidance.py').touch()
    calls.clear()
    deployment.check_python_runtime(root, profile)
    assert any(call[1:] == ['-IB', '-c', deployment.BATCH_GUIDANCE_CHECK] for call in calls)
    assert all(deployment.FOLLOWUP_CHECK not in call for call in calls)
    (root / 'source/src/autograde/instructor_guidance_followup.py').touch()
    calls.clear()
    deployment.check_python_runtime(root, profile)
    assert any(call[1:] == ['-IB', '-c', deployment.FOLLOWUP_CHECK] for call in calls)


def test_missing_workshop_fails_install_before_web_build(profile, source, monkeypatch):
    calls = _mock_install(monkeypatch)
    default_execute = deployment.execute

    def fail_workshop(argv, **kwargs):
        if argv[1:] == ['-I', '-c', deployment.WORKSHOP_CHECK]:
            raise RuntimeError('missing workshop assets')
        return default_execute(argv, **kwargs)

    monkeypatch.setattr(deployment, 'execute', fail_workshop)
    with pytest.raises(RuntimeError, match='missing workshop assets'):
        deployment.install(profile, source)
    root = Path(profile['install_dir'])
    assert json.loads((root / 'installation.json').read_text())['status'] == 'failed'
    assert not any(Path(c[0]).name == 'npm' for c in calls)
    assert not (root / 'data/instructor-identities.sqlite3').exists()


@pytest.mark.parametrize('missing', [
    'web/src/app/healthz/route.ts', 'web/src/app/student/page.tsx', 'web/src/proxy.ts',
    'web/tests/fixtures.ts', 'src/autograde/web_tokens.css',
    'src/autograde/instructor_case_insights.py', 'src/autograde/instructor_teaching.py', 'src/autograde/python_workshop.py',
    'src/autograde/instructor_assignment_handoff.py',
    'src/autograde/fixed_stdio_grader.py', 'src/autograde/fixed_stdio_container_driver.py',
    'src/autograde/platform_asgi.py', 'src/autograde/asgi_server.py',
    LESSON + 'starter/README.md', LESSON + 'starter/main.py', LESSON + 'instructor/tests.json',
    LESSON + 'instructor/solution.py', LESSON + 'instructor/negative.py', LESSON + 'instructor/partial.py',
])
def test_untracked_classroom_file_stops_install_before_creating_snapshot(profile, source, monkeypatch, missing):
    # Model a new local file missing from the index without modifying the index.
    tracked = deployment.execute(['git', '-C', source, 'ls-files', '--cached', '-z'], capture=True).split('\0')
    assert (source / missing).is_file()
    tracked.remove(missing)
    monkeypatch.setattr(deployment, 'execute', lambda *args, **kwargs: '\0'.join(tracked))
    monkeypatch.setattr(deployment, 'prerequisites', lambda _: pytest.fail('must reject before probing Docker'))
    with pytest.raises(ValueError, match='release source is incomplete') as exc:
        deployment.install(profile, source)
    assert missing in str(exc.value)
    assert not Path(profile['install_dir']).exists()


def test_incomplete_manifest_stops_cloud_deployment_before_ssh(profile, source, short_root, monkeypatch):
    cloud = validate_profile({**profile, 'deployment': 'cloud', 'platform': 'ubuntu',
                              'ssh_target': 'operator@cloud.example.edu'})
    exported = short_root / 'export'
    manifest = deployment.copy_source(source, exported)
    del manifest[LESSON + 'instructor/tests.json']
    deployment.write_json(exported / deployment.EXPORT_MANIFEST, manifest)
    monkeypatch.setattr(deployment.shutil, 'which', lambda _: '/synthetic/ssh')
    monkeypatch.setattr(deployment.subprocess, 'run', lambda *a, **kw: pytest.fail('must refuse before SSH'))
    with pytest.raises(ValueError, match='instructor/tests.json'):
        deployment.cloud_deploy(cloud, exported)


def test_source_snapshot_excludes_credentials_databases_and_untracked_inputs(source, short_root):
    private_names = ['web/.env.production', 'src/secret.key', 'src/student.sqlite3',
                     'src/student_roster.csv', 'scripts/deploy/private.local']
    for name in private_names:
        (source / name).write_text('do-not-export')
        subprocess.run(['git', '-C', str(source), 'add', '--', name], check=True)
    (source / 'web/untracked-student.txt').write_text('do-not-export')
    (source / 'scripts/deploy/credentials.json').write_text('{"secret":"do-not-export"}')
    target = short_root / 'export'
    manifest = deployment.copy_source(source, target)
    assert not any(name in manifest for name in private_names)
    assert not (target / 'web/untracked-student.txt').exists()
    assert not (target / 'scripts/deploy/credentials.json').exists()
    assert (target / 'scripts/deploy/deploy.py').is_file()
    assert all('do-not-export' not in p.read_text() for p in target.rglob('*') if p.is_file())


def test_export_tampering_and_source_symlinks_are_rejected(source, short_root):
    exported = short_root / 'export'
    deployment.copy_source(source, exported)
    (exported / 'web/package-lock.json').write_text('{"changed":true}')
    with pytest.raises(ValueError, match='checksum'):
        deployment.source_files(exported)
    target = source / 'web/package-lock.json'
    target.unlink()
    target.symlink_to(source / 'web/package.json')
    with pytest.raises(ValueError, match='symbolic'):
        deployment.source_files(source)


def _package(source, short_root, monkeypatch):
    from hashlib import sha256
    monkeypatch.setattr(deployment, 'PYTHON_LAB_SHA256', sha256(b'synthetic').hexdigest())
    release = short_root / 'packaged'
    manifest = deployment.copy_source(source, release)
    for name in ('uv.lock', deployment.SERVER_REQUIREMENTS, deployment.PYTHON_LAB,
                 'release/school_autograde-1.2.3-py3-none-any.whl'):
        path = release / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'synthetic')
        manifest[name] = sha256(path.read_bytes()).hexdigest()
    deployment.write_json(release / deployment.EXPORT_MANIFEST, manifest)
    return release, manifest


def test_followup_checks_rehashed_sources_and_installed_wheel_without_requiring_it_on_older_kits(
        source, short_root, monkeypatch):
    from hashlib import sha256
    from zipfile import ZipFile

    release, manifest = _package(source, short_root, monkeypatch)
    wheel = deployment._server_wheel(manifest)
    listing = release / deployment.EXPORT_MANIFEST

    def publish(files, markers, overrides=None):
        for name in files:
            path = release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = name.encode() + b' '.join(group.get(name, b'') for group in markers)
            path.write_bytes(data)
            manifest[name] = sha256(data).hexdigest()
        server = {name: (release / name).read_bytes() for name in files if name.startswith('src/')}
        with ZipFile(release / wheel, 'w') as archive:
            for name, data in (server | (overrides or {})).items():
                archive.writestr(name.removeprefix('src/'), data)
        manifest[wheel] = sha256((release / wheel).read_bytes()).hexdigest()
        deployment.write_json(listing, manifest)

    feedback = deployment.TERM_FILES | deployment.SUBMISSION_FEEDBACK_FILES | {
        'src/autograde/workshops/python_lessons.json',
    }
    batch = feedback | deployment.BATCH_GUIDANCE_FILES
    current = batch | deployment.FOLLOWUP_FILES
    markers = [deployment._SUBMISSION_FEEDBACK_MARKERS, deployment._BATCH_GUIDANCE_MARKERS]
    publish(feedback, markers[:1])
    assert deployment.source_files(release, installed_snapshot=True) == manifest
    publish(batch, markers)
    assert deployment.source_files(release, installed_snapshot=True) == manifest
    for name in deployment.FOLLOWUP_MODULES:
        publish(batch, markers, {name: b'unlisted'})
        with pytest.raises(ValueError, match='unlisted guidance follow-up'):
            deployment.source_files(release)
    markers.append(deployment._FOLLOWUP_MARKERS)
    for name in ('src/autograde/platform_service.py', *deployment.FOLLOWUP_MODULES):
        publish(current, markers, {name: b'stale'})
        with pytest.raises(ValueError, match='wheel differs.*' + Path(name).name):
            deployment.source_files(release)
    publish(current, markers)
    assert deployment.source_files(release) == manifest
    for name in deployment.FOLLOWUP_FILES:
        # A rehashed file from the prior release lacks its wiring. The two
        # new modules also cannot be left on disk but omitted from the list.
        original, digest = (release / name).read_bytes(), manifest.pop(name)
        if name not in deployment.FOLLOWUP_MODULES:
            changed = original.replace(deployment._FOLLOWUP_MARKERS[name], b'')
            (release / name).write_bytes(changed)
            manifest[name] = sha256(changed).hexdigest()
        deployment.write_json(listing, manifest)
        with pytest.raises(ValueError, match='release source is incomplete') as failure:
            deployment.source_files(release, installed_snapshot=True)
        assert name in str(failure.value)
        (release / name).write_bytes(original)
        manifest[name] = digest


def test_python_kit_installs_hashed_dependencies_and_exact_wheel_from_snapshot(profile, source, short_root, monkeypatch):
    release, manifest = _package(source, short_root, monkeypatch)
    calls = _mock_install(monkeypatch)
    root = Path(profile['install_dir'])
    with pytest.raises(ValueError, match='requires uvicorn-asgi'):
        deployment.install(profile, release)
    assert not root.exists() and not calls
    profile.update(instructor_assignment_languages='python', http_server='uvicorn-asgi')
    assert deployment.install(profile, release)['status'] == 'installed'
    commands = [cmd[4:] for cmd in calls if cmd[1:4] == ['-m', 'pip', 'install']]
    assert commands == [
        ['--require-hashes', '--only-binary=:all:', '-r', str(root / 'source' / deployment.SERVER_REQUIREMENTS)],
        ['--no-index', '--no-deps', '--force-reinstall', str(root / 'source' / deployment._server_wheel(manifest))]]
    record = json.loads((root / 'installation.json').read_text())
    record['status'] = 'failed'
    record['source_manifest'].pop(deployment.SERVER_REQUIREMENTS)
    deployment.write_json(root / 'installation.json', record)
    with pytest.raises(ValueError, match='recorded release'):
        deployment.install(profile, release)


@pytest.mark.parametrize('missing', ['uv.lock', deployment.SERVER_REQUIREMENTS,
                                    'release/school_autograde-1.2.3-py3-none-any.whl'])
def test_installation_manifest_requires_both_hashed_inputs(source, short_root, missing, monkeypatch):
    release, manifest = _package(source, short_root, monkeypatch)
    manifest.pop(missing)
    deployment.write_json(release / deployment.EXPORT_MANIFEST, manifest)
    with pytest.raises(ValueError, match='incomplete packaged release'):
        deployment.source_files(release)


def test_kit_rejects_manifest_aliases_duplicate_entries_and_unverified_binaries(source, short_root, monkeypatch):
    release, manifest = _package(source, short_root, monkeypatch)
    listing = release / deployment.EXPORT_MANIFEST
    for name in ('web//package.json', 'web/./package.json', 'release/not-autograde.whl', 'release/../uv.lock'):
        deployment.write_json(listing, {**manifest, name: 'x'})
        with pytest.raises(ValueError, match='invalid source export manifest'):
            deployment.source_files(release)
    listing.write_text('{"web/package.json":"1","web/package.json":"2"}')
    with pytest.raises(ValueError, match='duplicate path'):
        deployment.source_files(release)
    deployment.write_json(listing, manifest)
    (release / deployment._server_wheel(manifest)).write_bytes(b'changed')
    with pytest.raises(ValueError, match='checksum'):
        deployment.source_files(release)


@pytest.mark.parametrize('missing', sorted(deployment.PRACTICE_FILES | {deployment.PYTHON_LAB}))
def test_packaged_portal_requires_all_lesson_files(source, short_root, monkeypatch, missing):
    release, manifest = _package(source, short_root, monkeypatch)
    manifest.pop(missing)
    deployment.write_json(release / deployment.EXPORT_MANIFEST, manifest)
    for installed in (True, False):
        with pytest.raises(ValueError, match='incomplete'):
            deployment.source_files(release, installed_snapshot=installed)


def test_only_pinned_installed_faculty_snapshot_can_omit_draft_module(source, short_root, monkeypatch):
    from hashlib import sha256
    from zipfile import ZipFile

    release, manifest = _package(source, short_root, monkeypatch)
    listing = release / deployment.EXPORT_MANIFEST
    wheel = deployment._server_wheel(manifest)
    old_assets = deployment.FACULTY_FILES - {deployment.FACULTY_DRAFT}
    assets = old_assets | deployment.TERM_FILES | {
        'src/autograde/instructor_web.py', 'src/autograde/workshops/python_lessons.json',
    }
    with ZipFile(release / wheel, 'w') as archive:
        for name in sorted(assets):
            path = release / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'original')
            manifest[name] = sha256(path.read_bytes()).hexdigest()
            archive.writestr(name.removeprefix('src/'), path.read_bytes())
    manifest[wheel] = sha256((release / wheel).read_bytes()).hexdigest()
    deployment.write_json(listing, manifest)
    with pytest.raises(ValueError, match='author_draft'):
        deployment.source_files(release, installed_snapshot=True)

    def pin_snapshot():
        monkeypatch.setattr(deployment, '_R1035_INSTALLED_MANIFEST',
                            sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest())

    pin_snapshot()
    assert deployment.source_files(release, installed_snapshot=True) == manifest
    with pytest.raises(ValueError, match='author_draft'):
        deployment.source_files(release)

    # Even a pinned manifest cannot mask a disagreement between two copies.
    editor = 'src/autograde/workshops/faculty/editor.html'
    (release / editor).write_bytes(b'modified')
    manifest[editor] = sha256(b'modified').hexdigest()
    deployment.write_json(listing, manifest)
    with pytest.raises(ValueError, match='author_draft'):
        deployment.source_files(release, installed_snapshot=True)
    pin_snapshot()
    with pytest.raises(ValueError, match='wheel differs.*editor.html'):
        deployment.source_files(release, installed_snapshot=True)
    manifest.pop(editor)
    deployment.write_json(listing, manifest)
    pin_snapshot()
    with pytest.raises(ValueError, match='incomplete'):
        deployment.source_files(release, installed_snapshot=True)


def test_institution_rejects_rehashed_nonstandard_lab(source, short_root, monkeypatch):
    from hashlib import sha256
    release, manifest = _package(source, short_root, monkeypatch)
    (release / deployment.PYTHON_LAB).write_bytes(b'not the reviewed runtime')
    manifest[deployment.PYTHON_LAB] = sha256(b'not the reviewed runtime').hexdigest()
    deployment.write_json(release / deployment.EXPORT_MANIFEST, manifest)
    with pytest.raises(ValueError, match='unverified Python lab'):
        deployment.source_files(release)


def test_source_mutation_during_snapshot_is_detected(source, short_root, monkeypatch):
    copy = deployment.shutil.copyfile
    def changed(src, dst):
        result = copy(src, dst)
        if str(dst).endswith('web/package-lock.json'):
            Path(dst).write_text('{"raced":true}')
        return result
    monkeypatch.setattr(deployment.shutil, 'copyfile', changed)
    with pytest.raises(ValueError, match='checksum'):
        deployment.copy_source(source, short_root / 'export')


def test_cloud_transport_uses_verified_ssh_and_only_release_payload(profile, source, monkeypatch):
    cloud = validate_profile({**profile, 'deployment': 'cloud', 'platform': 'ubuntu',
                              'ssh_target': 'operator@cloud.example.edu'})
    real_run = deployment.subprocess.run
    observed = {}
    monkeypatch.setattr(deployment.shutil, 'which', lambda name: '/synthetic/ssh' if name == 'ssh' else None)
    def remote(argv, **kwargs):
        if str(argv[0]) != '/synthetic/ssh':
            return real_run(argv, **kwargs)
        observed['argv'] = argv
        with tarfile.open(fileobj=kwargs['stdin'], mode='r|') as archive:
            observed['files'] = [member.name for member in archive]
        return subprocess.CompletedProcess(argv, 0)
    monkeypatch.setattr(deployment.subprocess, 'run', remote)
    result = deployment.cloud_deploy(cloud, source)
    assert 'StrictHostKeyChecking=yes' in observed['argv']
    assert 'BatchMode=yes' in observed['argv']
    assert 'operator@cloud.example.edu' in observed['argv']
    assert 'deployment.json' in observed['files']
    assert 'source/' + deployment.EXPORT_MANIFEST in observed['files']
    assert 'source/' + LESSON + 'starter/main.py' in observed['files']
    assert 'source/' + LESSON + 'instructor/tests.json' in observed['files']
    assert all(name == 'deployment.json' or name.startswith('source/') for name in observed['files'])
    assert result['started'] is False
    assert len(result['remote_commands']) == 4


@pytest.mark.skipif(os.name == 'nt', reason='POSIX deployment host check')
def test_application_install_refuses_root(profile, monkeypatch):
    monkeypatch.setattr(deployment.platform, 'system', lambda: 'Darwin')
    monkeypatch.setattr(deployment.os, 'getuid', lambda: 0)
    with pytest.raises(ValueError, match='service user'):
        deployment.check_platform(profile)


SHARED_JS = '/app/_next/static/chunks/main-app-f8ad.js'
SHARED_CSS = '/app/_next/static/css/2a8f.css'
STUDENT_JS = '/app/_next/static/chunks/app/student/page-6a9.js'


def _portal_shell(student=False):
    role = '학생' if student else '교수자'
    page_chunk = f'<script src="{STUDENT_JS}" async=""></script>' if student else ''
    return (f'<title>{role} 포털 | Autograde</title>'
            f'<link rel="preload" as="script" href="{SHARED_JS}"/>'
            f'<link nonce="trial" href="{SHARED_CSS}" rel="stylesheet" data-precedence="next"/>'
            f'<script src="{SHARED_JS}" async=""></script>{page_chunk}').encode()


@contextmanager
def _http_login(*, override=None, cookie_transform=lambda cookie: cookie, requests=None):
    from autograde.instructor_account_web import login_page
    from autograde.platform_state import PlatformAccessDenied
    from autograde.student_membership_api import bootstrap
    from autograde.student_registration_web import StudentMembership
    portal = SimpleNamespace(secret=b's' * 32, web_url='https://web.example.edu')
    login = login_page(portal)
    body = login.body.encode()
    assert body.find(b'name="password"') > 8192  # Covers the former truncation failure.

    class Anonymous(StudentMembership):
        def __init__(self):
            self.portal = portal

        def session(self, cookies):
            raise PlatformAccessDenied()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert not self.headers.get('Cookie') and not self.headers.get('Authorization')
            if requests is not None:
                requests.append(self.path)
            cookie, media = None, 'application/json'
            status = 200
            if self.path == '/instructor/login':
                raw, media, cookie = body, 'text/html', login.headers['Set-Cookie']
            elif self.path == '/student/api/bootstrap':
                result = bootstrap(Anonymous(), {})
                raw = json.dumps(result.body).encode()
                cookie = result.headers['Set-Cookie'][0]
            elif self.path == '/app/healthz':
                raw = b'{"ok":true,"service":"autograde-instructor-web","contract_version":"1"}'
            elif self.path == '/v1/healthz':
                raw = b'{"status":"ok","service":"autograde-ide-api","contract_version":"1"}'
            elif self.path in ('/app', '/app/student'):
                raw = _portal_shell(self.path == '/app/student')
                media = 'text/html'
            elif self.path in (SHARED_JS, STUDENT_JS):
                raw, media = b'console.log("test");', 'application/javascript; charset=UTF-8'
            elif self.path == SHARED_CSS:
                raw, media = b'body {color: black}', 'text/css'
            else:
                raw = b'{"status":"ready"}'
            if override and self.path in override:
                raw = override[self.path]
                if isinstance(raw, tuple):
                    status, media, raw = raw
            self.send_response(status)
            if status == 302:
                self.send_header('Location', '/instructor/login')
            self.send_header('Content-Type', media)
            self.send_header('Cache-Control', 'no-store')
            if cookie:
                self.send_header('Set-Cookie', cookie_transform(cookie))
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    portal.api_url = 'http://127.0.0.1:' + str(server.server_port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield portal.api_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_readiness_reads_actual_long_instructor_login_document():
    requested = []
    with _http_login(requests=requested) as url:
        checked = deployment.readiness({'api_url': url, 'web_url': url}, external=True)
    assert checked == {'api': True, 'api_route': True, 'web': True, 'next': True, 'instructor_login': True,
                       'instructor_portal': True, 'student_portal': True, 'student_bootstrap': True}
    assert requested.count('/v1/healthz') == 1
    assert [path for path in requested if path.startswith('/app/_next/')] == [SHARED_JS, SHARED_CSS, STUDENT_JS]


@pytest.mark.parametrize('before,after', [
    ('autograde_instructor_entry', 'autograde_instructor_session'),
    ('Path=/instructor/login', 'Path=/'),
    ('Max-Age=600', 'Max-Age=3600'),
])
def test_login_readiness_checks_instructor_entry_cookie(before, after):
    with _http_login(cookie_transform=lambda cookie: cookie.replace(before, after)) as url:
        assert not deployment._check_endpoint('instructor_login', url + '/instructor/login')


def test_readiness_rejects_broken_assets_by_role_without_following_redirects():
    requested, override = [], {}
    with _http_login(override=override, requests=requested) as url:
        for chunk, response, reason in [
            (STUDENT_JS, (404, 'text/plain', b'not found'), 'js_http_404'),
            (STUDENT_JS, (302, 'text/html', b'redirect'), 'js_http_302'),
            (STUDENT_JS, (200, 'text/plain', b'console.log("test")'), 'js_content_type'),
            (STUDENT_JS, b'\xef\xbb\xbf  <!doctype html>', 'js_html'),
            (STUDENT_JS, b'  \t', 'js_empty'),
            (STUDENT_JS, b'x' * (2 * 1024 * 1024 + 1), 'js_size'),
            (SHARED_CSS, (200, 'text/html', b'<html>maintenance</html>'), 'css_content_type'),
            (SHARED_CSS, b'', 'css_empty'),
        ]:
            override.clear()
            override[chunk] = response
            requested.clear()
            errors = {}
            checks = deployment.portal_readiness(url, url, url, asset_errors=errors)
            failed = {'student_portal'} if chunk == STUDENT_JS else {'student_portal', 'instructor_portal'}
            assert errors == {name: reason for name in failed}
            assert {name for name, ok in checks.items() if not ok} == failed
            assert requested.count(chunk) == 1 and '/instructor/login' not in requested
        override.clear()
        override[SHARED_JS] = (200, 'text/javascript', b'/* ' + b'x' * 256000 + b' */')
        assert all(deployment.portal_readiness(url, url, url).values())


@pytest.mark.parametrize('replacement', [
    'https://untrusted.invalid/app/_next/static/foreign.js', '//untrusted.invalid/main.js',
    '/app/_next/static/../other.js', '/app/_next/static/%2e%2e/other.js', '/unrelated.js',
    '/app/_next/static/chunk.js?key=private', '/app/_next/static/chunk.js#hash',
    '/app/_next/static/dir\\main.js', '/app/_next/static/style.css',
])
def test_malformed_asset_urls_never_trigger_network_access(monkeypatch, replacement):
    body = _portal_shell(True).replace(STUDENT_JS.encode(), replacement.encode())
    monkeypatch.setattr(deployment, 'probe', lambda *a, **kw: pytest.fail('unexpected asset request'))
    assert deployment._portal_asset_error('https://test.invalid/app', body, None, {}) == 'js_invalid_path'


def test_portal_requires_stylesheet_and_script_and_bounds_requests(monkeypatch):
    monkeypatch.setattr(deployment, 'probe', lambda *a, **kw: pytest.fail('unexpected asset request'))
    for document, failure in [
        (f'<script src="{SHARED_JS}"></script>', 'css_missing'),
        (f'<link rel="stylesheet" href="{SHARED_CSS}"/><link rel="preload" href="{SHARED_JS}" as="script"/>',
         'js_missing'),
        ('<base href="https://untrusted.invalid/">' + _portal_shell().decode(), 'unexpected_base'),
        (_portal_shell().decode() + ''.join(f'<script src="/app/_next/static/{i}.js"></script>'
                                            for i in range(deployment._ASSET_LIMIT)), 'too_many_assets'),
    ]:
        assert deployment._portal_asset_error('https://test.invalid/app', document.encode(), None, {}) == failure


def test_check_separates_internal_and_public_asset_failures_without_logging_content(monkeypatch, profile, tmp_path, capsys):
    path = tmp_path / 'profile.json'
    path.write_text(json.dumps(profile))
    monkeypatch.setattr(deployment, 'installed', lambda _: (tmp_path, {}))
    original = deployment.readiness
    with _http_login(override={STUDENT_JS: (503, 'text/plain', b'PRIVATE')}) as url:
        def check(profile, *, external=False, asset_errors=None):
            if not external:
                return {'student_portal': True}
            return original({'api_url': url, 'web_url': url}, external=True, asset_errors=asset_errors)

        monkeypatch.setattr(deployment, 'readiness', check)
        assert deployment.main(['check', '--profile', str(path)]) == 2
    output = capsys.readouterr()
    assert not output.err and 'PRIVATE' not in output.out
    assert json.loads(output.out)['result']['portal_asset_errors'] == {'https': {'student_portal': 'js_http_503'}}


def test_readiness_rejects_200_fallback_wrong_service_mixed_up_roles_and_unexpected_json():
    with _http_login(override={
        '/readyz': b'[]', '/app/healthz': b'{"ok":true,"service":"other","contract_version":"1"}',
        '/v1/healthz': b'{"status":"ok","service":"other","contract_version":"1"}',
        '/app': b'<html>upstream maintenance</html>',
        '/app/student': '<title>교수자 포털 | Autograde</title>/app/_next/static/'.encode(),
        '/instructor/login': b'<input name="password">',
        '/student/api/bootstrap': b'{"ok":true,"result":{"authenticated":true}}',
    }) as url:
        checked = deployment.readiness({'api_url': url, 'web_url': url}, external=True)
    assert not any(checked.values())


def test_ide_route_distinguishes_the_api_from_portal_and_checks_contract():
    override, requested = {}, []
    valid = b'{"status":"ok","service":"autograde-ide-api","contract_version":"1"}'
    with _http_login(override=override, requests=requested) as url:
        for response in [
            (404, 'application/json', b'{"error":{"code":"not_found"}}'),
            (302, 'text/plain', b'redirect'),
            (200, 'text/html', valid),
            b'{"status":"ok"}',
            valid.replace(b'"1"', b'1'),
            valid.replace(b'"ok"', b'"not_ready"'),
            valid.replace(b'ide-api', b'web'),
        ]:
            override['/v1/healthz'] = response
            assert deployment._check_endpoint('api', url + '/readyz')
            assert not deployment._check_endpoint('api_route', url + '/v1/healthz')
        override.clear()
        assert deployment._check_endpoint('api_route', url + '/v1/healthz')
    assert set(requested) == {'/readyz', '/v1/healthz'}


@pytest.mark.parametrize('internal,port', [(True, 'Nginx'), (False, '내부')])
def test_check_diagnoses_ide_route_by_side(monkeypatch, profile, tmp_path, capsys, internal, port):
    path = tmp_path / 'profile.json'
    path.write_text(json.dumps(profile))
    monkeypatch.setattr(deployment, 'installed', lambda _: (tmp_path, {}))

    def readiness(_, *, external=False, asset_errors=None):
        return {'api': True, 'api_route': internal and not external}

    monkeypatch.setattr(deployment, 'readiness', readiness)
    assert deployment.main(['check', '--profile', str(path)]) == 2
    reply = json.loads(capsys.readouterr().out)
    assert not reply['ok']
    guidance = reply['result']['api_route_guidance']
    assert port in guidance and '18080' in guidance


def test_readiness_rejects_unusable_login_cookies_without_reporting_their_contents():
    with _http_login(cookie_transform=lambda cookie: cookie.replace('; Secure', '')) as url:
        checked = deployment.readiness({'api_url': url, 'web_url': url}, external=True)
    assert {k for k, v in checked.items() if not v} == {'instructor_login', 'student_bootstrap'}
    assert all(type(v) is bool for v in checked.values())


def test_readiness_detects_wrong_ide_endpoint_and_refuses_unverified_tls():
    with _http_login() as url:
        checked = deployment.portal_readiness(url, url, 'https://api.other.example')
    assert {k for k, v in checked.items() if not v} == {'student_bootstrap'}
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    with pytest.raises(ValueError, match='hostname verification'):
        deployment.probe('https://127.0.0.1/readyz', tls_context=ctx)


def test_start_does_not_report_a_broken_running_service_as_ready(monkeypatch, profile, tmp_path, capsys):
    path = tmp_path / 'profile.json'
    path.write_text(json.dumps(profile))
    monkeypatch.setattr(deployment, 'installed', lambda _: (tmp_path, {}))
    monkeypatch.setattr(deployment, 'check_platform', lambda _: None)
    monkeypatch.setattr(deployment, 'status', lambda _: {'running': True})
    monkeypatch.setattr(deployment, 'readiness', lambda _: {'next': True, 'student_bootstrap': False})
    assert deployment.main(['start', '--profile', str(path)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result['ok'] is False and result['result']['status'] == 'already-running'
    assert not result['result']['checks']['student_bootstrap']


def test_start_detects_another_running_transport_and_does_not_stop_it(monkeypatch, profile, tmp_path):
    monkeypatch.setattr(deployment, 'check_platform', lambda _: None)
    monkeypatch.setattr(deployment, 'status', lambda _: {'running': True, 'http_server': 'uvicorn-asgi'})
    monkeypatch.setattr(deployment, 'stop', lambda *_: pytest.fail('must not change an existing service'))
    with pytest.raises(RuntimeError, match='different http_server'):
        deployment.start(profile, tmp_path, {})


@pytest.mark.skipif(os.name != 'posix', reason='POSIX service restart')
def test_restart_rejects_live_listener_then_accepts_closed_connection_in_time_wait():
    with socket.create_server(('127.0.0.1', 0)) as listener:
        address = listener.getsockname()
        with pytest.raises(OSError, match=f'127.0.0.1:{address[1]} 포트') as caught:
            deployment._check_listener_ports([address[1]])
        assert caught.value.errno == errno.EADDRINUSE
        with socket.create_connection(address, timeout=2) as client:
            accepted, _ = listener.accept()
            accepted.close()
            assert client.recv(1) == b''
    deployment._check_listener_ports([address[1]])


@pytest.mark.parametrize('port,role', [(18080, 'IDE API'), (18081, '웹 서버'), (18082, 'Next.js')])
def test_busy_port_identifies_target_and_releases_all_reservations(monkeypatch, port, role):
    closed = []

    class Reservation:
        def setsockopt(self, *args):
            pass

        def bind(self, address):
            self.port = address[1]
            if self.port == port:
                raise OSError(errno.EADDRINUSE, 'Address already in use')

        def close(self):
            closed.append(self.port)

    monkeypatch.setattr(deployment.socket, 'socket', Reservation)
    with pytest.raises(OSError) as error:
        deployment._check_listener_ports((18080, 18081, 18082))
    assert f'{role}에 필요한 127.0.0.1:{port}' in str(error.value)
    assert closed == list(range(18080, port + 1))


@pytest.mark.parametrize('name', ['../outside.txt', '/absolute.txt', 'source/../../outside.txt'])
def test_remote_extraction_rejects_archive_path_escape(short_root, name):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode='w') as tar:
        info = tarfile.TarInfo(name)
        info.size = 6
        tar.addfile(info, io.BytesIO(b'unsafe'))
    stage = short_root / 'remote-stage'
    result = subprocess.run([sys.executable, '-c', deployment.REMOTE_EXTRACT, str(stage)],
                            input=archive.getvalue(), capture_output=True)
    assert result.returncode != 0
    assert b'unsafe release archive' in result.stderr
    assert not (short_root / 'outside.txt').exists()


def test_remote_extraction_refuses_symlink_members(short_root):
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode='w') as tar:
        info = tarfile.TarInfo('source')
        info.type = tarfile.SYMTYPE
        info.linkname = str(short_root / 'outside')
        tar.addfile(info)
    result = subprocess.run([sys.executable, '-c', deployment.REMOTE_EXTRACT, str(short_root / 'remote-stage')],
                            input=archive.getvalue(), capture_output=True)
    assert result.returncode != 0
    assert not (short_root / 'outside').exists()


@pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'getuid') and os.getuid() == 0), reason='Runs owned POSIX children as a non-root user')
def test_supervisor_stops_only_its_children_and_removes_socket(short_root):
    from supervisor import control
    root = short_root / 'owned'
    (root / 'run').mkdir(parents=True, mode=0o700)
    (root / 'logs').mkdir(mode=0o700)
    (root / 'installation.json').write_text(json.dumps({'status': 'installed', 'binaries': {'node': sys.executable}}))
    commands = {name: [sys.executable, '-c', 'import time; time.sleep(120)'] for name in ('first', 'second')}
    code = 'import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from supervisor import serve; raise SystemExit(serve(Path(sys.argv[2]),json.loads(sys.argv[3])))'
    unrelated = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True)
    supervisor = subprocess.Popen([sys.executable, '-c', code, str(SCRIPTS), str(root), json.dumps(commands)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        deadline = time.monotonic() + 10
        observed = None
        while time.monotonic() < deadline and supervisor.poll() is None:
            try:
                observed = control(root, 'status', timeout=0.3)
                break
            except OSError:
                time.sleep(0.05)
        assert observed and observed['running'], supervisor.communicate(timeout=2) if supervisor.poll() is not None else ''
        assert set(observed['processes']) == {'first', 'second'}
        assert (root / 'run/control.sock').stat().st_mode & 0o077 == 0
        assert control(root, 'unknown')['error'] == 'unknown_command'
        assert control(root, 'stop')['stopping']
        supervisor.wait(timeout=10)
        assert supervisor.returncode == 0
        assert not (root / 'run/control.sock').exists()
        assert unrelated.poll() is None
        for pid in observed['processes'].values():
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
    finally:
        if supervisor.poll() is None:
            supervisor.terminate()
            supervisor.wait(timeout=20)
        supervisor.communicate()
        unrelated.terminate()
        unrelated.wait(timeout=5)


@pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'getuid') and os.getuid() == 0), reason='Non-root POSIX ownership')
@pytest.mark.parametrize('server', ['uvicorn-asgi', 'builtin-pilot'])
def test_loss_of_supervisor_drains_both_services_before_restart(profile, server):
    """Do not announce idle after a supervisor crash while either service can still write."""
    from supervisor import supervisor_busy

    root = Path(profile['install_dir'])
    profile['http_server'] = server
    for directory in ('run', 'logs', 'source/web', '.venv/bin'):
        (root / directory).mkdir(mode=0o700, parents=True)
    (root / 'deployment.json').write_text(json.dumps(profile))
    (root / 'pilot.csv').write_text(deployment.render_installation(profile, ROOT, root)['pilot.csv'])
    stub = root / 'service.py'
    stub.write_text("""
from pathlib import Path
import os, signal, stat, sys, threading, time
name = Path(sys.argv[1])
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
# Guards own the pipe, supervisor lock and ASGI report writer, never the application.
assert os.read(0, 1) == b''
lock = (name.parent / 'run/supervisor.lock').stat()
for fd in range(3, 128):
    try:
        info = os.fstat(fd)
    except OSError:
        continue
    assert not os.path.samestat(lock, info)
    assert not stat.S_ISFIFO(info.st_mode)
name.with_suffix('.ready').touch()
if stop.wait(20):
    name.with_suffix('.draining').touch()
    deadline = time.monotonic() + 10
    while not name.with_suffix('.finish').exists() and time.monotonic() < deadline:
        time.sleep(0.025)
    name.with_suffix('.done').touch()
""")
    node = root / 'node'
    roles = ('portal', 'web')
    for role, script in zip(roles, (root / '.venv/bin/python', node)):
        script.write_text('#!/bin/sh\nexec ' + shlex.join([sys.executable, str(stub), str(root / role)]) + '\n')
        script.chmod(0o700)
    (root / 'installation.json').write_text(json.dumps({'status': 'installed', 'binaries': {'node': str(node)}}))

    def run():
        return subprocess.Popen([sys.executable, str(SCRIPTS / 'supervisor.py'), '--root', str(root)],
                                env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')}, start_new_session=True)

    def wait_for(condition):
        deadline = time.monotonic() + 8
        while not condition() and time.monotonic() < deadline:
            time.sleep(0.025)
        assert condition()

    def ready():
        wait_for(lambda: all((root / (name + '.ready')).is_file() for name in roles))
        assert deployment.status(root)['http_server'] == server

    proc = run()
    try:
        ready()
        proc.kill()
        proc.wait(timeout=5)
        wait_for(lambda: all((root / (name + '.draining')).is_file() for name in roles))
        assert deployment.status(root) == {'running': True, 'control_unavailable': True}
        with pytest.raises(RuntimeError, match='supervisor lock'):
            deployment.stop(root)
        # Check the last guard continues to own the lock after its sibling exits.
        (root / 'web.finish').touch()
        wait_for(lambda: (root / 'web.done').is_file())
        time.sleep(0.35)
        assert supervisor_busy(root)
        (root / 'portal.finish').touch()
        wait_for(lambda: not supervisor_busy(root))
        for name in roles:
            assert (root / (name + '.done')).is_file()
            assert 'supervisor_lost' in (root / 'logs' / (name + '.log')).read_text()
            (root / (name + '.ready')).unlink()
        assert deployment.status(root) == {'running': False}
        # The dead owner's socket is stale. Startup must reclaim it under the lock.
        proc = run()
        ready()
        stopped = deployment.stop(root, asgi=server == 'uvicorn-asgi')
        assert stopped['running'] is False
        if server == 'uvicorn-asgi':
            assert stopped['portal_shutdown'] == 'clean'
        assert proc.wait(timeout=5) == 0
        assert not (root / 'run/control.sock').exists()
    finally:
        for name in roles:
            (root / (name + '.finish')).touch()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX process group test')
def test_process_guard_cleans_worker_after_main_process_exits(short_root):
    marker = short_root / 'descendant.pid'
    child_script = 'import time; time.sleep(120)'
    main_script = ('import pathlib,subprocess,sys; '
                   'child=subprocess.Popen([sys.executable,"-c",sys.argv[2]]); '
                   'pathlib.Path(sys.argv[1]).write_text(str(child.pid))')
    owned = subprocess.Popen([sys.executable, str(SCRIPTS / 'supervisor.py'), '--guard',
                              sys.executable, '-c', main_script, str(marker), child_script],
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        owned.wait(timeout=10)
        assert marker.is_file()
        pid = int(marker.read_text())
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            check = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True)
            if check.returncode or not check.stdout.strip() or check.stdout.strip().startswith('Z'):
                break
            time.sleep(0.05)
        else:
            pytest.fail('owned worker survived the main process and its guard')
    finally:
        if owned.poll() is None:
            import signal
            os.killpg(owned.pid, signal.SIGKILL)
            owned.wait(timeout=5)


@pytest.mark.skipif(os.name == 'nt' or (hasattr(os, 'getuid') and os.getuid() == 0), reason='Non-root POSIX ownership')
@pytest.mark.parametrize('outcome', ['clean', 'timeout', 'failed'])
def test_asgi_supervisor_allows_active_grading_helper_to_finish_past_legacy_timeout(profile, outcome):
    """Exercise deployment, guard and process ownership without opening public ports."""
    root = Path(profile['install_dir'])
    profile['http_server'] = 'uvicorn-asgi'
    for directory in ('run', 'logs', 'source/web', '.venv/bin'):
        (root / directory).mkdir(mode=0o700, parents=True)
    (root / 'deployment.json').write_text(json.dumps(profile))
    (root / 'pilot.csv').write_text(deployment.render_installation(profile, ROOT, root)['pilot.csv'])
    portal = root / 'portal.py'
    portal.write_text("""
from pathlib import Path
import signal, subprocess, sys, threading, time
stop = threading.Event()
signal.signal(signal.SIGTERM, lambda *_: stop.set())
helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(25)'])
try:
    Path('ready').touch()
    if stop.wait(20):
        Path('draining').touch()
        time.sleep(10.5)
        if helper.poll() is None:
            Path('completed').touch()
finally:
    helper.terminate()
    helper.wait(timeout=2)
""")
    runner = SCRIPTS / 'supervisor.py'
    if outcome == 'timeout':
        # Only shorten the synthetic guard's deadline, not the outer observer.
        runner = root / 'supervisor.py'
        shutil.copyfile(SCRIPTS / 'supervisor.py', runner)
        shutil.copyfile(SCRIPTS / 'deploy.py', root / 'deploy.py')
        (root / 'deployment_config.py').write_text(
            (SCRIPTS / 'deployment_config.py').read_text() + '\nASGI_PORTAL_GRACE = 0.5\n')
    if outcome == 'failed':
        portal.write_text(portal.read_text().replace("time.sleep(10.5)", "sys.exit(3)"))
    node = root / 'node'
    for path, cmd in ((root / '.venv/bin/python', [sys.executable, str(portal)]),
                      (node, [sys.executable, '-c', 'import time; time.sleep(30)'])):
        path.write_text('#!/bin/sh\nexec ' + shlex.join(cmd) + '\n')
        path.chmod(0o700)
    (root / 'installation.json').write_text(json.dumps({'status': 'installed', 'binaries': {'node': str(node)}}))
    proc = subprocess.Popen(
        [sys.executable, str(runner), '--root', str(root)],
        env={**os.environ, 'PYTHONPATH': str(ROOT / 'src')}, start_new_session=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while not (root / 'ready').exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert (root / 'ready').exists(), proc.communicate(timeout=2) if proc.poll() is not None else ''
        assert deployment.status(root)['supports_stop_report'] is True
        if outcome == 'clean':
            assert deployment.stop(root, asgi=True) == {'running': False, 'proxy': 'unchanged', 'portal_shutdown': 'clean'}
        else:
            message = '유예 시간' if outcome == 'timeout' else '비정상 종료'
            with pytest.raises(RuntimeError, match=message):
                deployment.stop(root, asgi=True)
        report = json.loads((root / 'logs/portal.log').read_text().splitlines()[-1])
        assert set(report) == {'event', 'outcome', 'elapsed_ms'}
        assert report['outcome'] == outcome and report['elapsed_ms'] >= 0
        assert proc.wait(timeout=5) == 0
        assert (root / 'draining').exists()
        assert (root / 'completed').exists() == (outcome == 'clean')
        assert deployment.status(root) == {'running': False}
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=40)
        proc.communicate()


@pytest.mark.parametrize('response', [{}, None, {'portal_shutdown': 'unknown'}, {'portal_shutdown': []}])
def test_released_supervisor_lock_does_not_substitute_for_asgi_drain_receipt(tmp_path, monkeypatch, response):
    import supervisor
    monkeypatch.setattr(deployment, 'status', lambda root: {'running': True, 'supports_stop_report': True})
    monkeypatch.setattr(supervisor, 'control', lambda root, command, timeout: response)
    monkeypatch.setattr(supervisor, 'supervisor_busy', lambda root: False)
    with pytest.raises(RuntimeError, match='정상 종료를 확인'):
        deployment.stop(tmp_path, asgi=True)


@pytest.mark.parametrize("path", ["src/google-oauth.local.json", "web/client_secret_fake.json",
                                  "src/autograde/Client_Secret.json", "web/public/GOOGLE-OAUTH.LOCAL.JSON"])
def test_google_credential_files_do_not_enter_a_release_even_if_tracked(path):
    assert not deployment._source_name(path)


def test_google_kit_requires_opt_in_before_install_or_upgrade(profile, tmp_path):
    manifest = dict.fromkeys(deployment.GOOGLE_PLUGIN_FILES, "file")
    manifest[deployment.SERVER_REQUIREMENTS] = "lock"
    requirements = tmp_path / deployment.SERVER_REQUIREMENTS
    requirements.parent.mkdir()
    requirements.write_text("uvicorn==0.54.0\n# google-auth==2\nrequests==2\n")
    deployment.require_google_runtime(profile, tmp_path, manifest)
    enabled = dict(profile, google_client_enabled=True)
    with pytest.raises(ValueError, match="--with-google"):
        deployment.require_google_runtime(enabled, tmp_path, manifest)
    requirements.write_text("google-auth==2\nrequests==2\n")
    deployment.require_google_runtime(enabled, tmp_path, manifest)
    with pytest.raises(ValueError, match="플러그인"):
        deployment.require_google_runtime(enabled, tmp_path, {})
    del manifest['src/autograde/google_provider.py']
    with pytest.raises(ValueError, match="플러그인"):
        deployment.require_google_runtime(enabled, tmp_path, manifest)
    with pytest.raises(ValueError, match='Incomplete institution Google plugin'):
        deployment._check_term_wheel(tmp_path, "omitted.whl", manifest)


def test_google_setup_check_is_offline_and_does_not_echo_credentials(profile, monkeypatch, capsys):
    root = Path(profile["install_dir"])
    root.mkdir()
    with pytest.raises(ValueError, match="선택하지"):
        deployment.check_google_client(root, profile)
    profile = dict(profile, google_client_enabled=True)
    pilot = root / "pilot.csv"
    pilot.write_text(deployment.render_installation(profile, ROOT, root)["pilot.csv"])
    client = root / "google-oauth.local.json"
    uri = profile['web_url'] + "/auth/google/callback"
    secret = "synthetic-never-printed"
    # Execute the real installed-interpreter check, supplying the source path
    # only for this test interpreter, as no installation exists in this test.
    def run(command, **kw):
        assert kw['capture'] and secret not in str(command)
        assert command[1:3] == ['-IB', '-c']
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        process = subprocess.run([sys.executable, '-B', *command[2:]], env=env,
                                 capture_output=True, text=True, timeout=15)
        if process.returncode:
            raise RuntimeError(process.stderr)
    monkeypatch.setattr(deployment, "execute", run)
    for action in ("missing", "malformed", "wrong_uri", "permissions", "ok"):
        if action != "missing":
            data = {"web": {"client_id": "test", "client_secret": secret,
                            "redirect_uris": [uri if action != "wrong_uri" else profile["api_url"]]}}
            client.write_text(secret if action == "malformed" else json.dumps(data))
            client.chmod(0o644 if action == "permissions" else 0o600)
        if action == "ok" or (action == "permissions" and os.name == "nt"):
            result = deployment.check_google_client(root, profile)
            assert result["google_client_ready"] and result["redirect_uri"] == uri
            assert result["network_checked"] is False and secret not in str(result)
        else:
            with pytest.raises(ValueError, match="google-oauth.local.json") as denied:
                deployment.check_google_client(root, profile)
            assert secret not in str(denied.value)
    assert not (root / "data").exists()
    output = capsys.readouterr()
    assert secret not in output.out + output.err
