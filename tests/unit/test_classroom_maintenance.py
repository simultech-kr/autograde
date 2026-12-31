"""The field tool must never infer an upgrade from an unverified tree or a build log."""
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import CompletedProcess
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder, classroom_maintenance as app


def _hash(data):
    return sha256(data).hexdigest()


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _profile(tmp_path, monkeypatch, version=26, edition='standard'):
    root = tmp_path.resolve() / 'institution'
    _write(root / 'deployment.json', json.dumps({'install_dir': str(root)}).encode())
    key = {'a': 'b'}
    match = _hash(b'{"a":"b"}')
    monkeypatch.setitem(app.MANIFESTS, match, (edition, version))
    _write(root / 'source/.autograde-source-manifest.json', json.dumps(key).encode())
    return root


@pytest.mark.parametrize('version', [25, 26, 27, 28, 29, 30])
@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_recognizes_manifest_not_name_or_display_version(tmp_path, monkeypatch, version, edition):
    root = _profile(tmp_path, monkeypatch, version, edition)
    assert app.installed(root, 'upgrade-plan') == (edition, version)
    (root / 'source/.autograde-source-manifest.json').write_text('{"release":"R10.49.27"}')
    with pytest.raises(ValueError, match='설치본'):
        app.installed(root, 'upgrade')


def test_interrupted_rename_after_original_parked(tmp_path, monkeypatch):
    root = _profile(tmp_path, monkeypatch)
    slot = '3' * 32
    saved = b'{"source_manifest":{"a":"b"}}'
    record = root / 'releases' / slot / 'installation.json'
    _write(record, saved)
    (root / 'source').rename(record.parent / 'source')
    journal = root / 'run/upgrade.json'
    _write(journal, json.dumps(dict(outgoing=slot, record_sha256=_hash(saved))).encode())
    for op in ('upgrade', 'upgrade-plan'):
        with pytest.raises(ValueError, match='recover-upgrade'):
            app.installed(root, op)
    assert app.installed(root, 'recover-upgrade') == ('standard', 26)
    record.write_bytes(saved + b' ')
    with pytest.raises(ValueError, match='변경'):
        app.installed(root, 'recover-upgrade')
    journal.write_text('{"outgoing":"../elsewhere"}')
    with pytest.raises(ValueError, match='전환 기록'):
        app.installed(root, 'recover-upgrade')


@pytest.mark.parametrize('exit_code', [0, 1])
def test_only_final_protocol_reply_is_parsed(exit_code):
    prefix = b'collected 18 requirements\n{"ok":true}\n> next build\n'
    expected = {'ok': False, 'message': 'backup_mismatch'} if exit_code else {
        'ok': True, 'result': {'status': 'upgraded'}}
    data = prefix + json.dumps(expected).encode() + b'\n'
    response = CompletedProcess([], exit_code, b'' if exit_code else data, data if exit_code else b'')
    assert app.result_line(response) == expected


@pytest.mark.parametrize('output', [b'', b'failed', b'{}', b'{"ok": true}',
                                    b'{"ok":false,"message":"stale"}', b'{"ok":1,"result":{}}',
                                    b'{"ok":true,"result":{}}\nbuild failed'])
def test_invalid_receipt_requires_new_plan(output):
    with pytest.raises(ValueError, match='upgrade-plan'):
        app.result_line(CompletedProcess([], 0, output, b''))


def test_changed_wrong_or_linked_kit_never_runs(tmp_path):
    server = tmp_path / 'server'
    _write(server / 'google.tar.gz', b'not a package')
    other = server / 'standard.tar.gz'
    other.symlink_to(server / 'google.tar.gz')
    for edition in app.CURRENT:
        with pytest.raises(ValueError):
            app.stage(tmp_path.resolve(), edition, tmp_path / 'unpacked')
    assert not (tmp_path / 'unpacked').exists()
    other.unlink()
    os.link(server / 'google.tar.gz', other)
    with pytest.raises(ValueError, match='링크'):
        app.read_file(other)


def test_build_is_reproducible_exclusive_and_includes_only_approved_files(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    server = tmp_path / 'kits'
    for edition in app.CURRENT:
        _write(server / (edition + '.tar.gz'), edition.encode())
        monkeypatch.setitem(app.CURRENT, edition, _hash(edition.encode()))
    _write(server / 'pilot.csv', b'unrelated')
    a, b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    assert builder.build(server, a) == builder.build(server, b)
    assert a.read_bytes() == b.read_bytes()
    with ZipFile(a) as z:
        assert set(z.namelist()) == {'maintain.py', 'server/standard.tar.gz', 'server/google.tar.gz',
                                    'README.md', 'SHA256SUMS', 'scripts/deploy/upgrade_compatibility.py',
                                    'scripts/deploy/upgrade_release.py'}
        assert all(_hash(z.read(row[66:])) == row[:64]
                   for row in z.read('SHA256SUMS').decode().splitlines())
    with pytest.raises(ValueError):
        builder.build(server, a)
    (server / 'standard.tar.gz').write_bytes(b'google')
    with pytest.raises(ValueError):
        builder.build(server, tmp_path / 'bad.zip')
    assert not (tmp_path / 'bad.zip').exists()


def test_changed_verifier_refused_before_dispatch(tmp_path, monkeypatch):
    monkeypatch.setitem(app.TOOLS, 'upgrade_compatibility.py', '0'*64)
    with pytest.raises(ValueError, match='변경'):
        builder.install_tool(tmp_path)
    assert not (tmp_path / 'maintain.py').exists()


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_receipt_kit_pins_and_source_version(tmp_path, monkeypatch, edition):
    old, new = b'v27', b'v28'
    monkeypatch.setitem(app.CURRENT, edition, _hash(old))
    monkeypatch.setitem(app.RECEIPT, edition, _hash(new))
    assert app.target_version(old, edition) == 27
    assert app.target_version(new, edition) == 28
    other = 'google' if edition == 'standard' else 'standard'
    with pytest.raises(ValueError, match='다른 설치판'):
        app.target_version(new, other)
    with pytest.raises(ValueError, match='변경'):
        app.target_version(new + b'!', edition)


@pytest.mark.parametrize('version,target', [(25, 27), (26, 27), (27, 28), (28, 29), (29, 30)])
def test_each_forward_change_still_requires_fresh_backup(version, target):
    app.check_route(version, target, 'upgrade-plan', False)
    app.check_route(version, target, 'recover-upgrade', False)
    with pytest.raises(ValueError, match='백업'):
        app.check_route(version, target, 'upgrade', False)
    app.check_route(version, target, 'upgrade', True)
    app.check_route(target, target, 'upgrade', False)


@pytest.mark.parametrize('version,target', [(25, 28), (26, 28), (28, 27), (27, 29), (29, 28), (28, 30), (30, 29)])
def test_previous_tool_must_not_activate_different_transition(version, target):
    with pytest.raises(ValueError):
        app.check_route(version, target, 'upgrade', True)


def test_receipt_bundle_does_not_mix_old_proofs_or_server(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    server = tmp_path / 'kits'
    for edition in app.RECEIPT:
        raw = (edition + '-receipt').encode()
        _write(server / (edition + '.tar.gz'), raw)
        monkeypatch.setitem(app.RECEIPT, edition, _hash(raw))
    a, b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    with pytest.raises(ValueError, match='재사용'):
        builder.build(server, a, target=28, inspection=tmp_path, sources=tmp_path)
    assert not a.exists()
    assert builder.build(server, a, target=28) == builder.build(server, b, target=28)
    with ZipFile(a) as z:
        assert '같은 답안 다시 확인' in z.read('README.md').decode()
        assert 'R10.49.28' in z.read('README.md').decode()
        for edition in app.RECEIPT:
            assert app.target_version(z.read('server/' + edition + '.tar.gz'), edition) == 28
    with pytest.raises(ValueError):
        builder.build(server, tmp_path / 'mixed.zip', target=27)


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_portal_update_rejects_older_archives_before_unpacking(tmp_path, monkeypatch, edition):
    tmp_path = tmp_path.resolve()
    old = b'v28'
    monkeypatch.setitem(app.RECEIPT, edition, _hash(old))
    _write(tmp_path / 'server' / (edition + '.tar.gz'), old)
    with pytest.raises(ValueError, match='R10.49.30'):
        app.stage(tmp_path, edition, tmp_path / 'unpacked')
    assert not (tmp_path / 'unpacked').exists()


def test_portal_update_does_not_reissue_previous_proofs_or_verifiers(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    server = tmp_path / 'kits'
    for edition in app.PORTAL:
        raw = (edition + '-portal').encode()
        _write(server / (edition + '.tar.gz'), raw)
        monkeypatch.setitem(app.PORTAL, edition, _hash(raw))
    a, b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    with pytest.raises(ValueError, match='재사용'):
        builder.build(server, a, target=29, inspection=tmp_path, sources=tmp_path)
    assert not a.exists()
    assert builder.build(server, a, target=29) == builder.build(server, b, target=29)
    with ZipFile(a) as z:
        assert 'R10.49.29' in z.read('README.md').decode()
        assert _hash(z.read('maintain.py')) == 'e451cf61c90dd46dfec75c105ad331997394deb39961fc1d5a76cf77a37d7dfc'
        assert _hash(z.read('scripts/deploy/upgrade_compatibility.py')) == (
            '562d72241cd6e2eff18c0826589b0678f6af720a0a266ea1ee76b4445c3dd246')
        assert _hash(z.read('scripts/deploy/upgrade_release.py')) == (
            '5f974dbb45b34492e45f89123528efceb88d1811683ca3381622e49c72392509')
        for edition in app.PORTAL:
            data = z.read('server/' + edition + '.tar.gz')
            assert app.target_version(data, edition) == 29
            with pytest.raises(ValueError):
                app.target_version(data, 'standard' if edition == 'google' else 'google')
    with pytest.raises(ValueError):
        builder.build(server, tmp_path / 'mixed.zip', target=28)


def test_prior_bundle_requires_exact_historical_programs(tmp_path):
    from scripts.classroom_update_legacy import issued_tool
    builder.install_tool(tmp_path, target=28)
    assert _hash((tmp_path / 'maintain.py').read_bytes()) == (
        'daa76a0339d9ac7fac2a217a3dc8f1855a7595c2c844d25fa31e7c2bda7ec521')
    with pytest.raises(ValueError, match='변경'):
        issued_tool('maintain.py', Path(app.__file__).read_bytes() + b'\n')


def test_feedback_update_only_includes_matching_new_servers_and_maintenance_programs(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    server = tmp_path / 'server'
    for edition in app.FEEDBACK:
        raw = (edition + '-feedback').encode()
        _write(server / (edition + '.tar.gz'), raw)
        monkeypatch.setitem(app.FEEDBACK, edition, _hash(raw))
        assert app.target_version(raw, edition) == 30
        with pytest.raises(ValueError):
            app.target_version(raw, 'standard' if edition == 'google' else 'google')
    a, b = tmp_path / 'a.zip', tmp_path / 'b.zip'
    with pytest.raises(ValueError, match='재사용'):
        builder.build(server, a, target=30, inspection=tmp_path, sources=tmp_path)
    assert builder.build(server, a, target=30) == builder.build(server, b, target=30)
    with ZipFile(a) as z:
        assert 'feedback-r10.49.29-r10.49.30' in z.read('README.md').decode()
        assert z.read('maintain.py') == Path(app.__file__).read_bytes()
        for name, pin in app.TOOLS.items():
            assert _hash(z.read('scripts/deploy/' + name)) == pin
    with pytest.raises(ValueError):
        builder.build(server, tmp_path / 'mixed.zip', target=29)
