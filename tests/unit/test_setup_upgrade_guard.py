"""First-use commands and release maintenance share the same service lock."""
import hashlib
import json
import os
import subprocess
import sys

import pytest

if os.name != 'posix':
    pytest.skip('Institutional releases run on POSIX', allow_module_level=True)

import fcntl

from test_first_admin_deploy import ADMIN, _snapshot, _status, setup
from test_upgrade_release import _CRASH, _intact, _switch, campus, change, deploy


@pytest.fixture
def institution(setup, monkeypatch):
    root = setup.root
    profile = json.loads((root / 'deployment.json').read_bytes())
    profile.update(http_server='uvicorn-asgi', instructor_assignment_languages='python')
    deploy.write_json(root / 'deployment.json', profile)
    deploy.write_private(root / 'pilot.csv', deploy.render_installation(profile, root / 'source', root)['pilot.csv'])
    monkeypatch.setattr(deploy, '_check_listener_ports', lambda ports: pytest.fail('must not probe ports'))
    return setup


def _no_pending(instance):
    assert instance.cli('recover-upgrade') == {'status': 'no-pending-upgrade', 'started': False}


@pytest.mark.parametrize('stage', ['create', 'resume', 'ready'])
def test_release_commands_do_not_count_as_a_first_start(institution, stage):
    if stage == 'resume':
        institution.confirmation = 'mismatch'
        institution.cli('init-admin', *ADMIN, success=False)
    elif stage == 'ready':
        institution.cli('init-admin', *ADMIN)
    before = _snapshot(institution.root)
    _no_pending(institution)
    for command in ('upgrade', 'rollback'):
        assert 'setup-status' in institution.cli(command, success=False)
    assert _snapshot(institution.root) == before
    _status(institution, stage, 'start' if stage == 'ready' else 'init-admin')
    if stage != 'ready':
        with pytest.raises(ValueError, match='setup-status'):
            institution.supervisor.check_first_start(institution.root, institution.state)
        institution.confirmation = 'match'
        assert institution.cli('init-admin', *ADMIN)['account_created']
    _status(institution, 'ready', 'start')


@pytest.mark.parametrize('change_state', [{'status': 'restore-pending'}, {'for_restore': True}])
def test_release_commands_leave_the_restore_target_pristine(institution, change_state):
    root = institution.root
    deploy.write_json(root / 'installation.json', {**institution.state, **change_state})
    before = _snapshot(root)
    _no_pending(institution)
    for command in ('upgrade', 'rollback'):
        assert 'restore' in institution.cli(command, success=False)
    assert _snapshot(root) == before
    _status(institution, 'restore-pending', 'restore')


def test_concurrent_provisioning_blocks_maintenance_without_creating_locks(institution):
    before = _snapshot(institution.root)
    with (institution.root / 'installation.json').open('rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for command in ('upgrade', 'rollback', 'recover-upgrade'):
            assert '중지' in institution.cli(command, success=False)
    assert _snapshot(institution.root) == before
    _status(institution, 'create', 'init-admin')


def test_stopped_initialized_server_can_upgrade_and_rollback_without_an_old_lock(campus):
    root, profile, _ = campus
    marker = 'scripts/deploy/first_admin.py'
    (root / 'source' / marker).write_bytes(b'fixture')
    record = change._read(root / change.RECORD)
    manifest = record['source_manifest']
    manifest[marker] = hashlib.sha256(b'fixture').hexdigest()
    deploy.write_json(root / 'source' / deploy.EXPORT_MANIFEST, manifest)
    record['release_id'] = deploy.release_id(profile, manifest)
    deploy.write_json(root / change.RECORD, record)
    database = root / 'data/state.sqlite3'
    database.write_bytes(b'preserve course data')
    assert _switch(campus)['status'] == 'upgraded'
    _intact(campus, 'new')
    (root / 'run/supervisor.lock').unlink()
    assert _switch(campus, 'rollback')['status'] == 'rolled-back'
    _intact(campus)
    assert database.read_bytes() == b'preserve course data'


def test_interrupted_switch_without_a_lock_can_still_be_recovered(campus):
    root, _, _ = campus
    script = sys.modules[_switch.__module__].__file__
    result = subprocess.run([sys.executable, '-B', '-c', _CRASH, script, root, 'move1', 'upgrade'],
                            cwd=root.parent, capture_output=True, timeout=20)
    assert result.returncode == 93, result.stderr
    (root / 'run/supervisor.lock').unlink()
    assert _switch(campus, 'recover-upgrade')['status'] == 'previous-restored'
    _intact(campus)
