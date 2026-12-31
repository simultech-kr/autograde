"""Synthetic program directories. The separate TLS test runs unmodified builds and real backups."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import zipfile

import pytest

if sys.platform == 'win32':
    pytest.skip('Server upgrades run inside Ubuntu WSL2, not Windows Python', allow_module_level=True)

import fcntl

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts/deploy'
sys.path.insert(0, str(SCRIPTS))
import deploy
import upgrade_release as change


WHEEL = 'release/school_autograde-0.1-py3-none-any.whl'
SITE = '.venv/lib/python3.12/site-packages'
LESSON = 'autograde/workshops/python_bicycle/instructor/tests.json'
LAB = b'synthetic Python browser runtime'


def _synthetic_source(source, version, *, rubrics=False):
    files = deploy.REQUIRED_RELEASE_FILES | {deploy.SERVER_REQUIREMENTS, 'uv.lock', 'src/autograde/__init__.py'}
    if version == 'new':
        files |= deploy.UPGRADE_FILES
    if rubrics:
        files |= deploy.RUBRIC_RUNTIME_FILES | {deploy.INSTALLATION_PROFILE}
    manifest = {}
    for name in files:
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(version)
        manifest[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    # A real wheel layout exercises the production integrity checks even in
    # tests that substitute a local runtime for a full pip and npm build.
    with zipfile.ZipFile(source / WHEEL, 'w') as wheel:
        for name in sorted(files):
            if name.startswith('src/autograde/'):
                wheel.write(source / name, name.removeprefix('src/'))
        prefix = 'school_autograde-0.1.dist-info/'
        wheel.writestr(prefix + 'METADATA', 'Name: school-autograde\nVersion: 0.1\n\n')
        for name in ('WHEEL', 'RECORD', 'entry_points.txt', 'top_level.txt'):
            wheel.writestr(prefix + name, 'fixture')
    manifest[WHEEL] = hashlib.sha256((source / WHEEL).read_bytes()).hexdigest()
    (source / deploy.PYTHON_LAB).write_bytes(LAB)
    manifest[deploy.PYTHON_LAB] = hashlib.sha256(LAB).hexdigest()
    deploy.write_json(source / deploy.EXPORT_MANIFEST, manifest)
    return manifest


@pytest.mark.parametrize('era', ['pre_practice', 'pre_handoff', 'pre_teaching', 'pre_tls', 'pre_preview'])
def test_old_manifest_is_only_accepted_for_the_exact_installed_snapshot(tmp_path, monkeypatch, era):
    root = tmp_path / 'previous'
    manifest = _synthetic_source(root, 'old')
    for name in deploy.PRACTICE_FILES | {deploy.PYTHON_LAB}:
        manifest.pop(name)
        (root / name).unlink()
    if era != 'pre_practice':
        manifest.pop('src/autograde/instructor_assignment_handoff.py')
        (root / 'src/autograde/instructor_assignment_handoff.py').unlink()
    if era not in ('pre_handoff', 'pre_practice'):
        manifest.pop('src/autograde/instructor_teaching.py')
        (root / 'src/autograde/instructor_teaching.py').unlink()
    if era in ('pre_tls', 'pre_preview'):
        manifest.pop('src/autograde/operations_public.py')
        (root / 'src/autograde/operations_public.py').unlink()
    if era == 'pre_preview':
        manifest.pop('src/autograde/instructor_student_preview.py')
        (root / 'src/autograde/instructor_student_preview.py').unlink()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    with pytest.raises(ValueError, match='incomplete'):
        deploy.source_files(root, installed_snapshot=True)
    pin = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    if era == 'pre_practice':
        monkeypatch.setattr(deploy, '_PRE_PRACTICE_MANIFESTS', frozenset({pin}))
    elif era == 'pre_handoff':
        monkeypatch.setattr(deploy, '_PRE_HANDOFF_MANIFEST', pin)
    elif era == 'pre_teaching':
        monkeypatch.setattr(deploy, '_PRE_TEACHING_MANIFESTS', frozenset({pin}))
    elif era == 'pre_tls':
        monkeypatch.setattr(deploy, '_PRE_TLS_MANIFESTS', frozenset({pin}))
    else:
        monkeypatch.setattr(deploy, '_R5_INSTALLED_MANIFEST', pin)
    assert deploy.source_files(root, installed_snapshot=True) == manifest
    with pytest.raises(ValueError, match='incomplete'):
        deploy.source_files(root)
    (root / 'README.md').write_bytes(b'changed')
    manifest['README.md'] = hashlib.sha256(b'changed').hexdigest()
    deploy.write_json(root / deploy.EXPORT_MANIFEST, manifest)
    with pytest.raises(ValueError, match='incomplete'):
        deploy.source_files(root, installed_snapshot=True)


def _runtime(root, version):
    bin_dir = root / '.venv/bin'
    bin_dir.mkdir(parents=True)
    (bin_dir / 'python').write_text(version)
    (bin_dir / 'python').chmod(0o700)
    (bin_dir / 'python3').symlink_to('python')
    with zipfile.ZipFile(root / 'source' / WHEEL) as wheel:
        wheel.extractall(root / SITE)
    cache = root / SITE / 'autograde/__pycache__'
    cache.mkdir()
    (cache / 'assignment_admin_grader.cpython-312.pyc').write_bytes(b'generated')
    assets = root / 'source/web/.next'
    assets.mkdir()
    (assets / 'BUILD_ID').write_text(version)
    for name in ('node_modules/next/dist/bin/next', '.next/server/app/page.js',
                 '.next/server/app/student/page.js', '.next/server/app/healthz/route.js',
                 '.next/static/chunks/student.js', '.next/static/css/main.css'):
        path = assets.parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(version)


def _stub_programs():
    deploy.check_platform = lambda _: None
    deploy._check_listener_ports = lambda _: None
    deploy.prerequisites = lambda _: {'node': 'node'}
    deploy.build_runtime = lambda root, *_: _runtime(root, 'new')
    change.check_compatibility = lambda *_: {'platform_schema': 27}
    change._verify_backup = lambda *_: 'fresh'
    change._runtime_check = lambda *_: None


@pytest.fixture
def campus(monkeypatch):
    monkeypatch.setattr(deploy, 'PYTHON_LAB_SHA256', hashlib.sha256(LAB).hexdigest())
    for module, names in (
        (deploy, ('check_platform', '_check_listener_ports', 'prerequisites', 'build_runtime')),
        (change, ('check_compatibility', '_verify_backup', '_runtime_check')),
    ):
        for name in names:
            monkeypatch.setattr(module, name, getattr(module, name))
    _stub_programs()
    # The installation must also fit a private Unix control socket.
    with tempfile.TemporaryDirectory(dir='/tmp', prefix='au-') as parent:
        yield _campus(Path(parent).resolve() / 'campus')


def _campus(root):
    for directory in ('run', 'data'):
        (root / directory).mkdir(mode=0o700, parents=True)
    root.chmod(0o700)
    profile = {'deployment': 'institution', 'http_server': 'uvicorn-asgi', 'installation_id': 'math',
               'install_dir': str(root), 'instructor_assignment_languages': 'python'}
    deploy.write_json(root / 'deployment.json', profile)
    (root / 'pilot.csv').write_text('unchanged settings')
    (root / 'data/submissions').write_text('three receipts')
    old = _synthetic_source(root / 'source', 'old')
    _runtime(root, 'old')
    deploy.write_json(root / change.RECORD, dict(status='installed', binaries={'node': 'node'},
                      source_manifest=old, release_id=deploy.release_id(profile, old)))
    source = root.parent / 'new-release'
    _synthetic_source(source, 'new')
    return root, profile, source


def _switch(campus, command='upgrade'):
    root, profile, source = campus
    return change.switch(profile, SimpleNamespace(command=command, source_root=source), deploy)


def _intact(campus, version='old'):
    root, profile, source = campus
    assert not (root / change.JOURNAL).exists()
    assert change._release(deploy, profile, root)['status'] == 'installed'
    assert (root / 'source/README.md').read_text() == (root / '.venv/bin/python3').read_text() == version
    assert (root / 'pilot.csv').read_text() == 'unchanged settings'
    assert (root / 'data/submissions').read_text() == 'three receipts'


@pytest.mark.parametrize('command', ['upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'])
def test_rubric_profile_refuses_incompatible_target_before_moving_files(campus, command, monkeypatch):
    root, profile, source = campus
    # Seed a rubric-capable active version and keep an older rollback slot.
    _synthetic_source(source, 'new', rubrics=True)
    assert _switch(campus)['status'] == 'upgraded'
    profile['instructor_rubric_web_enabled'] = True
    deploy.write_json(root / 'deployment.json', profile)
    if command.startswith('upgrade'):
        _synthetic_source(source, 'new')
    history = root / 'data/rubric-catalog.sqlite3'
    history.write_bytes(b'preserve rubric history')
    before = (root / change.RECORD).read_bytes()
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('refuse incompatible target first'))
    with pytest.raises(ValueError, match='루브릭'):
        _switch(campus, command)
    assert (root / change.RECORD).read_bytes() == before and history.read_bytes() == b'preserve rubric history'
    _intact(campus, 'new')


def test_plan_switch_restore_and_repeated_install(campus):
    root, profile, source = campus
    with pytest.raises(ValueError, match='upgrade-plan'):
        deploy.install(profile, source)
    plan = _switch(campus, 'upgrade-plan')
    assert plan['status'] == 'upgrade-available' and not plan['will_change']
    assert not (root / 'releases').exists() and not any((root / 'run').iterdir())
    assert _switch(campus)['status'] == 'upgraded'
    _intact(campus, 'new')
    assert _switch(campus)['status'] == 'up-to-date'
    assert deploy.install(profile, source)['status'] == 'already-installed'
    before = {p: p.lstat().st_mtime_ns for p in root.rglob('*')}
    rollback = _switch(campus, 'rollback-plan')
    assert rollback['status'] == 'rollback-available'
    assert rollback['current_release'] == plan['target_release']
    assert rollback['target_release'] == plan['current_release']
    assert not rollback['started'] and not rollback['will_change']
    assert rollback['backup_required'] and not rollback['backup_verified']
    assert rollback['next_steps'][-1] == 'rollback'
    assert {p: p.lstat().st_mtime_ns for p in root.rglob('*')} == before
    _intact(campus, 'new')
    assert _switch(campus, 'rollback')['status'] == 'rolled-back'
    _intact(campus)


def test_rollback_plan_never_creates_a_lock_or_guesses_a_slot(campus):
    root, _, _ = campus
    lock = root / 'run/supervisor.lock'
    with pytest.raises(ValueError, match='이전 버전'):
        _switch(campus, 'rollback-plan')
    assert not lock.exists()
    lock.touch()
    with pytest.raises(ValueError, match='이전 버전'):
        _switch(campus, 'rollback-plan')
    _switch(campus)
    with lock.open() as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match='중지'):
            _switch(campus, 'rollback-plan')
    _intact(campus, 'new')


@pytest.mark.parametrize('path', ['pilot.csv', 'run/supervisor.lock', 'data/.autograde-platform-a.lock',
                                  'installation.json'])
def test_in_use(campus, path):
    root, _, _ = campus
    with (root / path).open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match='중지'):
            _switch(campus)
    _intact(campus)


@pytest.mark.parametrize('name', ['source', '.venv', 'releases', 'run', 'data', 'run/supervisor.lock'])
def test_linked_folders_and_locks(campus, name):
    root, _, _ = campus
    path = root / name
    if not path.exists():
        path.mkdir()
    destination = root.parent / 'alias'
    path.rename(destination)
    path.symlink_to(destination)
    with pytest.raises((ValueError, OSError)):
        _switch(campus)
    assert not (root / change.JOURNAL).exists()


@pytest.mark.parametrize('transition,expected', [
    ('semester-check-r10.38-r10.39', 'check.html'),
    ('web-class-r10.30-r10.31', '요청 제한'),
])
def test_upgrade_and_rollback_preserve_school_proxy_and_explain_what_to_review(
        campus, monkeypatch, transition, expected):
    root, _, _ = campus
    proxy = root / 'config/nginx.conf'
    proxy.parent.mkdir(exist_ok=True)
    proxy.write_bytes(b'# managed by campus\n')
    compatibility = {'proxy_policy': 'manual-review-required', 'reviewed_transition': transition}
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: compatibility)
    for command in ('upgrade', 'rollback'):
        if command == 'rollback' and expected == 'check.html':
            compatibility['semester_rollback_notice'] = 'R10.38의 정산 한도는 500건입니다.'
        reply = _switch(campus, command)
        steps = reply['next_steps']
        if 'semester_rollback_notice' in compatibility:
            assert steps[0] == compatibility['semester_rollback_notice']
            steps = steps[1:]
        assert 'Nginx' in steps[0] and expected in steps[0] and steps[1] == 'start'
        assert proxy.read_bytes() == b'# managed by campus\n'
    _intact(campus)


def test_rollback_explains_when_future_assignments_must_be_excluded(campus, monkeypatch):
    notice = '수령 예정 과제는 정산 범위에서 직접 제외하세요.'
    forward = _switch(campus)
    assert forward['next_steps'][0] == 'start'
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: {'semester_rollback_notice': notice})
    rollback = _switch(campus, 'rollback')
    assert rollback['status'] == 'rolled-back'
    assert rollback['next_steps'] == [notice, *forward['next_steps']]
    assert rollback['started'] is rollback['data_restored'] is False
    _intact(campus)


@pytest.mark.parametrize('damage', ['module', 'web', 'release'])
def test_repeat_after_upgrade_rechecks_site_packages_and_assets_without_executing(campus, monkeypatch, damage):
    root, profile, source = campus
    _switch(campus)
    record = change._read(root / change.RECORD)
    assert deploy.web_runtime_digest(root) == record['web_runtime_sha256']
    if damage == 'module':
        (root / SITE / LESSON).unlink()
    elif damage == 'web':
        (root / 'source/web/.next/static/css/main.css').write_text('mismatch')
    else:
        deploy.write_json(root / change.RECORD, dict(record, release_id='another-release'))
    monkeypatch.setattr(deploy, 'execute', lambda *_a, **_kw: pytest.fail('must be read-only'))
    with pytest.raises(ValueError, match='무결성'):
        deploy.install(profile, source)
    assert (root / 'data/submissions').read_text() == 'three receipts'


def test_retained_runtime_corruption_is_not_executed(campus):
    root, _, _ = campus
    _switch(campus)
    previous = change._read(root / change.RECORD)['previous']
    (root / 'releases' / previous['slot'] / '.venv/bin/python').write_text('altered')
    with pytest.raises(ValueError, match='실행 파일'):
        _switch(campus, 'rollback')
    _intact(campus, 'new')


@pytest.mark.parametrize('command', ['upgrade-plan', 'upgrade', 'rollback-plan', 'rollback'])
def test_changed_current_web_cannot_be_accepted_as_current_or_archived(campus, monkeypatch, command):
    root, _, _ = campus
    _switch(campus)
    state = (root / change.RECORD).read_bytes()
    (root / 'source/web/.next/static/css/main.css').write_text('mismatch')
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('must reject damaged web first'))
    with pytest.raises(ValueError, match='Next.js'):
        _switch(campus, command)
    assert (root / change.RECORD).read_bytes() == state
    assert not (root / change.JOURNAL).exists()


@pytest.mark.parametrize('damage', ['before', 'during'])
def test_next_runtime_probe_verifies_dependency_before_and_after_start(tmp_path, monkeypatch, damage):
    web = tmp_path / 'source/web'
    for name in ('node_modules/next/dist/bin/next', '.next/BUILD_ID'):
        (web / name).parent.mkdir(parents=True)
        (web / name).write_text('fixture')
    checks = []

    def digest(root):
        assert root == tmp_path
        if damage == 'before':
            raise ValueError('Next.js fixture changed')
        return 'mismatch' if checks else 'original'

    tool = SimpleNamespace(execute=lambda *args, **options: None, web_runtime_digest=digest)
    monkeypatch.setattr(change, '_check_next', lambda *args: checks.append(args))
    with pytest.raises(ValueError, match='Next.js'):
        change._runtime_check(tool, tmp_path, {}, {'node': 'node'})
    assert len(checks) == int(damage == 'during')


@pytest.mark.parametrize('damage', ['missing', 'edited', 'extra', 'orphan-pyc', 'source-in-cache',
                                    'file-link', 'folder-link', 'cache-link', 'site-link', 'hardlink',
                                    'ambiguous-python', 'unexpected-directory'])
def test_current_package_must_match_before_it_can_become_a_rollback_copy(campus, damage, monkeypatch):
    root, _, _ = campus
    site = root / SITE
    lesson = site / LESSON
    package = site / 'autograde'
    cache = package / '__pycache__'
    record = (root / change.RECORD).read_bytes()
    outside = root.parent / 'external'
    if damage == 'missing':
        lesson.unlink()
    elif damage == 'edited':
        lesson.write_bytes(b'bad')
    elif damage == 'extra':
        (package / 'untracked.py').write_bytes(b'')
    elif damage == 'orphan-pyc':
        (cache / 'untracked.cpython-312.pyc').write_bytes(b'')
    elif damage == 'source-in-cache':
        (cache / 'untracked.py').write_bytes(b'')
    elif damage == 'hardlink':
        os.link(lesson, outside)
    elif damage == 'ambiguous-python':
        (root / '.venv/lib/python3.13').mkdir()
    elif damage == 'unexpected-directory':
        (package / 'extra').mkdir()
    else:
        original = {'file-link': lesson, 'folder-link': lesson.parent, 'site-link': site,
                    'cache-link': cache / 'assignment_admin_grader.cpython-312.pyc'}[damage]
        original.rename(outside)
        original.symlink_to(outside)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('damaged runtime executed'))
    for command in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='서버 wheel'):
            _switch(campus, command)
        assert (root / change.RECORD).read_bytes() == record
        assert (root / 'data/submissions').read_text() == 'three receipts'
        assert not (root / 'releases').exists() and not (root / change.JOURNAL).exists()


@pytest.mark.parametrize('command', ['rollback-plan', 'rollback'])
def test_retained_package_checked_even_if_recorded_slot_hash_matches(campus, command):
    root, _, _ = campus
    _switch(campus)
    installed = change._read(root / change.RECORD)
    slot = root / 'releases' / installed['previous']['slot']
    # Model a pre-fix upgrade that archived an already incomplete environment.
    (slot / SITE / LESSON).unlink()
    installed['previous']['sha256'] = change._fingerprint(slot)
    deploy.write_json(root / change.RECORD, installed)
    with pytest.raises(ValueError, match='서버 wheel'):
        _switch(campus, command)
    _intact(campus, 'new')


@pytest.mark.parametrize('phase', ['build', 'runtime', 'rollback'])
def test_final_installation_path_is_rechecked_and_prior_program_restored(campus, monkeypatch, phase):
    root, _, _ = campus
    if phase == 'rollback':
        _switch(campus)
    if phase == 'build':
        def damaged_build(*_):
            _runtime(root, 'new')
            (root / SITE / LESSON).unlink()
        monkeypatch.setattr(deploy, 'build_runtime', damaged_build)
        monkeypatch.setattr(change, '_runtime_check', lambda *_: pytest.fail('missing packaged lesson'))
    else:
        monkeypatch.setattr(change, '_runtime_check', lambda *_: (root / SITE / LESSON).write_bytes(b'bad'))
    with pytest.raises(RuntimeError, match='서버 wheel'):
        _switch(campus, 'rollback' if phase == 'rollback' else 'upgrade')
    _intact(campus, 'new' if phase == 'rollback' else 'old')


def test_rollback_uses_the_saved_runtime_without_rebuilding(campus, monkeypatch):
    _switch(campus)
    monkeypatch.setattr(deploy, 'prerequisites', lambda *_: pytest.fail('offline rollback needs no daemon'))
    monkeypatch.setattr(deploy, 'build_runtime', lambda *_: pytest.fail('must reuse the previous runtime'))
    _switch(campus, 'rollback')
    _intact(campus)


def test_builder_inherits_the_lock_until_it_stops_writing(campus):
    root, profile, _ = campus
    assert deploy.MAINTENANCE_FD.get() is None
    with change._maintenance(deploy, root, profile):
        script = 'import os, sys; print(os.path.samestat(os.fstat(int(sys.argv[1])), os.stat(sys.argv[2])))'
        assert deploy.execute([sys.executable, '-c', script, str(deploy.MAINTENANCE_FD.get()),
                               root / 'run/supervisor.lock'], capture=True) == 'True'
    assert deploy.MAINTENANCE_FD.get() is None


@pytest.mark.parametrize('stage', ['build', 'runtime', 'changed', 'backup'])
def test_build_or_final_validation_failure_restores_old_runtime(campus, monkeypatch, stage):
    def fail(*_):
        raise ValueError('synthetic failure')
    if stage == 'build':
        monkeypatch.setattr(deploy, 'build_runtime', fail)
    elif stage == 'runtime':
        monkeypatch.setattr(change, '_runtime_check', fail)
    elif stage == 'changed':
        monkeypatch.setattr(change, '_runtime_check', lambda *a: (campus[0] / 'source/README.md').write_text('bad'))
    else:
        snapshots = iter(['fresh', 'changed'])
        monkeypatch.setattr(change, '_verify_backup', lambda *_: next(snapshots))
    with pytest.raises(RuntimeError, match='기존 버전을 복구'):
        _switch(campus)
    _intact(campus)


_CRASH = """
import os, runpy, sys
from pathlib import Path
ns = runpy.run_path(sys.argv[1])
ns['deploy'].PYTHON_LAB_SHA256 = ns['hashlib'].sha256(ns['LAB']).hexdigest()
ns['_stub_programs']()
ops = ns['change']
step = sys.argv[3]
original, publish = ops._move, ops._publish
moves = 0
def interrupt_move(*paths):
    global moves
    original(*paths)
    moves += 1
    if step == 'move' + str(moves):
        os._exit(93)
def interrupt_publish(tool, path, content):
    publish(tool, path, content)
    if content.get('status') == 'switching' and step == 'switching':
        os._exit(93)
    if content.get('status') == 'installed' and path == root / ops.RECORD and step == 'committed':
        os._exit(93)
root = Path(sys.argv[2])
ops._move, ops._publish = interrupt_move, interrupt_publish
ns['_switch']((root, ops._read(root / 'deployment.json'), root.parent / 'new-release'), sys.argv[4])
"""


@pytest.mark.parametrize('operation,step', [('upgrade', step) for step in
                        ('switching', 'move1', 'move2', 'move3', 'committed')] +
                         [('rollback', step) for step in ('move1', 'move3', 'move4', 'committed')])
def test_abrupt_process_exit_has_one_recoverable_state(campus, operation, step):
    root, profile, _ = campus
    if operation == 'rollback':
        _switch(campus)
    result = subprocess.run([sys.executable, '-B', '-c', _CRASH, __file__, root, step, operation],
                            cwd=root.parent, capture_output=True, timeout=20)
    assert result.returncode == 93, result.stderr
    with pytest.raises(ValueError, match='recover-upgrade'):
        deploy.installed(profile)
    assert _switch(campus, 'recover-upgrade')['status'] == (
        'switch-completed' if step == 'committed' else 'previous-restored')
    _intact(campus, 'new' if (operation == 'rollback') != (step == 'committed') else 'old')
    assert _switch(campus, 'recover-upgrade')['status'] == 'no-pending-upgrade'
    if operation == 'rollback' and step != 'committed':
        assert _switch(campus, 'rollback')['status'] == 'rolled-back'
        _intact(campus)


@pytest.mark.parametrize('step', ['move1', 'committed'])
def test_recovery_keeps_journal_until_verified_web_runtime_is_available(campus, step):
    root, _, _ = campus
    record = change._read(root / change.RECORD)
    record['web_runtime_sha256'] = deploy.web_runtime_digest(root)
    deploy.write_json(root / change.RECORD, record)
    result = subprocess.run([sys.executable, '-B', '-c', _CRASH, __file__, root, step, 'upgrade'],
                            cwd=root.parent, capture_output=True, timeout=20)
    assert result.returncode == 93, result.stderr
    entry = change._read(root / change.JOURNAL)
    original = root if step == 'committed' else root / 'releases' / entry['outgoing']
    asset = 'source/web/.next/static/css/main.css'
    good = (original / asset).read_bytes()
    (original / asset).write_bytes(b'mismatch')
    with pytest.raises(ValueError, match='Next.js'):
        _switch(campus, 'recover-upgrade')
    assert change._read(root / change.JOURNAL) == entry
    (root / asset).write_bytes(good)
    assert _switch(campus, 'recover-upgrade')['status'] == (
        'switch-completed' if step == 'committed' else 'previous-restored')
    _intact(campus, 'new' if step == 'committed' else 'old')


def _migration_plan(campus, monkeypatch, *, initialized=True):
    db_path = campus[0] / 'data/state.sqlite3'
    db = sqlite3.connect(db_path)
    try:
        db.executescript('''
            CREATE TABLE platform_schema_migrations(version INTEGER PRIMARY KEY);
            CREATE TABLE platform_roster_bootstrap(id INTEGER);
            CREATE TABLE platform_enrollments(id INTEGER);
            INSERT INTO platform_enrollments VALUES (1);
        ''')
        db.executemany('INSERT INTO platform_schema_migrations VALUES (?)', [(i,) for i in range(1, 28)])
        if initialized:
            db.execute('INSERT INTO platform_roster_bootstrap VALUES (1)')
        db.commit()
    finally:
        db.close()
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: dict(
        migration_required=True, migration_time='first-start', migration_notice='사본 이전 검증',
        source_platform_schema=27, platform_schema=28, rollback_supported=False))


def test_feedback_switch_requires_a_bootable_roster_before_replacing_files(campus, monkeypatch):
    _migration_plan(campus, monkeypatch, initialized=False)
    root = campus[0]
    database = root / 'data/state.sqlite3'
    original = database.read_bytes()
    with pytest.raises(ValueError, match='roster_initialization_missing'):
        _switch(campus)
    assert database.read_bytes() == original and not (root / 'releases').exists()
    _intact(campus)
    db = sqlite3.connect(database)
    try:
        db.execute("DELETE FROM platform_enrollments")
        db.commit()
        change._check_migration_source(root)  # Valid empty installation
        db.execute("DELETE FROM platform_schema_migrations WHERE version=13")
        db.commit()
        with pytest.raises(ValueError, match='schema_source_unverified'):
            change._check_migration_source(root)
    finally:
        db.close()


def test_feedback_switch_rehearses_before_second_backup_check_and_commit(campus, monkeypatch):
    root, profile, _ = campus
    _migration_plan(campus, monkeypatch)
    steps = []
    def copy_check(tool, installation, manifest):
        assert tool is deploy and installation == root
        assert change._read(root / change.RECORD)['status'] == 'switching'
        assert manifest == deploy.source_files(root / 'source')
        assert (root / '.venv/bin/python').read_text() == 'new'
        steps.append('rehearse')
        return dict(verified=True, from_schema=27, to_schema=28, data_changed=False)

    monkeypatch.setattr(change, '_rehearse_migration', copy_check)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: steps.append('backup') or 'fresh')
    query = _switch(campus, 'upgrade-plan')
    assert query['next_steps'] == ['사본 이전 검증', 'stop', 'backup', 'upgrade']
    assert not steps and not (root / 'releases').exists()
    result = _switch(campus)
    assert steps == ['backup', 'rehearse', 'backup']
    assert result['rollback_supported'] is result['started'] is False
    assert result['migration_rehearsal']['verified']
    assert change._read(root / change.RECORD)['migration_rehearsal'] == result['migration_rehearsal']
    _intact(campus, 'new')


@pytest.mark.parametrize('case', ['failed', 'backup_changed', 'interrupt'])
def test_failed_feedback_switch_restores_the_original_program_and_protects_data(campus, monkeypatch, case):
    root, _, _ = campus
    _migration_plan(campus, monkeypatch)
    def rehearsal(*args):
        if case == 'failed':
            raise ValueError('schema_rehearsal_failed')
        if case == 'interrupt':
            raise KeyboardInterrupt
        return dict(verified=True, from_schema=27, to_schema=28, data_changed=False)
    statuses = iter(('before', 'changed'))
    monkeypatch.setattr(change, '_rehearse_migration', rehearsal)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: next(statuses))
    original = (root / change.RECORD).read_bytes()
    with pytest.raises(RuntimeError, match='기존 버전을 복구'):
        _switch(campus)
    assert original == (root / change.RECORD).read_bytes()
    _intact(campus)


@pytest.mark.parametrize('response', [
    'secret input', 'null', '[]', '{"verified":true}',
    '{"verified":1,"from_schema":27,"to_schema":28,"data_changed":false}',
    '{"verified":true,"from_schema":27,"to_schema":28,"data_changed":true}',
    '{"verified":true,"from_schema":27,"to_schema":28,"data_changed":false,"text":"secret input"}',
])
def test_schema_rehearsal_invalid_evidence_does_not_echo_sensitive_output(campus, response):
    root, _, _ = campus
    name = 'scripts/deploy/upgrade_schema.py'
    script = root / 'source' / name
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text('fixture')
    def execute(args, **kwargs):
        assert args == [root / '.venv/bin/python', '-IB', script, '--root', root]
        assert kwargs['capture'] and kwargs['timeout'] > 0
        return response
    with pytest.raises(ValueError, match='schema_rehearsal_failed') as error:
        change._rehearse_migration(SimpleNamespace(execute=execute), root, {name: change._hash(script)})
    assert 'secret input' not in str(error.value)
    with pytest.raises(ValueError, match='schema_rehearsal_failed'):
        change._rehearse_migration(SimpleNamespace(execute=lambda *_: pytest.fail('unexpected execution')), root, {})


def _dashboard_plan(campus, monkeypatch, *, sql=''):
    root = campus[0]
    db_path = root / 'data/state.sqlite3'
    ddl = runpy.run_path(str(SCRIPTS.parents[1] / 'src/autograde/submission_guidance_schema.py'))['SCHEMA']
    db = sqlite3.connect(db_path)
    try:
        db.executescript('''
            CREATE TABLE platform_schema_migrations(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            CREATE TABLE platform_roster_bootstrap(singleton INTEGER PRIMARY KEY, enrollment_count INTEGER,
                                                   initialized_at TEXT);
            CREATE TABLE platform_enrollments(id INTEGER);
            INSERT INTO platform_enrollments VALUES (1);
            INSERT INTO platform_roster_bootstrap VALUES (1,0,'2026-01-01T00:00:00Z');
        ''')
        db.executemany('INSERT INTO platform_schema_migrations VALUES (?, ?)',
                       [(i, '2026-01-01T00:00:00Z') for i in range(1, 29)])
        db.executescript(ddl + sql)
        db.commit()
    finally:
        db.close()
    proof = dict(migration_required=False, rollback_supported=False,
                 source_platform_schema=28, platform_schema=28,
                 reviewed_transition='dashboard-r10.49.12-r10.49.13')
    monkeypatch.setattr(change, 'check_compatibility', lambda *_: proof.copy())
    monkeypatch.setattr(change, '_rehearse_migration', lambda *_: pytest.fail('unexpected migration'))
    return db_path, proof


@pytest.mark.parametrize('sql,reason', [
    ('DELETE FROM platform_schema_migrations WHERE version=28', 'schema_source_unverified'),
    ('DELETE FROM platform_schema_migrations WHERE version=9', 'schema_source_unverified'),
    ("INSERT INTO platform_schema_migrations VALUES (29,'future')", 'schema_source_unverified'),
    ("UPDATE platform_schema_migrations SET applied_at='' WHERE version=28", 'schema_source_unverified'),
    ('DROP TABLE submission_guidance', 'schema_source_unverified'),
    ('DROP TRIGGER trg_submission_guidance_identity', 'schema_source_unverified'),
    ('DROP INDEX idx_guidance_owner', 'schema_source_unverified'),
    ('DELETE FROM platform_roster_bootstrap', 'roster_initialization_missing'),
    ('UPDATE platform_roster_bootstrap SET singleton=0', 'roster_initialization_missing'),
    ("UPDATE platform_roster_bootstrap SET initialized_at=''", 'roster_initialization_missing'),
])
def test_dashboard_requires_finished_schema_and_bootstrap_before_any_program_change(campus, monkeypatch, sql, reason):
    root = campus[0]
    database, _ = _dashboard_plan(campus, monkeypatch, sql=sql)
    original = database.read_bytes()
    monkeypatch.setattr(change, '_verify_backup', lambda *_: pytest.fail('source must be checked first'))
    monkeypatch.setattr(deploy, 'prerequisites', lambda *_: pytest.fail('unexpected build'))
    with pytest.raises(ValueError, match=reason):
        _switch(campus)
    assert database.read_bytes() == original and not (root / 'releases').exists()
    _intact(campus)


@pytest.mark.parametrize('sql', ['', 'DELETE FROM platform_enrollments; DELETE FROM platform_roster_bootstrap;'])
def test_dashboard_verifies_source_and_commit_without_migrating_or_replacing_data(campus, monkeypatch, sql):
    root = campus[0]
    database, proof = _dashboard_plan(campus, monkeypatch, sql=sql)
    original = database.read_bytes()
    steps = []
    validate = change._check_migration_source

    def check_source(installation, *, schema):
        assert schema == 28 and installation == root
        steps.append(change._read(root / change.RECORD)['status'])
        validate(installation, schema=schema)

    monkeypatch.setattr(change, '_check_migration_source', check_source)
    monkeypatch.setattr(change, '_verify_backup', lambda *_: steps.append('backup') or 'fresh')
    query = _switch(campus, 'upgrade-plan')
    assert query['compatibility'] == proof and query['backup_required'] is True
    assert query['rollback_supported'] is query['will_change'] is False
    assert not steps and not (root / 'releases').exists()
    result = _switch(campus)
    assert steps == ['installed', 'backup', 'backup', 'switching']
    assert result['status'] == 'upgraded' and result['started'] is result['data_restored'] is False
    for evidence in (result, change._read(root / change.RECORD)):
        assert evidence['reviewed_transition'] == proof['reviewed_transition']
        assert evidence['migration_required'] is evidence['rollback_supported'] is False
        assert evidence['schema_verification'] == dict(verified=True, from_schema=28, to_schema=28,
                                                       data_changed=False)
        assert 'migration_rehearsal' not in evidence
    assert database.read_bytes() == original
    _intact(campus, 'new')
    # A plan for the installed .13 archive is an idempotent source check.
    proof.pop('reviewed_transition')
    steps.clear()
    repeat = _switch(campus)
    assert repeat['status'] == 'up-to-date' and not steps
    assert repeat['backup_required'] is repeat['rollback_supported'] is repeat['will_change'] is False


def test_dashboard_failure_before_commit_recovers_both_program_trees(campus, monkeypatch):
    database, _ = _dashboard_plan(campus, monkeypatch)
    original = database.read_bytes()
    validate = change._check_migration_source

    def fail_during_commit(installation, *, schema):
        if change._read(installation / change.RECORD)['status'] == 'switching':
            raise ValueError('schema_source_unverified')
        validate(installation, schema=schema)

    monkeypatch.setattr(change, '_check_migration_source', fail_during_commit)
    with pytest.raises(RuntimeError, match='기존 버전을 복구'):
        _switch(campus)
    assert database.read_bytes() == original
    _intact(campus)


@pytest.mark.parametrize('field,bad', [('migration_required', True), ('platform_schema', 27),
                                       ('source_platform_schema', 27), ('rollback_supported', True)])
def test_dashboard_switch_rejects_inconsistent_compatibility_proof(campus, monkeypatch, field, bad):
    _, proof = _dashboard_plan(campus, monkeypatch)
    proof[field] = bad
    for command in ('upgrade-plan', 'upgrade'):
        with pytest.raises(ValueError, match='R10.49.13'):
            _switch(campus, command)
    _intact(campus)


def test_dashboard_recognizes_actual_first_start_schema_without_touching_it(tmp_path, monkeypatch):
    from autograde import platform_state
    from autograde.course_admin import CourseAdminService

    root = tmp_path.resolve()
    db_path = root / 'data/state.sqlite3'
    with monkeypatch.context() as patch:
        patch.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 27)
        assert platform_state.PlatformStateStore(db_path).schema_version() == 27
    with pytest.raises(ValueError, match='schema_source_unverified'):
        change._check_migration_source(root, schema=28)
    # This is the historical 27 -> 28 switch, not the current server.
    monkeypatch.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 28)
    store = platform_state.PlatformStateStore(db_path)
    assert store.schema_version() == 28
    # Migration 11 already created the deletion registry. Until course
    # administration starts, its new feedback table still lacks the guards.
    with pytest.raises(ValueError, match='schema_source_unverified'):
        change._check_migration_source(root, schema=28)
    CourseAdminService(store)
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in db_path.parent.iterdir() if p.is_file()}
    change._check_migration_source(root, schema=28)
    assert before == {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in db_path.parent.iterdir() if p.is_file()}


_COURSE_GUARDS = tuple(f'{prefix}_{event}_submission_guidance'
                       for prefix in ('course_deleted', 'privacy_closed') for event in ('insert', 'update'))


def _protected_dashboard(tmp_path, monkeypatch, *, migrated):
    from autograde import platform_state
    from autograde.course_admin import CourseAdminService

    path = tmp_path.resolve() / 'data/state.sqlite3'
    if migrated:
        with monkeypatch.context() as patch:
            patch.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 27)
            CourseAdminService(platform_state.PlatformStateStore(path))
    monkeypatch.setattr(platform_state, '_LATEST_SCHEMA_VERSION', 28)
    store = platform_state.PlatformStateStore(path)
    assert store.schema_version() == 28
    # The production service adds deletion and archive guards after migration.
    CourseAdminService(store)
    with store._connection() as db:
        names = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='trigger' AND tbl_name='submission_guidance'")}
    assert names == set(_COURSE_GUARDS) | {'trg_submission_guidance_identity', 'trg_submission_guidance_receipt'}
    return store


@pytest.mark.parametrize('migrated', [False, True], ids=['fresh', 'upgraded'])
def test_dashboard_accepts_course_deletion_and_privacy_guards(tmp_path, monkeypatch, migrated):
    store = _protected_dashboard(tmp_path, monkeypatch, migrated=migrated)
    before = store.database.read_bytes()
    change._check_migration_source(tmp_path.resolve(), schema=28)
    assert store.database.read_bytes() == before


@pytest.mark.parametrize('guards', [*((name,) for name in _COURSE_GUARDS),
                                    _COURSE_GUARDS[:2], _COURSE_GUARDS[2:], _COURSE_GUARDS])
def test_dashboard_rejects_incomplete_course_guards(tmp_path, monkeypatch, guards):
    store = _protected_dashboard(tmp_path, monkeypatch, migrated=True)
    with store._write() as db:
        for name in guards:
            db.execute(f'DROP TRIGGER "{name}"')
    before = store.database.read_bytes()
    with pytest.raises(ValueError, match='schema_source_unverified'):
        change._check_migration_source(tmp_path.resolve(), schema=28)
    assert store.database.read_bytes() == before


@pytest.mark.parametrize('name', [*_COURSE_GUARDS, 'privacy_closed_delete_submission_guidance',
                                  'zz_unexpected_guard'])
def test_dashboard_rejects_changed_or_extra_course_guards(tmp_path, monkeypatch, name):
    store = _protected_dashboard(tmp_path, monkeypatch, migrated=False)
    with store._write() as db:
        if name in _COURSE_GUARDS:
            sql, = db.execute('SELECT sql FROM sqlite_schema WHERE name=?', (name,)).fetchone()
            db.execute(f'DROP TRIGGER "{name}"')
            assert 'WHEN EXISTS' in sql
            db.execute(sql.replace('WHEN EXISTS', 'WHEN 0 AND EXISTS'))
        else:
            db.execute(f'CREATE TRIGGER "{name}" BEFORE DELETE ON submission_guidance BEGIN SELECT 1; END')
    with pytest.raises(ValueError, match='schema_source_unverified'):
        change._check_migration_source(tmp_path.resolve(), schema=28)
