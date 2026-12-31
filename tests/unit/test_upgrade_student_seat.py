"""A portal-only update still requires two authenticated release identities."""
import json
import shutil
import sys

import pytest

if sys.platform == 'win32':
    pytest.skip('Institution upgrades run in Linux on WSL2', allow_module_level=True)

from test_upgrade_compatibility import (
    _MANIFEST, _VERIFIER, _dashboard_pin, _put, check, dashboard_pair, module,
    pair, reviewed_feedback,
)
from test_upgrade_release import _dashboard_plan, _intact, _switch, campus, change, deploy


SEAT = 'seat-r10.49.13-r10.49.14'
HELPER = 'web/src/features/student/seat.ts'
PORTAL = 'web/src/features/student/StudentPortal.tsx'


@pytest.fixture
def seat_pair(dashboard_pair, monkeypatch):
    earlier, previous, old, _, targets = dashboard_pair
    _put(old, _VERIFIER, b'original dashboard verifier')
    _put(old, PORTAL, b'original student portal')
    digest, pin = _dashboard_pin(old)
    targets[digest] = ('standard', pin)
    monkeypatch.setitem(check.__globals__, '_R104913_VERIFIER', module['_sha']((old / _VERIFIER).read_bytes()))
    new = shutil.copytree(old, old.parent / 'seat')
    verifier = b'original .14 seat verifier'
    _put(new, _VERIFIER, verifier)
    monkeypatch.setitem(check.__globals__, '_R104914_VERIFIER', module['_sha'](verifier))
    _put(new, HELPER, b'new session scope')
    _put(new, PORTAL, b'changed student portal')
    _put(new, 'scripts/deploy/upgrade_release.py', b'seat upgrade')
    same_server, new_pin = _dashboard_pin(new)
    assert same_server == digest and pin != new_pin
    monkeypatch.setitem(check.__globals__, '_SEAT_RELEASES', {digest: new_pin})
    return earlier, previous, old, new, digest


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_identical_server_does_not_make_a_web_upgrade_a_noop(seat_pair, edition):
    _, _, old, new, digest = seat_pair
    releases = check.__globals__['_DASHBOARD_RELEASES']
    releases[digest] = (edition, releases[digest][1])
    for operation in ('upgrade-plan', 'upgrade'):
        proof = check(old, new, operation)
        assert proof['reviewed_transition'] == SEAT and proof['edition'] == edition
        assert proof['storage_sha256'] == proof['target_sha256'] == digest
        assert proof['migration_required'] is proof['rollback_supported'] is False
        assert proof['platform_schema'] == proof['source_platform_schema'] == 28
        assert proof['source_manifest_sha256'] != proof['target_manifest_sha256']
        for root, side in ((old, 'source'), (new, 'target')):
            manifest = json.loads((root / _MANIFEST).read_text())
            assert proof[side + '_manifest_sha256'] == module['_fingerprint'](manifest)
            assert 'reviewed_transition' not in check(root, root, operation)


def test_seat_rejects_downgrades_and_skipped_stages(seat_pair):
    earlier, previous, old, new, _ = seat_pair
    assert check(previous, old)['reviewed_transition'] == 'dashboard-r10.49.12-r10.49.13'
    for operation in ('rollback-plan', 'rollback', 'upgrade-plan', 'upgrade'):
        for source, target in ((new, old), (earlier, new), (previous, new), (new, previous)):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(source, target, operation)
        if operation.startswith('rollback'):
            with pytest.raises(ValueError, match='복귀 불가'):
                check(old, new, operation)


def test_seat_rejects_mixed_editions_even_when_both_are_reviewed(seat_pair):
    _, _, old, new, _ = seat_pair
    _put(new, 'release/server-requirements.txt', b'google lock')
    google, pin = _dashboard_pin(new)
    check.__globals__['_DASHBOARD_RELEASES'][google] = ('google', '0' * 64)
    check.__globals__['_SEAT_RELEASES'][google] = pin
    with pytest.raises(ValueError, match='같은 판'):
        check(old, new)


@pytest.mark.parametrize('side', ['old', 'new'])
@pytest.mark.parametrize('name', [_VERIFIER, PORTAL, HELPER, 'scripts/deploy/upgrade_release.py'])
def test_recalculated_manifest_cannot_replace_either_web_release(seat_pair, side, name):
    _, _, old, new, _ = seat_pair
    changed, other = (old, new) if side == 'old' else (new, old)
    if name == HELPER and side == 'new':
        (changed / name).unlink()
    else:
        _put(changed, name, (other / name).read_bytes())
    # The old manifest has no helper entry. An extra unlisted helper is
    # rejected by deploy.source_files before comparing manifest identities.
    if name != HELPER or side != 'old':
        with pytest.raises(ValueError, match='스키마 28'):
            check(old, new)
    _dashboard_pin(changed)
    with pytest.raises(ValueError, match='스키마 28'):
        check(old, new)


def _seat_plan(campus, monkeypatch, sql=''):
    database, proof = _dashboard_plan(campus, monkeypatch, sql=sql)
    root, _, candidate = campus
    proof.update(reviewed_transition=SEAT, storage_sha256='a' * 64, target_sha256='a' * 64,
                 source_manifest_sha256=change._manifest_digest(change._read(root / 'source' / _MANIFEST)),
                 target_manifest_sha256=change._manifest_digest(change._read(candidate / _MANIFEST)))
    return database, proof


@pytest.mark.parametrize('side', ['installed', 'candidate'])
def test_unlisted_helper_cannot_be_added_outside_the_manifest(campus, side):
    root, _, candidate = campus
    installed = side == 'installed'
    source = root / 'source' if installed else candidate
    deploy.source_files(source, installed_snapshot=installed)
    _put(source, HELPER, b'not in the manifest')
    with pytest.raises(ValueError, match='seat.ts'):
        deploy.source_files(source, installed_snapshot=installed)


@pytest.mark.parametrize('field', ['source_manifest_sha256', 'target_manifest_sha256', 'target_sha256'])
def test_seat_plan_cross_checks_manifest_evidence_against_both_trees(campus, monkeypatch, field):
    _, proof = _seat_plan(campus, monkeypatch)
    proof[field] = 'e' * 64
    for command in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='R10.49.14'):
            _switch(campus, command)
    _intact(campus)
    assert not (campus[0] / 'releases').exists()


def test_seat_requires_complete_schema_28_before_switch(campus, monkeypatch):
    database, _ = _seat_plan(campus, monkeypatch, 'DELETE FROM platform_schema_migrations WHERE version=28')
    original = database.read_bytes()
    with pytest.raises(ValueError, match='schema_source_unverified'):
        _switch(campus)
    assert database.read_bytes() == original
    _intact(campus)


def test_seat_switch_preserves_data_and_records_the_exact_transition(campus, monkeypatch):
    database, proof = _seat_plan(campus, monkeypatch)
    original = database.read_bytes()
    checks = []
    monkeypatch.setattr(change, '_verify_backup', lambda *_: checks.append('backup') or 'fresh')
    plan = _switch(campus, 'upgrade-plan')
    assert plan['compatibility'] == proof and plan['backup_required']
    assert plan['status'] == 'upgrade-available' and not plan['will_change'] and not checks
    installed = _switch(campus)
    assert checks == ['backup', 'backup']
    assert installed['status'] == 'upgraded' and database.read_bytes() == original
    for evidence in (installed, change._read(campus[0] / change.RECORD)):
        assert evidence['reviewed_transition'] == SEAT
        assert evidence['migration_required'] is evidence['rollback_supported'] is False
        assert evidence['schema_verification'] == dict(verified=True, from_schema=28, to_schema=28,
                                                       data_changed=False)
    _intact(campus, 'new')
