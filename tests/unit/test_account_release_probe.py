"""Test the account release trial's gates without starting any server or using real media."""
from email.message import Message
from hashlib import sha256
from importlib import import_module
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


@pytest.fixture(scope='module')
def qa():
    if sys.platform not in ('darwin', 'linux'):
        pytest.skip('The isolated institution trials require POSIX')
    paths = sys.path[:]
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'isolated'))
        return import_module('check_account_release')
    finally:
        sys.path[:] = paths


@pytest.mark.parametrize('mode', ['install', 'update'])
def test_older_station_restored_even_if_the_new_browser_trial_stops(qa, mode):
    original = [(module, key, getattr(module, key))
                for module in (qa.install, qa.upgrade)
                for key in ('compact_release', '_proxy', '_portal_navigation', 'verify_recovered')]
    original.extend([(qa.switch, 'compact_release', qa.switch.compact_release),
                     (qa.upgrade, 'COMPACT_RELEASES', qa.upgrade.COMPACT_RELEASES)])
    assert 55 not in qa.upgrade.COMPACT_RELEASES
    with pytest.raises(RuntimeError, match='stop disposable trial'):
        with qa.account_checks(mode, {}):
            assert 55 in qa.upgrade.COMPACT_RELEASES
            assert qa.install.release_for(SimpleNamespace(release=55)) is qa.current
            assert qa.switch.reviewed_pair(55) == (qa.prior, qa.current)
            with pytest.raises(KeyError):
                qa.switch.compact_release(53)
            raise RuntimeError('stop disposable trial')
    assert all(getattr(module, key) is value for module, key, value in original)
    with pytest.raises(ValueError):
        qa.install.release_for(SimpleNamespace(release=55))


@pytest.mark.parametrize('mode,starting', [('install', [55, 55]), ('update', [54, 54, 55, 54])])
@pytest.mark.parametrize('fault', ['none', 'no-rollback-or-restore', 'wrong-last-release', 'missing-denial'])
def test_receipt_requires_every_live_start_and_restricted_faculty_result(qa, mode, starting, fault):
    report = {}
    if fault == 'no-rollback-or-restore':
        starting = starting[:-1]
    if fault == 'wrong-last-release':
        starting = [*starting[:-1], 55 if mode == 'update' else 54]

    def run():
        with qa.account_checks(mode, report):
            report['starts'] = [dict(release=f'R10.49.{r}') for r in starting]
            report['admin'] = dict(grant_from_backup=True)
            report['faculty_history_denied'] = 200 if fault == 'missing-denial' else 403

    if fault == 'none':
        run()
    else:
        with pytest.raises(AssertionError):
            run()


def login_headers(number):
    key = 'autograde_instructor_entry' if number == 55 else 'autograde_instructor_session'
    path = '/instructor/login' if number == 55 else '/'
    return f'{key}=temporary; Path={path}; Max-Age=600; Secure; SameSite=Strict; HttpOnly'


@pytest.mark.parametrize('number', [54, 55])
def test_form_cookie_and_rollback_are_distinct_and_the_value_is_never_reported(qa, number):
    headers = Message()
    headers['Set-Cookie'] = login_headers(number)
    safe = qa.accounts._login_cookie(headers, number)
    assert safe['split'] == (number == 55)
    assert all(safe[k] is True for k in ('secure', 'strict', 'http_only'))
    assert 'temporary' not in str(safe)
    with pytest.raises(AssertionError):
        qa.accounts._login_cookie(headers, 109 - number)
    headers['Set-Cookie'] = login_headers(109 - number)
    with pytest.raises(ValueError):
        qa.accounts._login_cookie(headers, number)


@pytest.mark.parametrize('before,after', [
    ('/instructor/login', '/'), ('; Secure', ''), ('; HttpOnly', ''), ('Strict', 'Lax'),
    ('temporary', ''), ('600', '601'), ('; Secure', '; Domain=localhost; Secure')])
def test_reject_a_broadened_or_unprotected_login_cookie(qa, before, after):
    headers = Message()
    headers['Set-Cookie'] = login_headers(55).replace(before, after)
    with pytest.raises(AssertionError):
        qa.accounts._login_cookie(headers, 55)


@pytest.mark.parametrize('number', [54, 55])
@pytest.mark.parametrize('fault', ['none', 'installer', 'compact', 'setup', 'operator', 'inventory'])
def test_installation_stages_only_reviewed_bytes(tmp_path, qa, monkeypatch, number, fault):
    root = tmp_path.resolve()
    work = root / 'work'
    work.mkdir()
    edition = 'standard'
    target = 'macos-arm64'
    manifest = root / f'docs/testing/assets/compact{number}/SHA256SUMS'
    manifest.parent.mkdir(parents=True)
    kit = f'Autograde-Compact-{edition}-{target}.zip'
    manifest.write_text(f'{sha256(b"compact").hexdigest()}  {kit}\n')
    spec = qa.VERSIONS[number]
    delivery = f'Autograde-Server-{spec.VERSION}'
    archive = root / delivery / f'{delivery}-{edition}-{target}.zip'
    archive.parent.mkdir()
    with ZipFile(archive, 'w') as package:
        for filename, source in ((kit, 'compact'), ('Autograde-Setup.pyz', 'setup'),
                                 ('Autograde-Operate.pyz', 'operator'), ('START.html', 'page')):
            package.writestr(filename, 'mismatch' if source == fault else source)
    monkeypatch.setattr(qa, 'ROOT', root)
    monkeypatch.setitem(spec.DELIVERIES, archive.name, sha256(archive.read_bytes()).hexdigest())
    monkeypatch.setattr(spec, 'SUMS_PIN', sha256(manifest.read_bytes()).hexdigest())
    monkeypatch.setattr(spec, 'SETUP_PIN', sha256(b'setup').hexdigest())
    monkeypatch.setattr(spec, 'OPERATIONS_PIN', sha256(b'operator').hexdigest())
    if fault == 'installer':
        archive.write_bytes(b'different')
    if fault == 'inventory':
        manifest.write_bytes(b'different')
    if fault == 'none':
        staged = qa.inputs(root, work, number, edition, target)
        assert staged.release == number
        assert staged.page.read_bytes() == b'page'
        assert staged.tool.read_bytes() == b'setup'
        assert staged.operations.read_bytes() == b'operator'
        assert (staged.kits / kit).read_bytes() == b'compact'
    else:
        with pytest.raises(ValueError if fault == 'installer' else AssertionError):
            qa.inputs(root, work, number, edition, target)
