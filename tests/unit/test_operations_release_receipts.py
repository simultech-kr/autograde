"""Protocol, package and browser regressions invalidate a Mac .58 rehearsal."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys
from types import SimpleNamespace

import pytest

if sys.platform == 'win32':
    pytest.skip('The installation checks require POSIX file semantics', allow_module_level=True)

ROOT = Path(__file__).resolve().parents[2]
gate = SimpleNamespace(**run_path(str(ROOT / 'tests/isolated/check_operations_release_receipts.py')))
assets = ROOT / 'docs/testing/assets'
evidence = assets / 'ops-mac58'
base, current = gate.base, gate.current


def read(name):
    return gate.fit._object(base._read(evidence / name))


def pages():
    delivery = gate.fit._object(base._read(assets / 'operations58/delivery-checked.json'))
    assert delivery['checksums_sha256'] == current.DELIVERY_PIN and delivery['checked'] is True
    assert delivery['results'].keys() == set(current.DELIVERIES) - {current.UPDATE}
    result = {}
    for name, row in delivery['results'].items():
        assert row['sha256'] == current.DELIVERIES[name]
        result[name] = row['files']['START.html']
    return result


@pytest.mark.parametrize('edition', base.EDITIONS)
@pytest.mark.parametrize('mode', ['install', 'update'])
def test_mac_operations_and_student_menus_match_the_delivery(edition, mode):
    name = f'mac-{mode}/{edition}.json'
    report = read(name)
    base._exact(report, gate.expected(edition, mode, pages(), gate.vm.BOARD_TOOLS), name)
    board = report['operations_board']
    assert board['student_scores'] == report['course_start']['scoped_results']
    assert board['browser']['student_layouts'] == 3 * board['browser']['admin_layouts']
    assert board['browser']['widths'][-1] == 320
    assert report['navigation']['installed_menu']['scores'] == [60, 100]
    assert read('acceptance.json')['evidence_sha256'][name] == sha256(base._read(evidence / name)).hexdigest()


@pytest.mark.parametrize('path,value', [
    (['operations_board', 'anonymous'], 200),
    (['operations_board', 'teacher'], 200),
    (['operations_board', 'administrator'], 403),
    (['operations_board', 'logged_out'], 200),
    (['operations_board', 'no_store'], 1),
    (['operations_board', 'read_only'], False),
    (['operations_board', 'session_scope'], False),
    (['operations_board', 'nonrenewing'], False),
    (['operations_board', 'student_navigation'], False),
    (['operations_board', 'student_scores'], [60, 100]),
    (['operations_board', 'browser'], None),
    (['operations_board', 'browser', 'widths'], [1366, 1100, 768, 375]),
    (['operations_board', 'browser', 'student_layouts'], 10),
    (['operations_board', 'browser', 'admin_layouts'], 4),
    (['operations_board', 'browser', 'same_student_menu'], False),
    (['operations_board', 'browser', 'scheduled_refresh'], False),
    (['operations_board', 'cookie'], 'must never appear'),
    (['faculty_seat', 'browser', 'history_after_logout'], False),
    (['course_start', 'old_board_behavior_restored'], False),
    (['operator_status', 'upgraded', 'operations_sha256'], gate.prior.OPERATIONS_PIN),
    (['account_checks', 'starts', 2, 'wheel_sha256'], gate.prior.WHEEL),
    (['account_checks', 'starts', 3, 'release'], current.VERSION),
    (['account_checks', 'starts', 3, 'cookie', 'secure'], False),
    (['navigation', 'installed_menu', 'access', 'max_heading_movement_px'], 1),
    (['production_approved'], True),
])
def test_rejects_missing_or_weakened_checks(path, value):
    report = read('mac-update/standard.json')
    parent = report
    for field in path[:-1]:
        parent = parent[field]
    parent[path[-1]] = value
    with pytest.raises(ValueError):
        base._exact(report, gate.expected('standard', 'update', pages(), gate.vm.BOARD_TOOLS), 'review')


def test_wrong_prior_installer_or_maintenance_code_is_rejected(tmp_path):
    old = tmp_path / f'Autograde-Server-{gate.prior.VERSION}'
    old.mkdir()
    (old / f'{old.name}-standard-macos-arm64.zip').write_bytes(b'wrong installer')
    with pytest.raises(ValueError, match='Previous Mac installer'):
        gate.previous_installers(tmp_path / 'current')
    with pytest.raises(ValueError, match='maintenance scripts'):
        gate.expected('google', 'update', pages(), gate.vm.SEAT_TOOLS)


def test_stage_summary_binds_four_independent_trials(monkeypatch, tmp_path):
    previous = {name: digest for name, digest in gate.prior.DELIVERIES.items() if name.endswith('-macos-arm64.zip')}
    monkeypatch.setitem(gate.check.__globals__, 'previous_installers', lambda _: previous)
    monkeypatch.setattr(base, '_read_media', lambda *_: (pages(), gate.vm.BOARD_TOOLS))
    summary = gate.check(evidence, None, None)
    assert summary == read('acceptance.json')
    assert summary['installed_targets'] == ['macos-arm64']
    assert summary['production_approved'] is summary['external_google_account_tested'] is False
    assert summary['operations_layouts'] == 20 and summary['student_layouts'] == 60
    for mode in ('install', 'update'):
        folder = tmp_path / f'mac-{mode}'
        folder.mkdir()
        for edition in base.EDITIONS:
            name = f'{edition}.json'
            report = read(folder.name + '/' + name)
            if edition == 'google' and mode == 'update':
                report['navigation']['installed_menu']['teacher_layout_sha256'] = sha256(b'changed').hexdigest()
            (folder / name).write_text(json.dumps(report))
    with pytest.raises(ValueError, match='geometry changed'):
        gate.check(tmp_path, None, None)


@pytest.fixture
def trial(monkeypatch):
    # The isolated QA runner prepends its private helper paths; do not leak
    # those paths into other tests or require Chrome for this negative suite.
    monkeypatch.syspath_prepend(str(ROOT / 'tests/isolated'))
    import check_operations_release
    return check_operations_release


@pytest.mark.parametrize('url', [
    'http://127.0.0.1:18080', 'https://127.0.0.1:18080/other', 'https://example.invalid:18080',
])
def test_http_probe_never_sends_a_trial_cookie_outside_its_https_loopback_origin(trial, monkeypatch, url):
    monkeypatch.setattr(trial, 'HTTPSConnection', lambda *_a, **_kw: pytest.fail('connection attempted'))
    with pytest.raises(AssertionError):
        trial.board(SimpleNamespace(public_base_url=url, demo_tls_context=None), 'test=synthetic')


@pytest.mark.parametrize('defect', ['wrong_status', 'cookie', 'redirect', 'cache', 'type', 'payload'])
def test_rejected_teacher_cannot_receive_details_or_a_cacheable_response(trial, monkeypatch, defect):
    from unittest.mock import MagicMock

    web = SimpleNamespace(public_base_url='https://127.0.0.1:18080', demo_tls_context=None)
    connection = MagicMock()
    monkeypatch.setattr(trial, 'HTTPSConnection', lambda *_a, **_kw: connection)
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = 403
    response.headers = {'Cache-Control': 'no-store', 'Content-Type': 'application/json'}
    response.read.return_value = b'{"error":{}}'
    trial.board(web, 'test=synthetic', expected=403)
    connection.request.assert_called_once_with('GET', '/instructor/operations/status',
                                               headers={'Cookie': 'test=synthetic'})
    if defect == 'wrong_status':
        response.status = 200
    elif defect == 'payload':
        response.read.return_value = b'{"error":{},"inventory":{"data":[]}}'
    else:
        key = {'cookie': 'Set-Cookie', 'redirect': 'Location', 'cache': 'Cache-Control', 'type': 'Content-Type'}[defect]
        response.headers[key] = 'unexpected'
    with pytest.raises(AssertionError):
        trial.board(web, 'test=synthetic', expected=403)
    assert connection.close.call_count == 2
