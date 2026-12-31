"""Exercise first setup through the deployment CLI without installing or starting services."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pytest


pytestmark = pytest.mark.skipif(os.name != 'posix', reason='private POSIX installation')
ROOT = Path(__file__).resolve().parents[2]
DB = 'data/instructor-identities.sqlite3'
ADMIN = ('--username', 'fixture.owner', '--name', 'Fixture Owner')

# Only the source location and the password prompt are synthetic. The CLI must
# parse pilot.csv, create its directories and initialize the real account store.
IDENTITY = """
import getpass, secrets, sys
sys.path.insert(0, sys.argv[1])
from autograde.instructor_identity_cli import main
password = secrets.token_urlsafe(28)
answers = iter([password, password if sys.argv[2] == 'match' else 'mismatch'])
getpass.getpass = lambda prompt: next(answers)
raise SystemExit(main(sys.argv[3:]))
"""


def _snapshot(root):
    def stamp(p):
        info = p.lstat()
        return info.st_ino, info.st_mode, info.st_size, info.st_ctime_ns, info.st_mtime_ns
    return {p.relative_to(root): stamp(p) for p in (root, *root.rglob('*'))}


@pytest.fixture
def setup(monkeypatch, capfd):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts/deploy'))
    import deploy
    import supervisor
    from deployment_config import validate_profile

    # Use a short real path for the Unix socket length limit, also on macOS.
    with tempfile.TemporaryDirectory(prefix='ag-init-', dir=Path('/tmp').resolve()) as temp:
        root = Path(temp) / 'installed'
        root.mkdir(mode=0o700)
        profile = validate_profile({
            'schema': 'autograde.deployment.v1', 'deployment': 'institution', 'platform': 'ubuntu',
            'installation_id': 'test-campus', 'install_dir': str(root),
            'web_url': 'https://classroom.example.edu', 'api_url': 'https://api.classroom.example.edu',
            'runner_image': 'registry.example.edu/grader/fixed@sha256:' + 'a' * 64,
            'tls_certificate': str(root.parent / 'certificate.pem'), 'tls_key': str(root.parent / 'key.pem'),
            'allowed_cidrs': ['192.168.50.0/24'], 'course_keys': [], 'worker_count': 4,
        })
        for directory in (*deploy.RUNTIME_DIRECTORIES, 'data', '.venv/bin', 'source/config'):
            (root / directory).mkdir(parents=True, mode=0o700, exist_ok=True)
        source = root / 'source'
        for name in ('nginx-autograde-portal.conf.example', 'nginx-autograde-next.locations.conf.example'):
            shutil.copyfile(ROOT / 'config' / name, source / 'config' / name)
        deploy.write_json(root / 'deployment.json', profile)
        deploy.write_private(root / 'pilot.csv', deploy.render_installation(profile, source, root)['pilot.csv'])

        # Model just the immutable artifacts checked by _check_installed_copy.
        (root / '.venv/bin/python').symlink_to(sys.executable)
        names = ('src/autograde/synthetic.py', 'scripts/deploy/first_admin.py')
        for name in names:
            deploy.write_private(source / name, '# fixture')
        deploy.write_private(root / '.venv/lib/python3.12/site-packages/autograde/synthetic.py', '# fixture')
        for name in ('node_modules/next/dist/bin/next', '.next/BUILD_ID', '.next/server/app/page.js',
                     '.next/server/app/student/page.js', '.next/server/app/healthz/route.js',
                     '.next/static/ui.js', '.next/static/ui.css'):
            deploy.write_private(source / 'web' / name, 'fixture')

        def snapshot(directory, *, installed_snapshot):
            assert installed_snapshot and directory == source
            return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in names}

        manifest = snapshot(source, installed_snapshot=True)
        deploy.write_json(source / deploy.EXPORT_MANIFEST, manifest)
        state = {'status': 'installed', 'source_manifest': manifest, 'release_id': deploy.release_id(profile, manifest),
                 'web_runtime_sha256': deploy.web_runtime_digest(root)}
        deploy.write_json(root / 'installation.json', state)
        monkeypatch.setattr(deploy, 'source_files', snapshot)
        monkeypatch.setattr(deploy, 'check_platform', lambda selected: None)
        context = SimpleNamespace(root=root, deploy=deploy, supervisor=supervisor, state=state,
                                  calls=[], confirmation='match')
        execute = deploy.execute

        def invoke_identity(argv, **kwargs):
            assert argv[:6] == [root / '.venv/bin/python', '-IB', '-m', 'autograde.instructor_identity_cli',
                                '--config', root / 'pilot.csv']
            assert kwargs.get('initial_identity')
            context.calls.append(argv[6])
            return execute([sys.executable, '-IB', '-c', IDENTITY, ROOT / 'src',
                            context.confirmation, *argv[4:]], **kwargs)

        def cli(command, *args, success=True):
            result = deploy.main([command, '--profile', str(root / 'deployment.json'), *args])
            out, err = capfd.readouterr()
            assert result == (0 if success else 1), (out, err)
            assert not (err if success else out)
            assert all(value not in out + err for value in ('fixture.owner', 'Fixture Owner', 'user_id'))
            body = json.loads(out if success else err)
            assert body['ok'] is success
            return body['result'] if success else body['message']

        monkeypatch.setattr(deploy, 'execute', invoke_identity)
        context.cli = cli
        yield context


def _status(setup, expected, step):
    before = _snapshot(setup.root)
    assert setup.cli('setup-status') == {'first_admin': expected, 'next_step': step, 'will_change': False}
    assert _snapshot(setup.root) == before


def test_initial_admin_and_reentry_preserve_exactly_one_account(setup):
    from autograde.instructor_identity import InstructorIdentityStore

    _status(setup, 'create', 'init-admin')
    _status(setup, 'create', 'init-admin')
    result = setup.cli('init-admin', *ADMIN)
    assert result['first_admin'] == 'ready' and result['account_created'] is True
    assert 'MFA' in result['next_step']
    _status(setup, 'ready', 'start')
    setup.supervisor.check_first_start(setup.root, setup.state)
    before = _snapshot(setup.root)
    for username in ('fixture.owner', 'second.owner'):
        assert setup.cli('init-admin', '--username', username, '--name', 'Other Owner') == {
            'first_admin': 'ready', 'account_created': False, 'next_step': 'start'}
    assert _snapshot(setup.root) == before
    assert setup.calls == ['init', 'create']
    account, = InstructorIdentityStore(setup.root / DB).list_accounts()
    assert account['active'] and account['role'] == 'admin' and account['display_name'] == 'Fixture Owner'


def test_password_confirmation_failure_retries_only_create(setup):
    setup.confirmation = 'mismatch'
    assert 'setup-status' in setup.cli('init-admin', *ADMIN, success=False)
    _status(setup, 'resume', 'init-admin')
    inode = (setup.root / DB).stat().st_ino
    with pytest.raises(ValueError, match='setup-status'):
        setup.supervisor.check_first_start(setup.root, setup.state)
    setup.confirmation = 'match'
    assert setup.cli('init-admin', *ADMIN)['account_created'] is True
    assert (setup.root / DB).stat().st_ino == inode
    assert setup.calls == ['init', 'create', 'create']
    _status(setup, 'ready', 'start')


@pytest.mark.parametrize('command', ['start', 'proxy-start'])
def test_early_service_commands_reject_before_creating_runtime_state(setup, command, monkeypatch):
    monkeypatch.setattr(setup.deploy, 'status', lambda root: {'running': False})
    monkeypatch.setattr(setup.deploy, '_check_listener_ports', lambda ports: pytest.fail('must not probe ports'))
    before = _snapshot(setup.root)
    assert 'setup-status' in setup.cli(command, success=False)
    assert _snapshot(setup.root) == before
    _status(setup, 'create', 'init-admin')


def test_first_start_does_not_open_live_or_preexisting_installations(setup, monkeypatch):
    import first_admin

    monkeypatch.setattr(first_admin, 'check_admin', lambda root: pytest.fail('must not read identity DB'))
    setup.supervisor.check_first_start(setup.root, {'source_manifest': {}})
    (setup.root / 'run/supervisor.lock').touch(mode=0o600)
    setup.supervisor.check_first_start(setup.root, setup.state)


@pytest.mark.parametrize('change', [{'status': 'restore-pending'}, {'for_restore': True}])
def test_restore_target_never_provisions_an_identity(setup, change):
    setup.deploy.write_json(setup.root / 'installation.json', {**setup.state, **change})
    _status(setup, 'restore-pending', 'restore')
    assert 'restore' in setup.cli('init-admin', *ADMIN, success=False)
    assert not setup.calls and not any((setup.root / 'data').iterdir())


def test_setup_lock_and_busy_then_stale_supervisor_lock(setup):
    import fcntl

    with (setup.root / 'installation.json').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        setup.cli('setup-status', success=False)
        setup.cli('init-admin', *ADMIN, success=False)
    _status(setup, 'create', 'init-admin')
    with (setup.root / 'run/supervisor.lock').open('xb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _status(setup, 'service-active', 'status')
        setup.cli('init-admin', *ADMIN, success=False)
    _status(setup, 'review', 'review')
    setup.cli('init-admin', *ADMIN, success=False)
    assert not setup.calls


@pytest.mark.parametrize('path', ['run/control.sock', 'logs/previous.log', DB + '-wal', 'data/previous.sqlite3'])
def test_prior_service_and_unknown_database_files_are_preserved(setup, path):
    setup.deploy.write_private(setup.root / path, 'previous')
    before = _snapshot(setup.root)
    if path == 'run/control.sock':
        _status(setup, 'service-active', 'status')
    else:
        _status(setup, 'review', 'review')
    setup.cli('init-admin', *ADMIN, success=False)
    assert not setup.calls and _snapshot(setup.root) == before


@pytest.mark.parametrize('path', ['installation.json', 'pilot.csv', 'source/src/autograde/synthetic.py',
                                  'source/web/.next/BUILD_ID', 'run/upgrade.json'])
def test_modified_installation_fails_before_provisioning(setup, path):
    setup.deploy.write_private(setup.root / path, '[]')
    before = _snapshot(setup.root)
    setup.cli('setup-status', success=False)
    setup.cli('init-admin', *ADMIN, success=False)
    assert not setup.calls and _snapshot(setup.root) == before


@pytest.mark.parametrize('path', ['installation.json', 'pilot.csv', 'run/control.sock', DB])
def test_setup_rechecks_state_after_lengthy_integrity_verification(setup, monkeypatch, path):
    verify = setup.deploy._check_installed_copy

    def concurrent_change(*args):
        verify(*args)
        setup.deploy.write_json(setup.root / path, {**setup.state, 'status': 'restore-pending'})

    monkeypatch.setattr(setup.deploy, '_check_installed_copy', concurrent_change)
    setup.cli('init-admin', *ADMIN, success=False)
    assert not setup.calls


@pytest.mark.parametrize('failure', ['timeout', 'no-init', 'no-create'])
def test_failed_or_unverified_child_never_reports_success_or_leaks_arguments(setup, failure, monkeypatch):
    execute = setup.deploy.execute

    def failed_child(argv, **kwargs):
        if failure == 'timeout':
            raise subprocess.TimeoutExpired(['fixture.owner', 'Fixture Owner'], timeout=1)
        if failure != 'no-' + argv[6]:
            return execute(argv, **kwargs)

    monkeypatch.setattr(setup.deploy, 'execute', failed_child)
    assert 'setup-status' in setup.cli('init-admin', *ADMIN, success=False)
    _status(setup, 'resume' if failure == 'no-create' else 'create', 'init-admin')
    assert setup.calls == (['init'] if failure == 'no-create' else [])
