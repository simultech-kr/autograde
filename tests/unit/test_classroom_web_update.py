"""Constraints on the field CLI and the reviewed .30 → .31 web-only transition."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import build_classroom_update as builder, build_web_maintenance as assembler
from scripts import classroom_web_policy as policy


PROGRAMS = {
    'maintain.py': '129fbdff0ee6130957a119d7e6cfa9776f776e8f688ed982d1139ec1a0bd4ed7',
    'scripts/deploy/upgrade_compatibility.py': 'f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938',
    'scripts/deploy/upgrade_release.py': '92826412a9eea17a31a7abf4a77b160c4d4262b973d02d056aab99c8fd3ae2e9',
    'scripts/deploy/upgrade_web.py': '97b60dc4002ef95d99240e9ac4c3c4518accfb6b14812b2779356e43d1a9f512',
}


@pytest.fixture
def kit(tmp_path):
    folder = tmp_path.resolve() / 'field'
    builder.install_tool(folder, target=31)
    return folder, runpy.run_path(str(folder / 'maintain.py'))


def test_assembled_programs_match_approved_bytes_and_refuse_base_drift(kit, monkeypatch):
    folder, cli = kit
    actual = {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in folder.rglob('*') if p.is_file()}
    assert actual == PROGRAMS
    assert cli['TOOLS'] == {Path(p).name: pin for p, pin in PROGRAMS.items() if p != 'maintain.py'}
    assert cli['MANIFESTS'] == policy.RELEASES
    assert cli['PRACTICE'] == builder.TARGETS[31]
    monkeypatch.setattr(assembler, 'BASE', '0' * 64)
    with pytest.raises(ValueError, match='변경'):
        builder.install_tool(folder / 'another', target=31)
    assert not (folder / 'another').exists()


def test_only_forward_transition_with_backup_or_idempotent_retry(kit):
    _, cli = kit
    check = cli['check_route']
    check(30, 31, 'upgrade-plan', False)
    check(30, 31, 'upgrade', True)
    check(31, 31, 'upgrade', False)
    for start, end in ((29, 31), (31, 30), (30, 32)):
        with pytest.raises(ValueError):
            check(start, end, 'upgrade', True)
    with pytest.raises(ValueError, match='--backup-sha256'):
        check(30, 31, 'upgrade', False)
    with pytest.raises(ValueError, match='복귀 불가'):
        check(31, 31, 'rollback-plan', True)


@pytest.mark.parametrize('relation', ['inside', 'symlink', 'directory'])
def test_backup_fails_before_staging_for_unsafe_path(kit, tmp_path, monkeypatch, capsys, relation):
    _, cli = kit
    root = tmp_path.resolve() / 'institution'
    root.mkdir()
    backup = root / 'archive'
    backup.write_bytes(b'backup')
    if relation == 'symlink':
        link = root.parent / 'alias'
        link.symlink_to(backup)
        backup = link
    if relation == 'directory':
        backup = root.parent
    # Exercise the generated main() on hosts other than the target installation platform.
    scope = cli['main'].__globals__
    monkeypatch.setitem(scope, 'os', SimpleNamespace(geteuid=lambda: 1001))
    monkeypatch.setitem(scope, 'sys', SimpleNamespace(version_info=(3, 12), stderr=sys.stderr))
    monkeypatch.setitem(scope, 'sqlite3', SimpleNamespace(sqlite_version_info=(3, 37)))
    monkeypatch.setitem(scope, 'installed', lambda *_: ('standard', 30))
    monkeypatch.setitem(scope, 'stage', lambda *_: pytest.fail('must refuse before extraction'))
    assert cli['main'](['--root', str(root), 'upgrade', '--backup', str(backup),
                        '--backup-sha256', 'a' * 64]) == 1
    assert '백업 파일의 실제 경로' in json.loads(capsys.readouterr().err)['message']


def test_web_update_zip_is_reproducible_and_excludes_local_files(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    server = base / 'server'
    server.mkdir()
    (server / 'private.csv').write_bytes(b'excluded')
    expected = dict(PROGRAMS)
    for edition in policy.PRACTICE:
        name = f'{edition}.tar.gz'
        data = edition.encode()
        (server / name).write_bytes(data)
        expected['server/' + name] = sha256(data).hexdigest()
        monkeypatch.setitem(builder.TARGETS[31], edition, sha256(data).hexdigest())
    # Substitute the tiny fixture archives in place of the field archives.
    expected['maintain.py'] = sha256(assembler.assets()['maintain.py']).hexdigest()
    expected['README.md'] = sha256(builder.manual(31, inspected=False)).hexdigest()
    a, b = base / 'a.zip', base / 'b.zip'
    assert builder.build(server, a, target=31) == builder.build(server, b, target=31)
    with ZipFile(a) as z:
        assert sorted(z.namelist()) == sorted([*expected, 'SHA256SUMS'])
        assert {key: sha256(z.read(key)).hexdigest() for key in expected} == expected
        assert z.read('SHA256SUMS').decode() == ''.join(f'{expected[k]}  {k}\n' for k in sorted(expected))
    (server / 'standard.tar.gz').write_bytes(b'google')
    with pytest.raises(ValueError, match='설치판'):
        builder.build(server, base / 'mixed.zip', target=31)
    assert not (base / 'mixed.zip').exists()


@pytest.fixture(scope='module')
def reviewed(tmp_path_factory):
    """Optional real package checks. No installed profiles, network, build or external processes."""
    previous = os.environ.get('AUTOGRADE_PREVIOUS_WEB_DIR')
    current = os.environ.get('AUTOGRADE_CURRENT_WEB_DIR')
    if not previous and not current:
        pytest.skip('Set AUTOGRADE_PREVIOUS_WEB_DIR and AUTOGRADE_CURRENT_WEB_DIR for real packages')
    assert previous and current
    base = tmp_path_factory.mktemp('web_upgrade').resolve()
    builder.install_tool(base, target=31)
    (base / 'server').mkdir()
    cli = runpy.run_path(str(base / 'maintain.py'))
    trees = {}
    for edition in ('standard', 'google'):
        name = edition + '.tar.gz'
        old = (Path(previous) / name).read_bytes()
        new = (Path(current) / name).read_bytes()
        assert sha256(old).hexdigest() == builder.FEEDBACK[edition]
        assert sha256(new).hexdigest() == policy.PRACTICE[edition]
        with tarfile.open(fileobj=BytesIO(old), mode='r:gz') as archive:
            archive.extractall(base / edition, filter='data')
        trees[edition, 30] = base / edition / 'Autograde-Institution-Python/source'
        (base / 'server' / name).write_bytes(new)
        tool, source, version = cli['stage'](base, edition, base / (edition + '-new'))
        assert version == 31
        for key, pin in cli['TOOLS'].items():
            assert sha256((tool.parent / key).read_bytes()).hexdigest() == pin
        trees[edition, 31] = source
    return trees, base


@pytest.fixture
def transition(reviewed, monkeypatch):
    trees, base = reviewed
    deploy = base / 'scripts/deploy'
    spec = spec_from_file_location('upgrade_compatibility', deploy / 'upgrade_compatibility.py')
    core = module_from_spec(spec)
    spec.loader.exec_module(core)
    monkeypatch.setitem(sys.modules, spec.name, core)
    return trees, runpy.run_path(str(deploy / 'upgrade_web.py'))['check_compatibility']


@pytest.mark.parametrize('edition', ['standard', 'google'])
def test_actual_packages_only_allow_the_same_edition_and_no_storage_change(transition, edition):
    trees, check = transition
    old, new = trees[edition, 30], trees[edition, 31]
    plan = check(old, new, 'upgrade-plan')
    assert check(old, new) == plan
    assert plan['edition'] == edition
    assert plan['reviewed_transition'] == 'practice-r10.49.30-r10.49.31'
    assert plan['source_platform_schema'] == plan['platform_schema'] == 28
    assert plan['storage_sha256'] == plan['target_sha256'] == policy.PAYLOAD[edition]
    assert plan['migration_required'] is False
    assert plan['rollback_supported'] is False
    assert 'reviewed_transition' not in check(new, new)
    other = 'google' if edition == 'standard' else 'standard'
    for before, after in ((new, old), (old, old), (old, trees[other, 31])):
        with pytest.raises(ValueError, match='같은 판'):
            check(before, after)
    with pytest.raises(ValueError, match='복귀 불가'):
        check(new, old, 'rollback-plan')


def test_actual_manifest_and_file_substitutions_rejected(transition, tmp_path):
    trees, check = transition
    old = trees['standard', 30]
    new = tmp_path.resolve() / 'edited'
    shutil.copytree(trees['standard', 31], new)
    manifest = new / '.autograde-source-manifest.json'
    files = json.loads(manifest.read_bytes())
    key = 'web/src/features/student/practiceEditor.module.css'
    data = (new / key).read_bytes() + b'/* local edit */'
    (new / key).write_bytes(data)
    with pytest.raises(ValueError, match='실제 파일'):
        check(old, new)
    files[key] = sha256(data).hexdigest()
    manifest.write_text(json.dumps(files))
    with pytest.raises(ValueError, match='설치 목록'):
        check(old, new)
    manifest.write_text('{"a":1,"a":2}')
    with pytest.raises(ValueError, match='두 번'):
        check(old, new)


def test_actual_kit_refuses_swapped_archives_and_modified_policy(kit, reviewed, tmp_path):
    folder, cli = kit
    _, base = reviewed
    (folder / 'server').mkdir()
    target = folder / 'server/standard.tar.gz'
    shutil.copyfile(base / 'server/google.tar.gz', target)
    work = tmp_path.resolve() / 'work'
    with pytest.raises(ValueError, match='동일한 판'):
        cli['stage'](folder, 'standard', work)
    assert not work.exists()
    shutil.copyfile(base / 'server/standard.tar.gz', target)
    (folder / 'scripts/deploy/upgrade_web.py').write_bytes(b'raise AssertionError()')
    with pytest.raises(ValueError, match='변경'):
        cli['stage'](folder, 'standard', work)
