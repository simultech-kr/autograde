"""Rehearse interrupted first administrator creation without starting any services."""
from contextlib import closing
import os
import sqlite3
import subprocess
import sys

import pytest

if os.name != 'posix':
    pytest.skip('Private Ubuntu installations', allow_module_level=True)

from autograde import instructor_identity_cli as cli
from autograde.instructor_identity import InstructorIdentityStore
from scripts.deploy import first_admin
from scripts.deploy.deployment_config import RUNTIME_DIRECTORIES

DB = 'instructor-identities.sqlite3'
CREATE = ['create', '--username', 'sample-owner', '--name', 'Sample Operator', '--role', 'admin']
PASSWORD = 'Synthetic local trial fixture'


@pytest.fixture
def root(tmp_path):
    # Use the actual installer layout. URI delimiters must stay part of the path.
    folder = tmp_path.resolve() / '교육 #1?'
    folder.mkdir(mode=0o700)
    for name in (*RUNTIME_DIRECTORIES, 'data'):
        (folder / name).mkdir(parents=True, mode=0o700)
    (folder / 'pilot.csv').write_text(
        'key,value\ncourse_key,come2201\ndata_root,data\n'
        'public_base_url,http://127.0.0.1:18080\nlisten,127.0.0.1\nport,18080\n'
        'web_public_base_url,http://127.0.0.1:18081\nweb_port,18081\n'
        'instructor_auth_mode,personal\ninstructor_assignment_web_enabled,true\n')
    return folder


def run_cli(root, *args):
    return cli.main(['--config', str(root / 'pilot.csv'), *args])


def inventory(root):
    return {path: (path.lstat().st_ino, path.lstat().st_mode, path.lstat().st_mtime_ns,
                   path.lstat().st_ctime_ns, path.read_bytes() if path.is_file() else None)
            for path in root.rglob('*')}


def read_twice(root, expected):
    initial = inventory(root)
    for _ in range(2):
        assert first_admin.check_admin(root) == expected
        assert inventory(root) == initial


@pytest.fixture
def initialized(root):
    assert run_cli(root, 'init') == 0
    return root / 'data' / DB


def test_fresh_and_interrupted_real_cli_resume(root, monkeypatch, capsys):
    read_twice(root, 'create')
    assert run_cli(root, 'init') == 0
    submitted = iter([PASSWORD, 'mismatched', PASSWORD, PASSWORD])
    monkeypatch.setattr(cli.getpass, 'getpass', lambda _: next(submitted))
    assert run_cli(root, *CREATE) == 2
    read_twice(root, 'resume')
    assert run_cli(root, *CREATE) == 0
    capsys.readouterr()
    read_twice(root, 'ready')
    assert capsys.readouterr() == ('', '')
    accounts = InstructorIdentityStore(root / 'data' / DB).list_accounts()
    assert len(accounts) == 1 and accounts[0]['username'] == 'sample-owner'


@pytest.mark.parametrize('assistant_first', [True, False])
def test_ready_remains_distinct_from_mfa_and_existing_courses(root, initialized, assistant_first):
    store = InstructorIdentityStore(initialized)
    store.create('owner', 'Owner', 'admin', PASSWORD)
    if assistant_first:
        store.create('helper', 'Assistant', 'assistant', PASSWORD)
        read_twice(root, 'ready')
    store.prepare_browser_auth()
    (root / 'data' / 'state.sqlite3').write_bytes(b'course storage')
    (root / 'logs' / 'supervisor.log').write_text('previous session')
    read_twice(root, 'ready')


@pytest.mark.parametrize('change', [
    'DROP TABLE instructor_grants', 'PRAGMA application_id=0', 'PRAGMA user_version=2',
    'ALTER TABLE instructors ADD COLUMN unexpected BLOB', 'CREATE TABLE foreign_table(id TEXT)',
    'CREATE VIEW accounts AS SELECT * FROM instructors',
    'CREATE TRIGGER other AFTER INSERT ON instructors BEGIN SELECT 1; END',
    'INSERT INTO instructor_grants VALUES ("missing", "course")',
    'INSERT INTO instructor_identity_audit VALUES (1,"disabled","missing",NULL,"local","past")',
    'INSERT INTO instructors VALUES ("missing","admin","Admin","admin","invalid",1,1)',
])
def test_only_actual_initial_schema_and_pristine_rows_are_resumable(root, initialized, change):
    with closing(sqlite3.connect(initialized)) as db:
        db.execute('PRAGMA foreign_keys=OFF')
        db.execute(change)
        db.commit()
    read_twice(root, 'review')


@pytest.mark.parametrize('role', ['instructor', 'admin'])
def test_no_first_admin_replay_for_used_or_disabled_store(root, initialized, role):
    store = InstructorIdentityStore(initialized)
    store.create('prior', 'Previous', role, PASSWORD)
    if role == 'admin':
        with closing(sqlite3.connect(initialized)) as db:
            db.execute('UPDATE instructors SET active=0')
            db.commit()
    read_twice(root, 'review')


@pytest.mark.parametrize('statement', [
    "INSERT INTO instructor_access_roles SELECT user_id, 'assistant' FROM instructors",
    "UPDATE instructors SET password_hash=''",
    "UPDATE instructors SET revision=0",
    "DELETE FROM instructor_identity_audit",
])
def test_inconsistent_admin_is_not_ready(root, initialized, statement):
    store = InstructorIdentityStore(initialized)
    store.create('owner', 'Owner', 'admin', PASSWORD)
    store.prepare_browser_auth()
    with closing(sqlite3.connect(initialized)) as db:
        db.execute(statement)
        db.commit()
    read_twice(root, 'review')


@pytest.mark.parametrize('sidecar', ['-wal', '-shm', '-journal', '-mjAAAA'])
@pytest.mark.parametrize('main_file', [True, False])
def test_sidecar_never_opens_database(root, initialized, sidecar, main_file, monkeypatch):
    if not main_file:
        initialized.unlink()
    initialized.with_name(DB + sidecar).write_bytes(b'do not replay')
    monkeypatch.setattr(first_admin.sqlite3, 'connect', lambda *a, **k: pytest.fail('unexpected open'))
    read_twice(root, 'review')


@pytest.mark.parametrize('name', [
    'data/state.sqlite3', 'data/cache/content', 'data/instructor-mfa.key', 'data/.operations',
    'data/workspaces/existing', 'run/supervisor.lock', 'run/nginx/body/payload',
    'logs/web.log', 'run/upgrade.json',
])
@pytest.mark.parametrize('setup_started', [True, False])
def test_prior_operation_prohibits_registration(root, name, setup_started):
    if setup_started:
        assert run_cli(root, 'init') == 0
    path = root / name
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.write_text('retain')
    read_twice(root, 'review')


@pytest.mark.parametrize('path', ['.', 'data', 'data/' + DB, 'data/reports', 'run/nginx/body', 'logs'])
def test_symlinks_never_followed(root, initialized, path):
    original = root / path
    outside = root.parent / 'outside'
    original.rename(outside)
    original.symlink_to(outside)
    assert first_admin.check_admin(root) == 'review'
    assert outside.exists() and original.is_symlink()


@pytest.mark.parametrize('mode', [0o000, 0o400, 0o644, 0o666])
def test_no_inspection_of_insecure_or_unusable_database(root, initialized, mode):
    initialized.chmod(mode)
    assert first_admin.check_admin(root) == 'review'


@pytest.mark.parametrize('name', ['.', 'data', 'data/cache', 'run', 'logs'])
def test_public_directories_need_review(root, initialized, name):
    (root / name).chmod(0o755)
    assert first_admin.check_admin(root) == 'review'


@pytest.mark.parametrize('bad', ['hardlink', 'dangling', 'empty', 'corrupt', 'fifo'])
def test_unsafe_or_broken_identity_file(root, initialized, bad):
    if bad == 'hardlink':
        os.link(initialized, root.parent / 'linked')
    elif bad == 'dangling':
        initialized.unlink()
        initialized.symlink_to(root.parent / 'missing')
    elif bad == 'fifo':
        initialized.unlink()
        os.mkfifo(initialized, mode=0o600)
    else:
        initialized.write_bytes(b'' if bad == 'empty' else b'not an identity store')
    assert first_admin.check_admin(root) == 'review'


def test_file_replacement_during_probe_is_detected(root, initialized, monkeypatch):
    inspect = first_admin._identity

    def replace(path):
        state = inspect(path)
        path.rename(root.parent / 'first')
        InstructorIdentityStore(path).initialize()
        return state

    monkeypatch.setattr(first_admin, '_identity', replace)
    assert first_admin.check_admin(root) == 'review'


def test_journal_appearing_after_probe_blocks_resume(root, initialized, monkeypatch):
    inspect = first_admin._identity

    def write_journal(path):
        state = inspect(path)
        path.with_name(DB + '-journal').write_text('pending change')
        return state

    monkeypatch.setattr(first_admin, '_identity', write_journal)
    assert first_admin.check_admin(root) == 'review'


def test_standalone_python_without_installed_server(root, initialized):
    code = ('from pathlib import Path; import runpy,sys; '
            'print(runpy.run_path(sys.argv[1])["check_admin"](Path(sys.argv[2])))')
    proc = subprocess.run([sys.executable, '-ISB', '-c', code, first_admin.__file__, root],
                          cwd=root, capture_output=True, check=True, timeout=10)
    assert proc.stdout == b'resume\n' and not proc.stderr
