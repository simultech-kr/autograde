import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat

import pytest

from autograde import portal_ui_config
from autograde.pilot_config import load_pilot_config, NextResultsPolicy
from test_next_results_policy import config

SPEC = importlib.util.spec_from_file_location('configure_portal_ui', Path(__file__).parents[2] / 'scripts/configure_portal_ui.py')
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def _sections(path):
    from autograde.course_admin import CourseAdminService
    from autograde.platform_state import PlatformStateStore
    root = path.parent / 'state'
    root.mkdir()
    state = PlatformStateStore(root / 'state.sqlite3', initialize=False)
    state.migrate(seed_pilot_courses=False)
    admin = CourseAdminService(state)
    a, b, c = [admin.create_course(code='py101', name='파이썬 입문', year=2026, semester='2',
                                   section=section)['course_key'] for section in ('01', '02', '03')]
    for key in (a, b):
        admin.set_status(key, 'active')
    return a, b, c


def test_installed_course_opt_in_hot_reload_add_remove_and_last_section(tmp_path, capsys):
    path = config(tmp_path / 'pilot.csv', enabled='false', courses=None)
    policy = NextResultsPolicy(load_pilot_config(path))
    with pytest.raises(ValueError, match='수업 DB'):
        module.list_courses(path)
    assert not (tmp_path / 'state').exists()
    a, b, c = _sections(path)
    def cli(*args):
        module.main(['--config', str(path), *args])
        return json.loads(capsys.readouterr().out)
    result = cli('--list')
    assert [row['course_key'] for row in result['courses']] == [a, b, c]
    assert not result['enabled'] and not any(row['next_results'] for row in result['courses'])
    for key in (c, 'py101', 'other', '*'):
        with pytest.raises(SystemExit):
            cli('--enable', key, '--apply')
        capsys.readouterr()
    assert not policy()
    assert not cli('--enable', a)['applied'] and not policy()
    assert cli('--enable', a, '--apply')['applied'] and policy() == {a}
    assert cli('--enable', b, '--apply')['applied'] and policy() == {a, b}
    assert cli('--enable', b, '--apply')['unchanged']
    assert cli('--disable', a, '--apply')['applied'] and policy() == {b}
    assert cli('--disable', b, '--apply')['applied'] and not policy()
    assert 'instructor_next_course_keys' not in path.read_text()
    assert not cli('--list')['enabled']


def test_opt_in_does_not_silently_reopen_disabled_sections(tmp_path):
    path = config(tmp_path / 'pilot.csv', enabled='false')
    a, _, _ = _sections(path)
    assert set(module.list_courses(path)['unknown_keys']) == {'come2201', 'come3105'}
    module.configure(path, [a], action='enable', apply=True)
    assert NextResultsPolicy(load_pilot_config(path))() == {a}


def test_external_edit_during_selection_is_preserved(tmp_path, monkeypatch):
    path = config(tmp_path / 'pilot.csv', enabled='false')
    def edit(_):
        config(path, enabled='true', courses='other')
        return {'py101': {'status': 'active'}}
    monkeypatch.setattr(module, 'catalog', edit)
    with pytest.raises(ValueError, match='변경'):
        module.configure(path, ['py101'], apply=True, action='enable')
    assert NextResultsPolicy(load_pilot_config(path))() == {'other'}


def test_preview_then_apply_preserves_other_settings_and_exact_backup(tmp_path):
    path = config(tmp_path / 'portal.local', enabled='false', courses=None)
    before = path.read_bytes()
    policy = NextResultsPolicy(load_pilot_config(path))
    assert policy() == frozenset()
    values = dict(load_pilot_config(path).values)
    preview = module.configure(path, ['come2201', 'come3105'])
    assert not preview['applied'] and path.read_bytes() == before
    assert not list(tmp_path.glob('*backup*'))
    result = module.configure(path, ['come2201', 'come3105'], apply=True)
    assert result['applied'] and Path(result['backup']).read_bytes() == before
    after = load_pilot_config(path).values
    assert all(after[key] == value for key, value in values.items() if not key.startswith('instructor_next_'))
    assert policy() == {'come2201', 'come3105'}
    raw = path.read_bytes()
    assert module.configure(path, ['come2201', 'come3105'], apply=True)['unchanged']
    assert path.read_bytes() == raw and len(list(tmp_path.glob('*backup*'))) == 1


@pytest.mark.parametrize('keys', [[], ['come2201', 'come2201'], ['*'], ['../bad'], ['COME2201']])
def test_invalid_course_selection_never_changes_config(tmp_path, keys):
    path = config(tmp_path / 'portal.csv', enabled='false')
    before = path.read_bytes()
    with pytest.raises(ValueError):
        module.configure(path, keys, apply=True)
    assert path.read_bytes() == before


def test_failed_replace_keeps_original_and_backup(tmp_path, monkeypatch):
    path = config(tmp_path / 'portal.csv', enabled='false')
    before = path.read_bytes()
    def fail(*args):
        raise OSError('synthetic failure')
    monkeypatch.setattr(module.os, 'replace', fail)
    with pytest.raises(OSError):
        module.configure(path, ['come2201'], apply=True)
    assert path.read_bytes() == before
    assert next(tmp_path.glob('*backup*')).read_bytes() == before
    assert not list(tmp_path.glob('.portal-ui-*'))


def test_config_symlink_is_not_replaced(tmp_path):
    path = config(tmp_path / 'portal.csv', enabled='false')
    before = path.read_bytes()
    alias = tmp_path / 'alias.csv'
    alias.symlink_to(path)
    with pytest.raises(ValueError):
        module.configure(alias, ['come2201'], apply=True)
    assert alias.is_symlink() and path.read_bytes() == before


def test_web_writer_uses_reviewed_csv_and_callers_catalog(tmp_path, monkeypatch):
    path = config(tmp_path / 'pilot.csv', enabled='false', courses=None)
    before = path.read_text().replace('data_root,state', '"data_root","state"')
    raw = before.rstrip().replace('\n', '\r\n').encode('utf-8-sig')
    path.write_bytes(raw)
    path.chmod(0o640)
    original, revision = portal_ui_config.snapshot(path)
    assert original.source == path
    assert revision == hashlib.sha256(raw).hexdigest()
    monkeypatch.setattr(portal_ui_config, 'catalog', lambda _: pytest.fail('second DB connection'))

    def locked_catalog(config):
        assert config == original
        return {'intro': {'status': 'active'}, 'draft': {'status': 'draft'}}

    def enable(*keys, apply=True):
        return portal_ui_config.configure(
            path, keys, action='enable', apply=apply, expected_revision=revision, catalog_reader=locked_catalog)

    with pytest.raises(ValueError, match='운영 중'):
        enable('intro', 'draft')
    assert not enable('intro', apply=False)['applied']
    assert path.read_bytes() == raw and not list(tmp_path.glob('*backup*'))
    result = enable('intro')
    assert result['applied']
    backup = Path(result['backup'])
    assert backup.read_bytes() == raw
    if os.name == 'posix':
        assert stat.S_IMODE(backup.stat().st_mode) & 0o077 == 0
        assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert path.read_bytes() == raw.removesuffix(b'false') + b'true\r\ninstructor_next_course_keys,intro\r\n'
    assert NextResultsPolicy(original)() == {'intro'}
    assert not (tmp_path / 'state').exists()
    with pytest.raises(ValueError, match='변경'):
        enable('intro')  # A stale review cannot be accepted as a no-op.
    assert len(list(tmp_path.glob('*backup*'))) == 1


@pytest.mark.parametrize('apply', [False, True])
def test_revision_detects_unrelated_edit_before_catalog_or_writes(tmp_path, monkeypatch, apply):
    path = config(tmp_path / 'pilot.csv')
    previous = path.stat()
    _, revision = portal_ui_config.snapshot(path)
    edited = path.read_bytes().replace(b'data_root,state', b'data_root,other')
    path.write_bytes(edited)
    os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    monkeypatch.setattr(portal_ui_config.tempfile, 'NamedTemporaryFile',
                        lambda **_: pytest.fail('created a candidate for a stale review'))
    with pytest.raises(ValueError, match='변경'):
        portal_ui_config.configure(
            path, ['intro'], action='enable', expected_revision=revision, apply=apply,
            catalog_reader=lambda _: pytest.fail('read the wrong installation catalog'))
    assert path.read_bytes() == edited


def test_web_writer_preserves_editor_change_during_backup(tmp_path, monkeypatch):
    path = config(tmp_path / 'pilot.csv')
    _, revision = portal_ui_config.snapshot(path)
    edited = path.read_bytes().replace(b'come3105', b'come3205')
    persist = portal_ui_config._persist

    def edit_during_backup(file, raw):
        persist(file, raw)
        if '.ui-backup-' in file.name:
            path.write_bytes(edited)

    monkeypatch.setattr(portal_ui_config, '_persist', edit_during_backup)
    with pytest.raises(ValueError, match='변경'):
        portal_ui_config.configure(path, ['come2201'], action='disable', apply=True, expected_revision=revision)
    assert path.read_bytes() == edited
    assert not list(tmp_path.glob('.portal-ui-*'))


def test_stage_change_during_backup_does_not_replace_original(tmp_path, monkeypatch):
    path = config(tmp_path / 'pilot.csv')
    before = path.read_bytes()
    backup = portal_ui_config._backup

    def change_candidate(source, raw):
        saved = backup(source, raw)
        next(tmp_path.glob('.portal-ui-*')).write_bytes(raw.replace(b'come3105', b'come3205'))
        return saved

    monkeypatch.setattr(portal_ui_config, '_backup', change_candidate)
    with pytest.raises(ValueError, match='변경'):
        module.configure(path, ['come2201'], action='disable', apply=True)
    assert path.read_bytes() == before and not list(tmp_path.glob('.portal-ui-*'))


def test_failed_backup_leaves_no_incomplete_copy(tmp_path, monkeypatch):
    path = config(tmp_path / 'pilot.csv')
    before = path.read_bytes()
    persist = portal_ui_config._persist

    def fail(file, raw):
        if '.ui-backup-' in file.name:
            file.write(raw[:5])
            raise OSError('synthetic failure')
        persist(file, raw)

    monkeypatch.setattr(portal_ui_config, '_persist', fail)
    with pytest.raises(OSError):
        module.configure(path, ['come2201'], action='disable', apply=True)
    assert path.read_bytes() == before and set(tmp_path.iterdir()) == {path}


def test_config_hard_link_refused_for_read_and_write(tmp_path):
    path = config(tmp_path / 'pilot.csv')
    _, revision = portal_ui_config.snapshot(path)
    alias = tmp_path / 'linked.csv'
    alias.hardlink_to(path)
    with pytest.raises(ValueError):
        portal_ui_config.snapshot(path)
    with pytest.raises(ValueError):
        portal_ui_config.configure(path, ['come2201'], action='disable', apply=True, expected_revision=revision)
    assert alias.samefile(path) and not list(tmp_path.glob('*backup*'))


@pytest.mark.skipif(os.name != 'posix', reason='POSIX advisory lock')
def test_busy_configuration_fails_promptly_without_a_second_writer(tmp_path):
    import fcntl

    path = config(tmp_path / 'pilot.csv')
    before = path.read_bytes()
    with path.open('rb') as locked:
        fcntl.flock(locked, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match='변경'):
            module.configure(path, ['come2201'], action='disable', apply=True)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob('*backup*'))
